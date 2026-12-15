#!/usr/bin/env python3
"""Check tracked working files and index content without printing secret values.

This is a focused credential gate. It does not inspect historical commits,
classify all personal information, or replace GitHub secret protection.
"""

from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path, PurePosixPath
import re
import stat
import subprocess
import sys


PATTERNS = (
    ("private key", re.compile(r"-----BEGIN (?:RSA |DSA |EC |OPENSSH |ENCRYPTED )?PRIVATE KEY-----")),
    ("GitHub token", re.compile(r"\b(?:gh[pousr]_[A-Za-z0-9]{36}|github_pat_[A-Za-z0-9_]{70,})\b")),
    ("Stripe secret key", re.compile(r"\b(?:sk|rk)_(?:live|test)_[A-Za-z0-9]{16,}\b")),
    ("Google API key", re.compile(r"\bAIza[0-9A-Za-z_-]{35}\b")),
    ("AI service secret key", re.compile(r"\bsk-(?:[A-Za-z0-9_-]{32,}|(?:proj-|svcacct-|ant-)[A-Za-z0-9_-]{20,})\b")),
    ("Slack token", re.compile(r"\bxox[baprs]-[0-9A-Za-z-]{20,}\b")),
    ("AWS access key", re.compile(r"\b(?:AKIA|ASIA)[0-9A-Z]{16}\b")),
    ("encoded session token", re.compile(r"\beyJ[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{16,}\b")),
)

CREDENTIAL_URL = re.compile(
    r"\b(?:postgres(?:ql)?|mysql|mariadb|mssql|mongodb(?:\+srv)?|rediss?|amqps?|https?|cloudinary)"
    r"://[^\s/:@\"'`<>]*:(?P<password>[^\s@\"'`<>]+)@[^\s/\"'`<>]+(?:/[^\s\"'`<>]*)?",
    re.IGNORECASE,
)
# These are exact local fixtures, not exemptions for a line, hostname, or file.
SAFE_DATABASE_URLS = {
    f"{scheme}://{name}:{name}@localhost:5432/{name}"
    for scheme in ("postgres", "postgresql")
    for name in ("test", "build")
}
SECRET_NAME = (
    r"(?:JWT_SECRET|NEXTAUTH_SECRET|AUTH_SECRET|SESSION_SECRET|ENCRYPTION_KEY|"
    r"PROFILE_TOKEN_SECRET|TWOFA_ENCRYPTION_KEY|GOOGLE_CLIENT_SECRET|GOOGLE_API_KEY|"
    r"STRIPE_SECRET_KEY|STRIPE_WEBHOOK_SECRET|PUSHER_SECRET|CLOUDINARY_API_SECRET|"
    r"OPENAI_API_KEY|ANTHROPIC_API_KEY|GROQ_API_KEY|PERPLEXITY_API_KEY|IMAGINE_TOKEN|API_KEY)"
)
SECRET_ASSIGNMENT = re.compile(
    rf"\b(?P<name>{SECRET_NAME})[\"']?\s*[:=]\s*(?P<quote>[\"'`])(?P<value>[^\r\n]*?)(?P=quote)"
)
SECRET_FALLBACK = re.compile(
    rf"\bprocess\.env\.(?P<name>{SECRET_NAME})\s*(?:\|\||\?\?)\s*"
    r"(?P<quote>[\"'`])(?P<value>[^\r\n]*?)(?P=quote)"
)
ENV_ASSIGNMENT = re.compile(
    rf"^\s*(?:export\s+)?(?:{SECRET_NAME}|[A-Z][A-Z0-9_]*(?:SECRET|TOKEN|PASSWORD|PRIVATE_KEY|API_KEY))"
    r"\s*=\s*(?P<value>[^\r\n#]*)",
    re.MULTILINE,
)
PRIVATE_EXPORT = re.compile(
    r"^(?:generated_credentials|grade\d+_student_(?:credentials|logins).*)"
    r"\.(?:txt|csv|tsv|json|html|xlsx?)$",
    re.IGNORECASE,
)


class ScanError(Exception):
    """A scan could not complete reliably."""


def git_bytes(*arguments: str) -> bytes:
    try:
        result = subprocess.run(
            ["git", *arguments], stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
            check=False,
        )
    except OSError as error:
        raise ScanError("Could not execute Git.") from error
    if result.returncode != 0:
        raise ScanError(f"Git {arguments[0]} failed with exit {result.returncode}.")
    return result.stdout


def printable(path: str) -> str:
    # JSON quoting prevents filenames from injecting terminal or workflow commands.
    return json.dumps(path, ensure_ascii=True)


def path_finding(path: str) -> str | None:
    name = PurePosixPath(path).name
    if name.startswith(".env") and path != ".env.example":
        return "tracked environment file"
    if name.startswith(".dev.vars") and path != ".dev.vars.example":
        return "tracked local secret file"
    if name in {"id_rsa", "id_dsa", "id_ecdsa", "id_ed25519"} or name.lower().endswith(
        (".key", ".pem", ".p12", ".pfx", ".jks", ".keystore")
    ):
        return "tracked key or credential container"
    if PRIVATE_EXPORT.fullmatch(name):
        return "tracked credential export"
    return None


def placeholder(value: str) -> bool:
    return not value or bool(re.fullmatch(r"\$\{[^\r\n}]+\}|<[^\r\n>]+>", value))


def safe_test_secret(path: str, name: str, value: str) -> bool:
    is_test = path.startswith("src/test/") or bool(re.search(r"\.(?:test|spec)\.[cm]?[jt]sx?$", path))
    is_ci = path == ".github/workflows/security.yml"
    return (
        (is_test or is_ci)
        and name == "JWT_SECRET"
        and bool(re.fullmatch(r"(?:ci|unit)-test-secret-placeholder(?:-[A-Za-z0-9]+)*", value))
    )


def text_content(data: bytes) -> str | None:
    try:
        if data.startswith((b"\xff\xfe\x00\x00", b"\x00\x00\xfe\xff")):
            return data.decode("utf-32")
        if data.startswith((b"\xff\xfe", b"\xfe\xff")):
            return data.decode("utf-16")
        return data.decode("utf-8", errors="replace")
    except UnicodeError as error:
        raise ScanError("Could not decode a tracked text file.") from error


def content_findings(path: str, data: bytes) -> set[tuple[str, int]]:
    text = text_content(data)
    if text is None:
        return set()
    findings = set()

    def add(label: str, offset: int) -> None:
        findings.add((label, text.count("\n", 0, offset) + 1))

    for label, pattern in PATTERNS:
        for match in pattern.finditer(text):
            add(label, match.start())
    for match in CREDENTIAL_URL.finditer(text):
        if match.group() not in SAFE_DATABASE_URLS and not placeholder(match["password"]):
            add("URL containing credentials", match.start())
    for pattern in (SECRET_ASSIGNMENT, SECRET_FALLBACK):
        for match in pattern.finditer(text):
            value = match["value"].strip()
            if not placeholder(value) and not safe_test_secret(path, match["name"], value):
                add("literal service secret", match.start())
    if path in {".env.example", ".dev.vars.example"}:
        for match in ENV_ASSIGNMENT.finditer(text):
            if not placeholder(match["value"].strip().strip("\"'")):
                add("nonempty secret in environment template", match.start())
    return findings


def object_id(data: bytes, length: int) -> str:
    algorithm = "sha256" if length == 64 else "sha1"
    digest = hashlib.new(algorithm, usedforsecurity=False)
    digest.update(f"blob {len(data)}\0".encode("ascii"))
    digest.update(data)
    return digest.hexdigest()


def scan() -> int:
    repository = os.fsdecode(git_bytes("rev-parse", "--show-toplevel")).rstrip("\n")
    os.chdir(repository)
    repository_path = Path.cwd().resolve()
    records = git_bytes("ls-files", "--stage", "-z").split(b"\0")
    found = False
    inspected = 0
    for record in records:
        if not record:
            continue
        try:
            metadata, raw_path = record.split(b"\t", 1)
            mode, raw_oid, stage = metadata.split()
            path, oid = os.fsdecode(raw_path), raw_oid.decode("ascii")
        except (ValueError, UnicodeError) as error:
            raise ScanError("Could not parse the Git index.") from error
        if stage != b"0":
            raise ScanError("Resolve unmerged index entries before scanning.")
        if mode not in {b"100644", b"100755", b"120000"}:
            raise ScanError(f"Unsupported tracked entry requires review: {printable(path)}.")
        issue = path_finding(path)
        if issue:
            print(f"[FAIL] {issue}: {printable(path)}")
            found = True
        local_data = None
        try:
            local_path = Path(path)
            if not local_path.parent.resolve().is_relative_to(repository_path):
                raise ScanError(f"Tracked path leaves the working tree: {printable(path)}.")
            local_mode = local_path.lstat().st_mode
            if stat.S_ISLNK(local_mode):
                local_data = os.fsencode(os.readlink(local_path))
            elif stat.S_ISREG(local_mode):
                local_data = local_path.read_bytes()
            else:
                raise ScanError(f"Unsupported working file requires review: {printable(path)}.")
        except FileNotFoundError:
            pass
        except OSError as error:
            raise ScanError(f"Could not read tracked file: {printable(path)}.") from error

        same_as_index = local_data is not None and object_id(local_data, len(oid)) == oid
        local_source = "working file and index" if same_as_index else "working file"
        findings = {
            (label, line, local_source)
            for label, line in content_findings(path, local_data)
        } if local_data is not None else set()
        # A clean working copy must not hide a secret that is still staged.
        if not same_as_index:
            findings.update(
                (label, line, "index")
                for label, line in content_findings(path, git_bytes("cat-file", "blob", oid))
            )
        for label, line, source in sorted(findings, key=lambda item: (item[1], item[0], item[2])):
            print(f"[FAIL] {label}: {printable(path)}:{line} ({source})")
            found = True
        inspected += 1
    if found:
        print("[RESULT] Secret check failed. Remove sensitive content from working files and the index.")
        return 1
    print(f"[PASS] No configured secret patterns found in {inspected} tracked files and their index content.")
    print("[INFO] Historical commits, compressed documents, and general personal information require separate review.")
    return 0


if __name__ == "__main__":
    try:
        if len(sys.argv) != 1:
            raise ScanError("This command does not accept arguments or scan history.")
        raise SystemExit(scan())
    except ScanError as error:
        print(f"[ERROR] {error}", file=sys.stderr)
        raise SystemExit(2)

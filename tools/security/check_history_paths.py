#!/usr/bin/env python3
"""Review suspicious filenames throughout reachable Git history.

The check does not read or print file contents, and it is not a substitute for
credential rotation, historical content scanning, or GitHub cache removal.
"""

from __future__ import annotations

from pathlib import PurePosixPath
import re
import subprocess
import sys

SENSITIVE_NAMES = re.compile(
    r"(?:^|[._-])(?:credentials?|passwords?|private[_-]?keys?|secrets?)"
    r"(?:[._-]|$)", re.IGNORECASE
)
EXPORT_NAMES = re.compile(
    r"^(?:users|sessions|accounts|students)[._-]?(?:dump|backup|export)?"
    r"\.(?:json|csv|sql|xlsx?|tsv)$", re.IGNORECASE
)
KEY_EXTENSIONS = {".pem", ".p12", ".pfx", ".keystore", ".jks"}


def category(path: str) -> str | None:
    name = PurePosixPath(path).name
    if name.startswith(".env") and name != ".env.example":
        return "environment file"
    if name in {"id_rsa", "id_ed25519", "id_ecdsa", "id_dsa"} or PurePosixPath(name).suffix.lower() in KEY_EXTENSIONS:
        return "key container"
    if SENSITIVE_NAMES.search(name):
        return "possible secret or credential file"
    if EXPORT_NAMES.match(name):
        return "possible account export"
    if path.startswith("backups/") and name.lower().endswith((".sql", ".json", ".csv")):
        return "possible database backup"
    return None


def main() -> int:
    if len(sys.argv) != 1:
        print("Usage: python3 tools/security/check_history_paths.py", file=sys.stderr)
        return 2
    try:
        result = subprocess.run(
            ["git", "log", "--all", "--name-only", "-z", "--format=", "--no-renames"],
            stdout=subprocess.PIPE, stderr=subprocess.PIPE, check=False,
        )
    except OSError:
        print("[ERROR] Git could not be started.", file=sys.stderr)
        return 2
    if result.returncode:
        print("[ERROR] Could not examine local Git history.", file=sys.stderr)
        return 2
    findings = set()
    for raw in result.stdout.split(b"\0"):
        # The format emits occasional newline separators between commit records.
        path = raw.strip(b"\r\n").decode("utf-8", "backslashreplace")
        if path and (reason := category(path)):
            findings.add((reason, path))
    for reason, path in sorted(findings):
        # Filenames can contain control characters. Escape those in log output.
        print(f"[REVIEW] {reason}: {ascii(path)}")
    print(f"[RESULT] {len(findings)} suspicious historical paths. Review each finding before concluding cleanup is complete.")
    print("[INFO] This check does not detect credentials within normal files or inspect GitHub hosted pull request refs.")
    return 1 if findings else 0


if __name__ == "__main__":
    raise SystemExit(main())

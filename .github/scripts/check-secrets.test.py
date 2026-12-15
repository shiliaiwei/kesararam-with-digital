#!/usr/bin/env python3
"""Exercise the real scanner with synthetic fixtures in temporary Git repositories."""

import os
from pathlib import Path
import json
import shlex
import shutil
import subprocess
import tempfile
import unittest


SCANNER = Path(__file__).with_name("check-secrets.sh").resolve()
GIT = shutil.which("git")


def private_header(kind=""):
    return "-" * 5 + "BEGIN " + kind + "PRIVATE KEY" + "-" * 5


def credential_url(password="synthetic-password", scheme="postgresql", name="fixture_user", host="example.invalid"):
    return f"{scheme}://{name}:{password}@{host}/fixture"


class SecretScannerTests(unittest.TestCase):
    def setUp(self):
        self.temporary_directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary_directory.cleanup)
        self.directory = Path(self.temporary_directory.name)
        self.repository = self.directory / "repository"
        self.environment = {
            key: value for key, value in os.environ.items() if not key.startswith("GIT_")
        }
        self.environment.update(GIT_CONFIG_NOSYSTEM="1", GIT_CONFIG_GLOBAL=os.devnull)
        subprocess.run(
            [GIT, "init", "--quiet", str(self.repository)],
            env=self.environment, check=True, capture_output=True,
        )

    def track(self, name, contents):
        path = self.repository / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(contents if isinstance(contents, bytes) else contents.encode("utf-8"))
        subprocess.run(
            [GIT, "add", "--force", "--", name],
            cwd=self.repository, env=self.environment, check=True, capture_output=True,
        )
        return path

    def scan(self, directory=None, arguments=()):
        return subprocess.run(
            ["bash", str(SCANNER), *arguments], cwd=directory or self.repository,
            env=self.environment, text=True, capture_output=True, check=False,
        )

    def assert_rejected_without_contents(self, result, fixture):
        self.assertEqual(result.returncode, 1)
        self.assertIn("[FAIL]", result.stdout)
        self.assertNotIn("[PASS]", result.stdout)
        self.assertTrue(
            fixture not in result.stdout + result.stderr,
            "Matched fixture contents must not appear in output.",
        )

    def fail_git_command(self, command):
        executable_directory = self.directory / "bin"
        executable_directory.mkdir()
        executable = executable_directory / "git"
        executable.write_text(
            "#!/usr/bin/env bash\n"
            f'if [[ "${{1:-}}" == {shlex.quote(command)} ]]; then\n'
            '  printf "%s\\n" "synthetic error payload" >&2\n'
            "  exit 2\n"
            "fi\n"
            f'exec {shlex.quote(GIT)} "$@"\n',
            encoding="utf-8",
        )
        executable.chmod(0o755)
        self.environment["PATH"] = str(executable_directory) + os.pathsep + self.environment["PATH"]

    def test_clean_source_and_empty_root_templates_pass(self):
        self.track("src/app.ts", "export const message = 'hello';\n")
        self.track(".env.example", "DATABASE_URL=\nJWT_SECRET=\n")
        self.track(".dev.vars.example", "API_KEY=\n")
        self.assertEqual(self.scan().returncode, 0)

    def test_public_contact_email_and_schema_names_are_not_secrets(self):
        self.track("README.md", "Public project contact: project@example.org\n")
        self.track("src/db/migrations/schema.sql", "CREATE TABLE users (email text, password_hash text);\n")
        self.assertEqual(self.scan().returncode, 0)

    def test_repository_without_source_passes(self):
        self.track("README.md", "Fixture repository\n")
        self.assertEqual(self.scan().returncode, 0)

    def test_environment_files_are_rejected_at_any_depth(self):
        for name in (".env", ".env.local", "nested/.env.production", "nested/.dev.vars"):
            with self.subTest(name=name):
                self.track(name, "SYNTHETIC_VALUE=fixture-content\n")
                result = self.scan()
                self.assertEqual(result.returncode, 1)
                self.assertIn(name, result.stdout)

    def test_only_exact_root_templates_are_allowed(self):
        for name in (".env.example.local", "nested/.env.example", ".dev.vars.example.local"):
            with self.subTest(name=name):
                self.track(name, "SYNTHETIC_VALUE=\n")
                self.assertEqual(self.scan().returncode, 1)

    def test_root_templates_are_scanned_for_nonempty_secrets(self):
        variable = "JWT_SECRET"
        fixture = "synthetic-nonempty-template-value"
        for path in (".env.example", ".dev.vars.example"):
            with self.subTest(path=path):
                self.track(path, f"{variable}={fixture}\n")
                self.assert_rejected_without_contents(self.scan(), fixture)

    def test_private_key_headers_are_detected_in_all_tracked_directories(self):
        for index, kind in enumerate(("", "RSA ", "DSA ", "EC ", "OPENSSH ", "ENCRYPTED ")):
            with self.subTest(kind=kind):
                header = private_header(kind)
                path = ("public", "docs", ".github", "src/test", "src", "config")[index] + "/fixture.txt"
                self.track(path, header + "\n")
                result = self.scan()
                self.assert_rejected_without_contents(result, header)
                self.assertIn(path, result.stdout)

    def test_short_passwords_and_example_comments_do_not_hide_urls(self):
        for scheme in ("postgres", "postgresql", "mysql", "mongodb+srv", "redis", "https"):
            with self.subTest(scheme=scheme):
                value = credential_url(password="x", scheme=scheme)
                self.track("docs/configuration.txt", f"{value} # example placeholder\n")
                self.assert_rejected_without_contents(self.scan(), value)

    def test_redis_password_without_username_is_detected_and_redacted(self):
        password = "synthetic-redis-password"
        for scheme in ("redis", "rediss"):
            with self.subTest(scheme=scheme):
                value = credential_url(password=password, scheme=scheme, name="")
                self.track("config/cache.txt", value + "\n")
                result = self.scan()
                self.assert_rejected_without_contents(result, value)
                self.assertNotIn(password, result.stdout + result.stderr)

    def test_cloudinary_credentials_are_detected_and_redacted(self):
        password = "synthetic-cloudinary-secret"
        value = "cloudinary" + f"://fixture_api_key:{password}@fixture_cloud"
        self.track("config/media.txt", value + "\n")
        result = self.scan()
        self.assert_rejected_without_contents(result, value)
        self.assertNotIn(password, result.stdout + result.stderr)

    def test_only_exact_local_database_fixture_is_allowed(self):
        safe = "postgresql" + "://" + "test:test@localhost:5432/test"
        self.track("src/database.test.ts", f"const fixture = '{safe}';\n")
        self.assertEqual(self.scan().returncode, 0)
        unsafe = safe.replace("localhost", "example.invalid")
        self.track("src/database.test.ts", f"const fixture = '{unsafe}';\n")
        self.assert_rejected_without_contents(self.scan(), unsafe)

    def test_safe_url_on_same_line_does_not_hide_another_url(self):
        safe = "postgresql" + "://" + "test:test@localhost:5432/test"
        unsafe = credential_url()
        self.track("src/database.test.ts", f"const values = ['{safe}', '{unsafe}'];\n")
        self.assert_rejected_without_contents(self.scan(), unsafe)

    def test_variable_password_is_not_treated_as_a_literal(self):
        value = credential_url(password="${DATABASE_PASSWORD}")
        self.track("docs/configuration.txt", value + "\n")
        self.assertEqual(self.scan().returncode, 0)

    def test_provider_keys_are_detected_even_in_test_files(self):
        fixtures = {
            "GitHub classic": "ghp_" + "0" * 36,
            "GitHub fine grained": "github_pat_" + "0" * 82,
            "Stripe live": "sk_live_" + "0" * 24,
            "Stripe test": "sk_test_" + "0" * 24,
            "Google": "AIza" + "0" * 35,
            "OpenAI": "sk-proj-" + "0" * 40,
            "Anthropic": "sk-ant-" + "0" * 40,
            "Slack": "xoxb-" + "0" * 30,
            "AWS": "AKIA" + "0" * 16,
            "Session": "eyJ" + "a" * 20 + "." + "b" * 20 + "." + "c" * 24,
        }
        for provider, value in fixtures.items():
            with self.subTest(provider=provider):
                self.track("src/test/credential.test.ts", f"const token = '{value}';\n")
                self.assert_rejected_without_contents(self.scan(), value)

    def test_literal_service_secrets_and_fallbacks_are_detected(self):
        variable = "JWT_SECRET"
        value = "synthetic-service-secret"
        forms = (
            f"const {variable} = '{value}';\n",
            f"const secret = process.env.{variable} || '{value}';\n",
            f"const secret = process.env.{variable} ?? '{value}';\n",
        )
        for content in forms:
            self.track("src/auth.ts", content)
            self.assert_rejected_without_contents(self.scan(), value)

    def test_profile_and_project_service_secret_fallbacks_are_detected(self):
        value = "synthetic-project-secret"
        for variable in ("PROFILE_TOKEN_SECRET", "TWOFA_ENCRYPTION_KEY", "GOOGLE_CLIENT_SECRET", "IMAGINE_TOKEN", "PERPLEXITY_API_KEY"):
            with self.subTest(variable=variable):
                self.track("src/service.ts", f"const secret = process.env.{variable} || '{value}';\n")
                self.assert_rejected_without_contents(self.scan(), value)

    def test_json_service_account_private_key_is_detected(self):
        header = private_header()
        payload = {"type": "service_account", "private_key": header + "\nsynthetic material\n"}
        self.track("config/service-account.json", json.dumps(payload))
        self.assert_rejected_without_contents(self.scan(), header)

    def test_template_encryption_key_and_api_key_are_detected(self):
        value = "synthetic-template-secret"
        for variable in ("TWOFA_ENCRYPTION_KEY", "API_KEY"):
            with self.subTest(variable=variable):
                self.track(".env.example", f"{variable}={value}\n")
                self.assert_rejected_without_contents(self.scan(), value)

    def test_specific_ci_placeholder_does_not_exempt_other_secrets(self):
        variable = "JWT_SECRET"
        placeholder = "ci-test-secret-placeholder"
        self.track(".github/workflows/security.yml", f'{variable}: "{placeholder}"\n')
        self.assertEqual(self.scan().returncode, 0)
        value = "sk_live_" + "0" * 24
        self.track(".github/workflows/security.yml", f'{variable}: "{placeholder}"\nOTHER: "{value}"\n')
        self.assert_rejected_without_contents(self.scan(), value)

    def test_ci_placeholder_is_not_allowed_in_application_code(self):
        variable = "JWT_SECRET"
        value = "ci-test-secret-placeholder"
        self.track("src/auth.ts", f"const {variable} = '{value}';\n")
        self.assert_rejected_without_contents(self.scan(), value)

    def test_key_containers_and_known_credential_exports_are_rejected(self):
        for path in ("keys/private.p12", "keys/id_ed25519", "exports/generated_credentials.csv", "exports/Grade5_Student_Logins_KH.html"):
            with self.subTest(path=path):
                self.track(path, b"\0synthetic binary data")
                self.assertEqual(self.scan().returncode, 1)

    def test_nul_bytes_do_not_hide_a_plaintext_key_header(self):
        header = private_header()
        self.track("public/fixture.bin", b"\0" + header.encode("ascii") + b"\0")
        self.assert_rejected_without_contents(self.scan(), header)

    def test_utf16_text_is_scanned(self):
        header = private_header()
        self.track("docs/fixture.txt", (header + "\n").encode("utf-16"))
        self.assert_rejected_without_contents(self.scan(), header)

    def test_staged_secret_is_not_hidden_by_a_clean_working_file(self):
        header = private_header()
        path = self.track("src/fixture.txt", header + "\n")
        path.write_text("clean working file\n", encoding="utf-8")
        self.assert_rejected_without_contents(self.scan(), header)

    def test_unstaged_secret_is_detected(self):
        path = self.track("src/fixture.txt", "clean index\n")
        header = private_header()
        path.write_text(header + "\n", encoding="utf-8")
        self.assert_rejected_without_contents(self.scan(), header)

    def test_unstaged_deletion_does_not_hide_a_staged_secret(self):
        header = private_header()
        path = self.track("src/fixture.txt", header + "\n")
        path.unlink()
        self.assert_rejected_without_contents(self.scan(), header)

    def test_filenames_are_escaped_in_output(self):
        header = private_header()
        self.track("docs/fixture\n::error::injection.txt", header + "\n")
        result = self.scan()
        self.assert_rejected_without_contents(result, header)
        self.assertIn("\\n::error", result.stdout)
        self.assertNotIn("\n::error", result.stdout)

    def test_symlink_does_not_read_outside_the_repository(self):
        outside = self.directory / "outside.txt"
        outside.write_text(private_header(), encoding="utf-8")
        link = self.repository / "link.txt"
        link.symlink_to(outside)
        subprocess.run([GIT, "add", "--", link.name], cwd=self.repository, env=self.environment, check=True, capture_output=True)
        self.assertEqual(self.scan().returncode, 0)

    def test_symlinked_parent_cannot_escape_the_working_tree(self):
        self.track("nested/fixture.txt", "clean index\n")
        shutil.rmtree(self.repository / "nested")
        outside = self.directory / "outside"
        outside.mkdir()
        (outside / "fixture.txt").write_text(private_header(), encoding="utf-8")
        (self.repository / "nested").symlink_to(outside, target_is_directory=True)
        result = self.scan()
        self.assertEqual(result.returncode, 2)
        self.assertNotIn("[PASS]", result.stdout)

    def test_unknown_option_does_not_pretend_to_scan_history(self):
        result = self.scan(arguments=("--history",))
        self.assertEqual(result.returncode, 2)
        self.assertNotIn("[PASS]", result.stdout)

    def test_running_from_subdirectory_still_checks_repository_root(self):
        self.track(".env.local", "SYNTHETIC_VALUE=fixture-content\n")
        self.track("src/app.ts", "export {};\n")
        self.assertEqual(self.scan(self.repository / "src").returncode, 1)

    def test_running_outside_repository_fails_closed(self):
        result = self.scan(self.directory)
        self.assertEqual(result.returncode, 2)
        self.assertNotIn("[PASS]", result.stdout)

    def test_file_listing_failure_fails_closed_without_stderr_payload(self):
        self.fail_git_command("ls-files")
        result = self.scan()
        self.assertEqual(result.returncode, 2)
        self.assertNotIn("[PASS]", result.stdout)
        self.assertNotIn("synthetic error payload", result.stdout + result.stderr)

    def test_index_read_failure_fails_closed(self):
        path = self.track("src/app.ts", "export {};\n")
        path.write_text("export const changed = true;\n", encoding="utf-8")
        self.fail_git_command("cat-file")
        result = self.scan()
        self.assertEqual(result.returncode, 2)
        self.assertNotIn("[PASS]", result.stdout)
        self.assertNotIn("synthetic error payload", result.stdout + result.stderr)


if __name__ == "__main__":
    if GIT is None:
        raise SystemExit("Git is required for scanner regression tests.")
    unittest.main()

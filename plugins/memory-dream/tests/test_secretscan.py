"""Unit tests for the deterministic secret scan.

Every secret-like test string is assembled from parts, so this file holds no literal that a
repository secret scanner would flag.
"""

import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "bin"))
import secretscan  # noqa: E402


def kinds(text):
    return {k for k, _ in secretscan.scan_text(text)}


class TestPositives(unittest.TestCase):
    CASES = {
        "private_key": "-----BEGIN " + "OPENSSH PRIVATE KEY-----",
        "aws_access_key_id": "key id " + "AKIA" + "Q7" * 8,
        "github_token": "ghp" + "_" + "a1B2" * 9,
        "github_fine_grained_token": "github" + "_pat_" + "11ABCDEFG0" * 3,
        "gitlab_token": "glpat" + "-" + "x1Y2z3" * 4,
        "anthropic_api_key": "sk-" + "ant-api03-" + "Zz9_" * 8,
        "openai_style_api_key": "sk-" + "proj-" + "Ab3d" * 8,
        "slack_token": "xox" + "b-" + "1234567890-abcdef",
        "google_api_key": "AIza" + "S" * 35,
        "stripe_key": "sk" + "_live_" + "4eC39HqLyjWDarjt" + "T1zdp7dc",
        "jwt": "eyJ" + "hbGciOiJIUzI1" + "." + "eyJ" + "zdWIiOiIxMjM0" + "." + "SflKxwRJSMeKKF2QT4fw",
        "bearer_token": "Authorization: Bearer " + "abc123DEF456ghi789JKL0",
        "url_with_credentials": "https://" + "admin" + ":" + "s3cr3t" + "@" + "lab-vm-01.example/",
    }

    def test_each_pattern(self):
        for kind, text in self.CASES.items():
            with self.subTest(kind=kind):
                self.assertIn(kind, kinds(text))

    def test_credential_assignment(self):
        for text in ("password: " + "hunter2" + "Abc",
                     "ANTHROPIC_API_KEY=" + "abcd1234efgh5678",
                     "db_passwd = '" + "Tr0ub4dor&3" + "'",
                     "client_secret: " + "9f8e7d6c5b4a3210",
                     "PASSWORD=" + "abcdefghijk",
                     "password: " + "correcthorsebattery",
                     "db_pass=" + "letmein99",
                     "signing key: " + "0123456789abcdef0123"):
            with self.subTest(text=text):
                self.assertIn("credential_assignment", kinds(text))

    def test_other_forms(self):
        self.assertIn("password_in_prose", kinds("the password is " + "sunflower42"))
        self.assertIn("cli_password_flag", kinds("mysql -u root -p" + "Secret123"))
        self.assertIn("basic_auth_header", kinds("Authorization: Basic " + "dXNlcjpwYXNzd29yZA=="))

    def test_line_numbers(self):
        text = "first line\nsecond\npassword=" + "Xy9" + "zzzz12\n"
        self.assertEqual(secretscan.scan_text(text), [("credential_assignment", 3)])

    def test_value_never_returned(self):
        secret = "ghp" + "_" + "Q" * 36
        hits = secretscan.scan_fields({"content": "token " + secret})
        self.assertTrue(hits)
        self.assertNotIn(secret, repr(hits))


class TestNegatives(unittest.TestCase):
    def test_plain_prose(self):
        for text in (
            "Never store passwords in memory files.",
            "The status line uses no Admin API keys.",
            "token: the cached session token is refreshed every 5 min",
            "password: <placeholder>",
            "API_KEY=" + "$" + "{ANTHROPIC_API_KEY}",
            "secret = redacted",
            "sha256 " + "0123456789abcdef" * 4,
            "See https://docs.example/path for details.",
            "commit 6cc735b fixed the gate",
            "Key: SessionStart hook",
            "the password is <in the vault>",
            "run pytest -p no:cacheprovider",
            "Basic setup",
        ):
            with self.subTest(text=text):
                self.assertEqual(secretscan.scan_text(text), [])


if __name__ == "__main__":
    unittest.main()

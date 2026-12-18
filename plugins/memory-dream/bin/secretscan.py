#!/usr/bin/env python3
"""Deterministic, offline secret-pattern scan for memory-dream.

The scan never returns the matched value: a hit names the pattern and the line, so a report
that lists hits cannot itself leak the secret. Standard library only.
"""

import re

# (kind, compiled pattern). Patterns are deliberately conservative: a false positive blocks
# one proposal item, which the user can fix by hand; a false negative writes a secret into a
# durable memory file.
PATTERNS = [
    ("private_key", re.compile(r"-----BEGIN [A-Z0-9 ]*PRIVATE KEY( BLOCK)?-----")),
    ("aws_access_key_id", re.compile(r"\b(?:AKIA|ASIA|AGPA|AIDA|AROA)[0-9A-Z]{16}\b")),
    ("github_token", re.compile(r"\bgh[pousr]_[A-Za-z0-9]{30,}\b")),
    ("github_fine_grained_token", re.compile(r"\bgithub_pat_[A-Za-z0-9_]{22,}")),
    ("gitlab_token", re.compile(r"\bglpat-[A-Za-z0-9_\-]{20,}")),
    ("anthropic_api_key", re.compile(r"\bsk-ant-[A-Za-z0-9_\-]{20,}")),
    ("openai_style_api_key", re.compile(r"\bsk-(?:proj-|svcacct-)?[A-Za-z0-9_\-]{20,}")),
    ("slack_token", re.compile(r"\bxox[abprse]-[A-Za-z0-9\-]{10,}")),
    ("google_api_key", re.compile(r"\bAIza[0-9A-Za-z_\-]{35}")),
    ("stripe_key", re.compile(r"\b[rsp]k_(?:live|test)_[0-9A-Za-z]{16,}")),
    ("jwt", re.compile(r"\beyJ[A-Za-z0-9_\-]{8,}\.eyJ[A-Za-z0-9_\-]{8,}\.[A-Za-z0-9_\-]{8,}")),
    ("bearer_token", re.compile(r"(?i)\bbearer\s+[A-Za-z0-9._~+/\-]{20,}=*")),
    ("basic_auth_header", re.compile(r"(?i)\bbasic\s+[A-Za-z0-9+/]{12,}={0,2}(?![A-Za-z0-9+/])")),
    ("password_in_prose", re.compile(r"(?i)\b(?:password|passphrase|passwd)\s+(?:is|was|=)\s+[\"'\x60]?(?!<)[^\s\"'\x60]{6,}")),
    ("cli_password_flag", re.compile(r"(?:^|\s)(?:-p|--password[= ])[\"']?[^\s\"'<$-][^\s\"']{5,}")),
    ("url_with_credentials", re.compile(r"(?i)\b[a-z][a-z0-9+.\-]*://[^\s/:@'\"<>]+:[^\s/@'\"<>]+@")),
]

# key = value or key: value, where the key names a credential.
ASSIGNMENT = re.compile(
    r"(?i)(?<![A-Za-z0-9])[A-Za-z0-9_.\-]*"
    r"(api[_\-]?key|secret|token|passw(?:or)?d|pass|pwd|passphrase|access[_\-]?key|credential|auth[_\-]?key|key)"
    r"s?[A-Za-z0-9_.\-]*[\"']?\s*[:=]\s*[\"']?([^\s\"'<>\x60,;)]{6,})"
)

PLACEHOLDER = re.compile(
    r"(?i)^(\$\{?[A-Za-z_][A-Za-z0-9_]*\}?|\*+|x{3,}|\.{3,}|none|null|redacted|"
    r"placeholder|example|changeme|your[_\-].*|<.*>|\{\{.*\}\})$"
)


PASSWORD_KEYS = ("passw", "pass", "pwd", "passphrase")


def _looks_like_secret_value(value, keyword=""):
    """A value counts when it is not a placeholder and mixes character classes.

    For a password key, any value of 6 or more characters counts: people pick lowercase words.
    For the bare word "key", the value must be 16 or more characters.
    """
    if PLACEHOLDER.match(value):
        return False
    keyword = keyword.lower()
    if keyword.startswith(PASSWORD_KEYS):
        return True
    if keyword == "key" and len(value) < 16:
        return False
    if len(value) < 8:
        return False
    has_digit = any(c.isdigit() for c in value)
    has_upper = any(c.isupper() for c in value)
    has_lower = any(c.islower() for c in value)
    has_symbol = any(not c.isalnum() for c in value)
    classes = sum([has_digit, has_upper, has_lower, has_symbol])
    return has_digit and classes >= 2 or classes >= 3


def scan_text(text):
    """Return a sorted list of (kind, line_number) for every secret-like string in text.

    Line numbers are 1-based. The matched value is never returned.
    """
    hits = set()
    for lineno, line in enumerate(text.splitlines(), start=1):
        for kind, pattern in PATTERNS:
            if pattern.search(line):
                hits.add((kind, lineno))
        for match in ASSIGNMENT.finditer(line):
            if _looks_like_secret_value(match.group(2), match.group(1)):
                hits.add(("credential_assignment", lineno))
    return sorted(hits, key=lambda h: (h[1], h[0]))


def scan_fields(fields):
    """Scan a mapping of field name -> text. Return a list of {field, kind, line} dicts."""
    out = []
    for field, text in fields.items():
        if not isinstance(text, str):
            continue
        for kind, lineno in scan_text(text):
            out.append({"field": field, "kind": kind, "line": lineno})
    return out


if __name__ == "__main__":
    import json
    import sys

    data = sys.stdin.read()
    hits = scan_text(data)
    print(json.dumps([{"kind": k, "line": n} for k, n in hits]))
    sys.exit(1 if hits else 0)

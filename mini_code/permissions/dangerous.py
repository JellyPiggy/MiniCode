from __future__ import annotations

import re

_DANGEROUS_PATTERNS: list[tuple[re.Pattern[str], str]] = [
    (re.compile(r"rm\s+-[a-z]*r[a-z]*f[a-z]*\s+/\s*$"), "recursive force delete of root"),
    (re.compile(r"mkfs\."), "formatting a disk"),
    (re.compile(r"dd\s+if=.*of=/dev/"), "direct write to disk device"),
    (re.compile(r"chmod\s+-R\s+777\s+/"), "recursive root permission change"),
    (re.compile(r":\(\)\{\s*:\|:&\s*\};:"), "fork bomb"),
    (re.compile(r"curl\s+.*\|\s*(ba)?sh"), "remote script piped to shell"),
    (re.compile(r"wget\s+.*\|\s*(ba)?sh"), "remote script piped to shell"),
    (re.compile(r">\s*/dev/sd"), "overwrite disk device"),
]

_SAFE_COMMANDS = frozenset(
    {
        "ls",
        "dir",
        "pwd",
        "echo",
        "cat",
        "head",
        "tail",
        "wc",
        "find",
        "which",
        "where",
        "whereis",
        "whoami",
        "hostname",
        "uname",
        "date",
        "df",
        "du",
        "env",
        "printenv",
        "file",
        "stat",
        "sort",
        "uniq",
        "tr",
        "cut",
        "awk",
        "sed",
        "grep",
        "diff",
        "git status",
        "git log",
        "git diff",
        "git show",
        "git branch",
        "git tag",
        "git remote",
        "git rev-parse",
        "git ls-files",
        "git blame",
        "git stash list",
        "python --version",
        "python -V",
        "pip list",
        "node -v",
        "npm -v",
    }
)


def is_safe_command(command: str) -> bool:
    trimmed = command.strip()
    if not trimmed:
        return False
    for token in ("|", ";", "&&", ">", "$(", "`"):
        if token in trimmed:
            return False
    for safe in _SAFE_COMMANDS:
        if trimmed == safe or trimmed.startswith(safe + " "):
            return True
    return False


class DangerousCommandDetector:
    def __init__(self, extra_patterns: list[tuple[str, str]] | None = None) -> None:
        self._patterns = list(_DANGEROUS_PATTERNS)
        if extra_patterns:
            for regex, reason in extra_patterns:
                self._patterns.append((re.compile(regex), reason))

    def detect(self, command: str) -> tuple[bool, str]:
        for pattern, reason in self._patterns:
            if pattern.search(command):
                return True, reason
        return False, ""

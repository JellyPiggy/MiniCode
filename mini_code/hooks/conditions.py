from __future__ import annotations

from typing import Any


def matches(matcher: dict[str, Any], context: dict[str, Any]) -> bool:
    if not matcher:
        return True
    for key, expected in matcher.items():
        if key == "contains":
            haystack = " ".join(str(value) for value in context.values())
            if str(expected) not in haystack:
                return False
            continue
        if context.get(key) != expected:
            return False
    return True

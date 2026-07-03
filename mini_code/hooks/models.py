from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any


@dataclass
class HookAction:
    type: str
    value: str = ""
    args: dict[str, Any] = field(default_factory=dict)


@dataclass
class HookDefinition:
    event: str
    actions: list[HookAction]
    name: str = ""
    matcher: dict[str, Any] = field(default_factory=dict)
    enabled: bool = True

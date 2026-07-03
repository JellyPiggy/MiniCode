from __future__ import annotations

from typing import Any

from mini_code.hooks.models import HookAction, HookDefinition


def load_hooks(raw_hooks: list[dict[str, Any]]) -> list[HookDefinition]:
    hooks: list[HookDefinition] = []
    for raw in raw_hooks:
        if not isinstance(raw, dict):
            continue
        event = str(raw.get("event", "")).strip()
        if not event:
            continue
        actions = [_load_action(item) for item in raw.get("actions", []) if isinstance(item, dict)]
        hooks.append(
            HookDefinition(
                event=event,
                actions=actions,
                name=str(raw.get("name", "")),
                matcher=dict(raw.get("matcher", {}) or {}),
                enabled=bool(raw.get("enabled", True)),
            )
        )
    return hooks


def _load_action(raw: dict[str, Any]) -> HookAction:
    action_type = str(raw.get("type") or raw.get("kind") or "").strip()
    value = str(raw.get("value") or raw.get("command") or raw.get("prompt") or raw.get("url") or "")
    args = {key: value for key, value in raw.items() if key not in {"type", "kind", "value", "command", "prompt", "url"}}
    return HookAction(type=action_type, value=value, args=args)

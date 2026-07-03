from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from mini_code.hooks.conditions import matches
from mini_code.hooks.executors import run_action
from mini_code.hooks.models import HookDefinition


@dataclass
class HookRunResult:
    prompts: list[str] = field(default_factory=list)
    outputs: list[str] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)


class HookEngine:
    def __init__(self, hooks: list[HookDefinition] | None = None) -> None:
        self.hooks = hooks or []

    async def run(self, event: str, context: dict[str, Any] | None = None) -> HookRunResult:
        context = context or {}
        result = HookRunResult()
        for hook in self.hooks:
            if not hook.enabled or hook.event != event or not matches(hook.matcher, context):
                continue
            for action in hook.actions:
                action_result = await run_action(action, context)
                if action_result.prompt:
                    result.prompts.append(action_result.prompt)
                if action_result.output:
                    result.outputs.append(action_result.output)
                if action_result.is_error and action_result.output:
                    result.errors.append(action_result.output)
        return result

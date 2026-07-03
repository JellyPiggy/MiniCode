from __future__ import annotations

import asyncio

from mini_code.hooks import HookEngine, load_hooks
from mini_code.hooks.conditions import matches
from mini_code.hooks.models import HookAction, HookDefinition


def test_load_hooks_parses_prompt_and_command_actions() -> None:
    hooks = load_hooks(
        [
            {
                "name": "note",
                "event": "turn_start",
                "matcher": {"tool_name": "ReadFile"},
                "actions": [
                    {"type": "prompt", "value": "remember tests"},
                    {"type": "command", "command": "echo hi"},
                ],
            }
        ]
    )

    assert hooks[0].name == "note"
    assert hooks[0].event == "turn_start"
    assert hooks[0].actions[0].type == "prompt"
    assert hooks[0].actions[1].value == "echo hi"


def test_hook_conditions_match_context() -> None:
    assert matches({"tool_name": "ReadFile"}, {"tool_name": "ReadFile"})
    assert not matches({"tool_name": "WriteFile"}, {"tool_name": "ReadFile"})
    assert matches({"contains": "hello"}, {"output": "well hello"})


def test_hook_engine_collects_prompt_actions() -> None:
    engine = HookEngine(
        [
            HookDefinition(
                event="turn_start",
                actions=[HookAction(type="prompt", value="hook note")],
            )
        ]
    )

    result = asyncio.run(engine.run("turn_start", {}))

    assert result.prompts == ["hook note"]


def test_hook_engine_runs_command_actions() -> None:
    engine = HookEngine(
        [
            HookDefinition(
                event="post_tool_use",
                actions=[HookAction(type="command", value="python -c \"print('hooked')\"")],
            )
        ]
    )

    result = asyncio.run(engine.run("post_tool_use", {}))

    assert "hooked" in result.outputs[0]

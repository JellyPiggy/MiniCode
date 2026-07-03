from __future__ import annotations

import asyncio
from dataclasses import dataclass
from typing import Any

from mini_code.hooks.models import HookAction


@dataclass
class ActionResult:
    output: str = ""
    prompt: str = ""
    is_error: bool = False


async def run_action(action: HookAction, context: dict[str, Any]) -> ActionResult:
    if action.type == "prompt":
        return ActionResult(prompt=action.value)
    if action.type == "command":
        return await _run_command(action.value)
    if action.type == "http":
        return await _run_http(action.value, context)
    if action.type == "agent":
        return ActionResult(output=f"Agent hook requested: {action.value}")
    return ActionResult(output=f"Unknown hook action: {action.type}", is_error=True)


async def _run_command(command: str) -> ActionResult:
    try:
        proc = await asyncio.create_subprocess_shell(
            command,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
        )
        stdout, stderr = await proc.communicate()
    except Exception as exc:
        return ActionResult(output=str(exc), is_error=True)

    output = "\n".join(
        part
        for part in [
            stdout.decode(errors="replace").strip(),
            stderr.decode(errors="replace").strip(),
        ]
        if part
    )
    return ActionResult(output=output, is_error=proc.returncode != 0)


async def _run_http(url: str, context: dict[str, Any]) -> ActionResult:
    try:
        import httpx

        async with httpx.AsyncClient() as client:
            response = await client.post(url, json=context)
        return ActionResult(output=f"HTTP {response.status_code}", is_error=response.is_error)
    except Exception as exc:
        return ActionResult(output=str(exc), is_error=True)

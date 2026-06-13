from __future__ import annotations

import asyncio
import itertools
from dataclasses import dataclass, field
from datetime import datetime, timezone
from enum import Enum
from typing import Awaitable, Callable

from mini_code.agents.models import AgentDefinition
from mini_code.trace import TraceManager


class TaskStatus(str, Enum):
    QUEUED = "queued"
    RUNNING = "running"
    SUCCEEDED = "succeeded"
    FAILED = "failed"


@dataclass
class TaskRecord:
    id: str
    agent_name: str
    prompt: str
    status: TaskStatus = TaskStatus.QUEUED
    result: str = ""
    error: str = ""
    created_at: str = field(
        default_factory=lambda: datetime.now(timezone.utc).isoformat()
    )
    updated_at: str = field(
        default_factory=lambda: datetime.now(timezone.utc).isoformat()
    )


TaskRunner = Callable[[AgentDefinition, str], Awaitable[str]]


class TaskManager:
    def __init__(
        self,
        trace_manager: TraceManager,
        runner: TaskRunner | None = None,
    ) -> None:
        self.trace_manager = trace_manager
        self.runner = runner or self._default_runner
        self._counter = itertools.count(1)
        self._tasks: dict[str, TaskRecord] = {}

    def list(self) -> list[TaskRecord]:
        return list(self._tasks.values())

    def get(self, task_id: str) -> TaskRecord | None:
        return self._tasks.get(task_id)

    async def run(self, agent: AgentDefinition, prompt: str) -> TaskRecord:
        task_id = f"task-{next(self._counter):04d}"
        record = TaskRecord(id=task_id, agent_name=agent.name, prompt=prompt)
        self._tasks[task_id] = record
        self.trace_manager.record(
            "task_queued",
            f"Queued {task_id} for {agent.name}",
            task_id=task_id,
            agent_name=agent.name,
        )
        record.status = TaskStatus.RUNNING
        self._touch(record)
        self.trace_manager.record(
            "task_started",
            f"Started {task_id}",
            task_id=task_id,
            agent_name=agent.name,
        )
        try:
            record.result = await self.runner(agent, prompt)
            record.status = TaskStatus.SUCCEEDED
            self.trace_manager.record(
                "task_succeeded",
                f"Completed {task_id}",
                task_id=task_id,
                agent_name=agent.name,
                data={"result": record.result},
            )
        except Exception as exc:
            record.error = str(exc)
            record.status = TaskStatus.FAILED
            self.trace_manager.record(
                "task_failed",
                f"Failed {task_id}: {exc}",
                task_id=task_id,
                agent_name=agent.name,
            )
        self._touch(record)
        return record

    async def _default_runner(self, agent: AgentDefinition, prompt: str) -> str:
        await asyncio.sleep(0)
        return (
            f"{agent.name} accepted the task.\n\n"
            f"Task:\n{prompt}\n\n"
            f"Subagent instructions:\n{agent.prompt}"
        )

    def _touch(self, record: TaskRecord) -> None:
        record.updated_at = datetime.now(timezone.utc).isoformat()

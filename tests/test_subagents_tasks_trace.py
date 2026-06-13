from __future__ import annotations

import asyncio
from pathlib import Path

from mini_code.agents import AgentLoader, parse_agent_markdown
from mini_code.tasks import TaskManager, TaskStatus
from mini_code.tools.task import Params as TaskParams
from mini_code.tools.task import Task
from mini_code.trace import TraceManager


def test_parse_agent_markdown_with_front_matter(tmp_path: Path) -> None:
    agent = parse_agent_markdown(
        """---
name: reviewer
description: Review code
tools: ["ReadFile"]
---

# Prompt

Find bugs.
""",
        tmp_path / "AGENT.md",
    )

    assert agent.name == "reviewer"
    assert agent.description == "Review code"
    assert agent.tools == ["ReadFile"]
    assert "Find bugs" in agent.prompt


def test_agent_loader_discovers_project_and_builtin_agents(tmp_path: Path) -> None:
    agent_dir = tmp_path / ".mini_code" / "agents" / "docs"
    agent_dir.mkdir(parents=True)
    (agent_dir / "AGENT.md").write_text(
        "---\nname: docs\ndescription: Write docs\n---\nDocument things.",
        encoding="utf-8",
    )

    loader = AgentLoader(str(tmp_path))
    names = {agent.name for agent in loader.discover()}

    assert "docs" in names
    assert "general" in names
    assert "docs: Write docs" in loader.catalog_text()


def test_task_manager_records_trace_events(tmp_path: Path) -> None:
    trace = TraceManager(str(tmp_path))
    manager = TaskManager(trace)
    agent = parse_agent_markdown("---\nname: docs\n---\nDocument things.")

    record = asyncio.run(manager.run(agent, "write README"))

    assert record.status == TaskStatus.SUCCEEDED
    assert record.id == "task-0001"
    events = trace.read_recent()
    assert [event.kind for event in events] == [
        "task_queued",
        "task_started",
        "task_succeeded",
    ]


def test_task_tool_delegates_to_agent(tmp_path: Path) -> None:
    loader = AgentLoader(str(tmp_path))
    trace = TraceManager(str(tmp_path))
    manager = TaskManager(trace)
    tool = Task(agent_loader=loader, task_manager=manager, work_dir=str(tmp_path))

    result = asyncio.run(
        tool.execute(
            TaskParams(
                description="check docs",
                prompt="Inspect docs",
                agent_name="general",
            )
        )
    )

    assert result.is_error is False
    assert "Task task-0001 completed by general" in result.output
    assert len(manager.list()) == 1


def test_task_tool_reports_missing_agent(tmp_path: Path) -> None:
    tool = Task(work_dir=str(tmp_path))

    result = asyncio.run(
        tool.execute(
            TaskParams(
                description="missing",
                prompt="Do it",
                agent_name="missing",
            )
        )
    )

    assert result.is_error is True
    assert "subagent not found" in result.output

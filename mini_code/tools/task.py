from __future__ import annotations

from pydantic import BaseModel, Field

from mini_code.agents import AgentLoader
from mini_code.tasks import TaskManager, TaskStatus
from mini_code.tools.base import Tool, ToolResult
from mini_code.trace import TraceManager


class Params(BaseModel):
    description: str = Field(description="Short description of the delegated task")
    prompt: str = Field(description="Detailed task instructions for the subagent")
    agent_name: str = Field(default="general", description="Subagent name to use")


class Task(Tool):
    name = "Task"
    description = "Delegate a focused task to a configured subagent and return its result."
    params_model = Params
    category = "command"
    is_concurrency_safe = False

    def __init__(
        self,
        agent_loader: AgentLoader | None = None,
        task_manager: TaskManager | None = None,
        work_dir: str = ".",
    ) -> None:
        self.agent_loader = agent_loader or AgentLoader(work_dir)
        self.task_manager = task_manager or TaskManager(TraceManager(work_dir))

    async def execute(self, params: Params) -> ToolResult:
        agent = self.agent_loader.load(params.agent_name)
        if agent is None:
            return ToolResult(
                output=f"Error: subagent not found: {params.agent_name}",
                is_error=True,
            )

        record = await self.task_manager.run(agent, params.prompt)
        if record.status == TaskStatus.FAILED:
            return ToolResult(
                output=f"Task {record.id} failed: {record.error}",
                is_error=True,
            )

        return ToolResult(
            output=(
                f"Task {record.id} completed by {record.agent_name}.\n"
                f"Description: {params.description}\n\n{record.result}"
            )
        )

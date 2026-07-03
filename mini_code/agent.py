from __future__ import annotations

import asyncio
import time
from dataclasses import dataclass, field
from enum import Enum
from typing import Any, AsyncIterator, Callable

from pydantic import ValidationError

from mini_code.client import LLMClient
from mini_code.context import (
    CompactEvent,
    apply_tool_result_budget,
    auto_compact,
    create_replacement_state,
    ensure_session_dir,
)
from mini_code.conversation import (
    ConversationManager,
    ThinkingBlock as ConversationThinkingBlock,
    ToolResultBlock,
    ToolUseBlock,
)
from mini_code.events import (
    StreamEnd,
    StreamEvent,
    TextDelta,
    ThinkingComplete,
    ThinkingDelta,
    ToolCallComplete,
)
from mini_code.hooks import HookEngine
from mini_code.permissions import PermissionChecker, PermissionMode, Rule, extract_content
from mini_code.prompts import build_environment_context, build_system_prompt
from mini_code.tools import ToolRegistry
from mini_code.tools.base import ToolResult

MAX_OUTPUT_CHARS = 10_000


@dataclass
class StreamText:
    text: str


@dataclass
class ThinkingText:
    text: str


@dataclass
class RetryEvent:
    reason: str
    wait: float = 0.0


@dataclass
class ToolUseEvent:
    tool_name: str
    tool_id: str
    arguments: dict[str, Any]


@dataclass
class ToolResultEvent:
    tool_id: str
    tool_name: str
    output: str
    is_error: bool
    elapsed: float


@dataclass
class TurnComplete:
    turn: int


@dataclass
class LoopComplete:
    total_turns: int


@dataclass
class UsageEvent:
    input_tokens: int
    output_tokens: int


@dataclass
class ErrorEvent:
    message: str


class PermissionResponse(Enum):
    ALLOW = "allow"
    DENY = "deny"
    ALLOW_ALWAYS = "allow_always"


@dataclass
class PermissionRequest:
    tool_name: str
    description: str
    future: asyncio.Future[PermissionResponse]


AgentEvent = (
    StreamText
    | ThinkingText
    | RetryEvent
    | ToolUseEvent
    | ToolResultEvent
    | TurnComplete
    | LoopComplete
    | UsageEvent
    | ErrorEvent
    | PermissionRequest
)


@dataclass
class ThinkingBlock:
    thinking: str
    signature: str


@dataclass
class LLMResponse:
    text: str = ""
    tool_calls: list[ToolCallComplete] = field(default_factory=list)
    thinking_blocks: list[ThinkingBlock] = field(default_factory=list)
    stop_reason: str = ""
    input_tokens: int = 0
    output_tokens: int = 0
    cache_read: int = 0
    cache_creation: int = 0


class StreamCollector:
    def __init__(self) -> None:
        self.response = LLMResponse()

    async def consume(self, stream: AsyncIterator[StreamEvent]) -> AsyncIterator[AgentEvent]:
        async for event in stream:
            if isinstance(event, TextDelta):
                self.response.text += event.text
                yield StreamText(text=event.text)
            elif isinstance(event, ThinkingDelta):
                yield ThinkingText(text=event.text)
            elif isinstance(event, ThinkingComplete):
                self.response.thinking_blocks.append(
                    ThinkingBlock(thinking=event.thinking, signature=event.signature)
                )
            elif isinstance(event, ToolCallComplete):
                self.response.tool_calls.append(event)
                yield ToolUseEvent(
                    tool_name=event.tool_name,
                    tool_id=event.tool_id,
                    arguments=event.arguments,
                )
            elif isinstance(event, StreamEnd):
                self.response.stop_reason = event.stop_reason
                self.response.input_tokens = event.input_tokens
                self.response.output_tokens = event.output_tokens
                self.response.cache_read = event.cache_read
                self.response.cache_creation = event.cache_creation


@dataclass
class ToolBatch:
    concurrent: bool
    calls: list[ToolCallComplete]


def partition_tool_calls(
    tool_calls: list[ToolCallComplete],
    registry: ToolRegistry,
) -> list[ToolBatch]:
    batches: list[ToolBatch] = []
    for tool_call in tool_calls:
        tool = registry.get(tool_call.tool_name)
        safe = (
            tool is not None
            and tool.is_concurrency_safe
            and registry.is_enabled(tool_call.tool_name)
        )
        if safe and batches and batches[-1].concurrent:
            batches[-1].calls.append(tool_call)
        else:
            batches.append(ToolBatch(concurrent=safe, calls=[tool_call]))
    return batches


@dataclass
class _ToolExecResult:
    tool_id: str
    tool_name: str
    result: ToolResult
    elapsed: float
    is_unknown: bool = False


def _parse_params(params_model: Any, arguments: dict[str, Any]) -> Any:
    if hasattr(params_model, "model_validate"):
        return params_model.model_validate(arguments)
    return params_model(**arguments)


class Agent:
    def __init__(
        self,
        client: LLMClient,
        registry: ToolRegistry,
        protocol: str,
        work_dir: str = ".",
        max_iterations: int = 50,
        permission_checker: PermissionChecker | None = None,
        context_window: int = 200_000,
        instructions_content: str = "",
        hook_engine: HookEngine | None = None,
    ) -> None:
        self.client = client
        self.registry = registry
        self.protocol = protocol
        self.work_dir = work_dir
        self.max_iterations = max_iterations
        self.permission_checker = permission_checker
        self.permission_mode = (
            permission_checker.mode if permission_checker else PermissionMode.DEFAULT
        )
        self.context_window = context_window
        self.instructions_content = instructions_content
        self.hook_engine = hook_engine
        self._hook_prompts: list[str] = []
        self.total_input_tokens = 0
        self.total_output_tokens = 0
        self.active_skills: dict[str, str] = {}
        self._skill_catalog = ""
        self._agent_catalog = ""
        self.session: Any = None
        self.session_dir = ensure_session_dir(work_dir)
        self.replacement_state = create_replacement_state()

    @property
    def plan_mode(self) -> bool:
        return self.permission_mode == PermissionMode.PLAN

    def set_permission_mode(self, mode: PermissionMode) -> None:
        self.permission_mode = mode
        if self.permission_checker:
            self.permission_checker.mode = mode

    def activate_skill(self, name: str, prompt_body: str) -> None:
        self.active_skills[name] = prompt_body

    def clear_active_skills(self) -> None:
        self.active_skills.clear()

    def set_skill_catalog(self, catalog: str) -> None:
        self._skill_catalog = catalog

    def set_agent_catalog(self, catalog: str) -> None:
        self._agent_catalog = catalog

    async def run(self, conversation: ConversationManager) -> AsyncIterator[AgentEvent]:
        if self.hook_engine is not None:
            start_hooks = await self.hook_engine.run(
                "session_start",
                {"work_dir": self.work_dir},
            )
            self._hook_prompts.extend(start_hooks.prompts)
        env_context = build_environment_context(
            self.work_dir,
            active_skills=self.active_skills,
            skill_catalog=self._skill_catalog,
            agent_catalog=self._agent_catalog,
        )
        conversation.inject_environment(env_context)
        conversation.inject_long_term_memory(self.instructions_content, "")

        consecutive_unknown = 0

        for iteration in range(1, self.max_iterations + 1):
            if self.hook_engine is not None:
                turn_hooks = await self.hook_engine.run(
                    "turn_start",
                    {"work_dir": self.work_dir, "iteration": iteration},
                )
                self._hook_prompts.extend(turn_hooks.prompts)
            system = build_system_prompt(
                hook_prompts=self._hook_prompts,
                custom_instructions=self.instructions_content,
                work_dir=self.work_dir,
            )
            tools = self.registry.get_all_schemas(self.protocol)
            collector = StreamCollector()
            compact_result = await auto_compact(
                conversation,
                self.client,
                self.context_window,
                self.session_dir,
                protocol=self.protocol,
            )
            if isinstance(compact_result, str):
                yield ErrorEvent(compact_result)
            elif isinstance(compact_result, CompactEvent):
                yield ErrorEvent(f"Context compacted from {compact_result.before_tokens} tokens")

            api_conversation, _records = apply_tool_result_budget(
                conversation,
                self.session_dir,
                self.replacement_state,
            )

            async for event in collector.consume(
                self.client.stream(api_conversation, system=system, tools=tools)
            ):
                yield event

            response = collector.response
            self.total_input_tokens += response.input_tokens
            self.total_output_tokens += response.output_tokens
            yield UsageEvent(
                input_tokens=self.total_input_tokens,
                output_tokens=self.total_output_tokens,
            )

            thinking_blocks = [
                ConversationThinkingBlock(
                    thinking=item.thinking,
                    signature=item.signature,
                )
                for item in response.thinking_blocks
            ]

            if not response.tool_calls:
                conversation.add_assistant_message(
                    response.text,
                    thinking_blocks=thinking_blocks,
                )
                self._persist_latest(conversation)
                yield LoopComplete(total_turns=iteration)
                return

            tool_uses = [
                ToolUseBlock(
                    tool_use_id=call.tool_id,
                    tool_name=call.tool_name,
                    arguments=call.arguments,
                )
                for call in response.tool_calls
            ]
            conversation.add_assistant_message(
                response.text,
                tool_uses=tool_uses,
                thinking_blocks=thinking_blocks,
            )
            self._persist_latest(conversation)
            conversation.record_usage_anchor(
                response.input_tokens,
                response.output_tokens,
                response.cache_read,
                response.cache_creation,
            )

            exec_results: list[_ToolExecResult] = []
            for batch in partition_tool_calls(response.tool_calls, self.registry):
                authorized_calls: list[ToolCallComplete] = []
                for call in batch.calls:
                    unavailable = self._tool_unavailable_result(call)
                    if unavailable is not None:
                        exec_results.append(unavailable)
                        continue

                    permission_result = self._permission_denial_result(call)
                    if permission_result is not None:
                        exec_results.append(permission_result)
                        continue

                    request = self._permission_request(call)
                    if request is not None:
                        yield request
                        permission_response = await request.future
                        if permission_response == PermissionResponse.DENY:
                            exec_results.append(
                                self._permission_denied_by_user_result(call)
                            )
                            continue
                        if permission_response == PermissionResponse.ALLOW_ALWAYS:
                            self._append_allow_rule(call)

                    authorized_calls.append(call)

                if not authorized_calls:
                    continue

                if batch.concurrent and len(authorized_calls) > 1:
                    exec_results.extend(
                        await asyncio.gather(
                            *(self._execute_tool(call) for call in authorized_calls)
                        )
                    )
                else:
                    for call in authorized_calls:
                        exec_results.append(await self._execute_tool(call))

            tool_results: list[ToolResultBlock] = []
            for item in exec_results:
                if item.is_unknown:
                    consecutive_unknown += 1
                else:
                    consecutive_unknown = 0

                output = self._truncate_output(item.result.output)
                yield ToolResultEvent(
                    tool_id=item.tool_id,
                    tool_name=item.tool_name,
                    output=output,
                    is_error=item.result.is_error,
                    elapsed=item.elapsed,
                )
                tool_results.append(
                    ToolResultBlock(
                        tool_use_id=item.tool_id,
                        content=output,
                        is_error=item.result.is_error,
                    )
                )

            conversation.add_tool_results_message(tool_results)
            self._persist_latest(conversation)

            if consecutive_unknown >= 3:
                yield ErrorEvent(
                    message="Agent terminated: too many consecutive unknown tool calls"
                )
                return

            yield TurnComplete(turn=iteration)

        yield ErrorEvent(message=f"Agent reached maximum iterations ({self.max_iterations})")

    async def _execute_tool(self, call: ToolCallComplete) -> _ToolExecResult:
        tool = self.registry.get(call.tool_name)
        start = time.monotonic()

        if tool is None:
            return _ToolExecResult(
                tool_id=call.tool_id,
                tool_name=call.tool_name,
                result=ToolResult(
                    output=f"Error: unknown tool '{call.tool_name}'",
                    is_error=True,
                ),
                elapsed=time.monotonic() - start,
                is_unknown=True,
            )

        if not self.registry.is_enabled(call.tool_name):
            return _ToolExecResult(
                tool_id=call.tool_id,
                tool_name=call.tool_name,
                result=ToolResult(
                    output=f"Error: tool '{call.tool_name}' is disabled",
                    is_error=True,
                ),
                elapsed=time.monotonic() - start,
            )

        try:
            params = _parse_params(tool.params_model, call.arguments)
            if self.hook_engine is not None:
                await self.hook_engine.run(
                    "pre_tool_use",
                    {
                        "tool_name": call.tool_name,
                        "tool_id": call.tool_id,
                        "arguments": call.arguments,
                        "work_dir": self.work_dir,
                    },
                )
            result = await tool.execute(params)
        except ValidationError as exc:
            result = ToolResult(
                output=f"Parameter validation error: {exc}",
                is_error=True,
            )
        except Exception as exc:
            result = ToolResult(output=f"Tool execution error: {exc}", is_error=True)

        if self.hook_engine is not None:
            hook_result = await self.hook_engine.run(
                "post_tool_use",
                {
                    "tool_name": call.tool_name,
                    "tool_id": call.tool_id,
                    "arguments": call.arguments,
                    "output": result.output,
                    "is_error": result.is_error,
                    "work_dir": self.work_dir,
                },
            )
            self._hook_prompts.extend(hook_result.prompts)
            if hook_result.outputs:
                result.output += "\n\nHook output:\n" + "\n".join(hook_result.outputs)

        return _ToolExecResult(
            tool_id=call.tool_id,
            tool_name=call.tool_name,
            result=result,
            elapsed=time.monotonic() - start,
        )

    def _tool_unavailable_result(
        self,
        call: ToolCallComplete,
    ) -> _ToolExecResult | None:
        tool = self.registry.get(call.tool_name)
        if tool is None:
            return _ToolExecResult(
                tool_id=call.tool_id,
                tool_name=call.tool_name,
                result=ToolResult(
                    output=f"Error: unknown tool '{call.tool_name}'",
                    is_error=True,
                ),
                elapsed=0.0,
                is_unknown=True,
            )
        if not self.registry.is_enabled(call.tool_name):
            return _ToolExecResult(
                tool_id=call.tool_id,
                tool_name=call.tool_name,
                result=ToolResult(
                    output=f"Error: tool '{call.tool_name}' is disabled",
                    is_error=True,
                ),
                elapsed=0.0,
            )
        return None

    def _permission_denial_result(
        self,
        call: ToolCallComplete,
    ) -> _ToolExecResult | None:
        if not self.permission_checker:
            return None
        tool = self.registry.get(call.tool_name)
        if tool is None:
            return None
        decision = self.permission_checker.check(tool, call.arguments)
        if decision.effect != "deny":
            return None
        return _ToolExecResult(
            tool_id=call.tool_id,
            tool_name=call.tool_name,
            result=ToolResult(
                output=f"Permission denied: {decision.reason}",
                is_error=True,
            ),
            elapsed=0.0,
        )

    def _permission_request(self, call: ToolCallComplete) -> PermissionRequest | None:
        if not self.permission_checker:
            return None
        tool = self.registry.get(call.tool_name)
        if tool is None:
            return None
        decision = self.permission_checker.check(tool, call.arguments)
        if decision.effect != "ask":
            return None
        loop = asyncio.get_running_loop()
        future: asyncio.Future[PermissionResponse] = loop.create_future()
        return PermissionRequest(
            tool_name=call.tool_name,
            description=self._permission_description(call),
            future=future,
        )

    def _permission_denied_by_user_result(
        self,
        call: ToolCallComplete,
    ) -> _ToolExecResult:
        return _ToolExecResult(
            tool_id=call.tool_id,
            tool_name=call.tool_name,
            result=ToolResult(
                output="Permission denied: user rejected the operation",
                is_error=True,
            ),
            elapsed=0.0,
        )

    def _append_allow_rule(self, call: ToolCallComplete) -> None:
        if not self.permission_checker:
            return
        content = extract_content(call.tool_name, call.arguments)
        pattern = f"{content[:60]}*" if len(content) > 60 else f"{content}*"
        self.permission_checker.rule_engine.append_local_rule(
            Rule(call.tool_name, pattern, "allow")
        )

    def _permission_description(self, call: ToolCallComplete) -> str:
        if call.tool_name == "Bash":
            return str(call.arguments.get("command", call.tool_name))
        if call.tool_name in ("ReadFile", "WriteFile", "EditFile"):
            return str(call.arguments.get("file_path", call.tool_name))
        return str(call.arguments)

    async def run_to_completion(
        self,
        task: str,
        conversation: ConversationManager | None = None,
        event_callback: Callable[[dict[str, Any]], None] | None = None,
    ) -> str:
        conversation = conversation or ConversationManager()
        if task:
            conversation.add_user_message(task)

        current_text = ""
        last_text = ""
        async for event in self.run(conversation):
            if isinstance(event, StreamText):
                current_text += event.text
                if event_callback:
                    event_callback({"type": "stream_text", "text": event.text})
            elif isinstance(event, TurnComplete):
                current_text = ""
            elif isinstance(event, LoopComplete):
                last_text = current_text
            elif isinstance(event, PermissionRequest):
                if not event.future.done():
                    event.future.set_result(PermissionResponse.DENY)
            elif isinstance(event, ToolUseEvent) and event_callback:
                event_callback(
                    {
                        "type": "tool_use",
                        "toolName": event.tool_name,
                        "args": event.arguments,
                    }
                )
            elif isinstance(event, UsageEvent) and event_callback:
                event_callback(
                    {
                        "type": "usage",
                        "usage": {
                            "inputTokens": event.input_tokens,
                            "outputTokens": event.output_tokens,
                        },
                    }
                )

        return last_text

    def _truncate_output(self, output: str) -> str:
        if len(output) <= MAX_OUTPUT_CHARS:
            return output
        return output[:MAX_OUTPUT_CHARS] + "\n... (output truncated)"

    def _persist_latest(self, conversation: ConversationManager) -> None:
        if self.session is None or not conversation.history:
            return
        self.session.append(conversation.history[-1])

    async def manual_compact(self, conversation: ConversationManager) -> CompactEvent | ErrorEvent:
        result = await auto_compact(
            conversation,
            self.client,
            self.context_window,
            self.session_dir,
            protocol=self.protocol,
            manual=True,
        )
        if isinstance(result, CompactEvent):
            return result
        return ErrorEvent(result or "Compaction skipped: not enough history to summarize")


class InteractiveAgent(Agent):
    def __init__(self, *args: Any, permission_handler: Callable[[PermissionRequest], Any] | None = None, **kwargs: Any) -> None:
        super().__init__(*args, **kwargs)
        self.permission_handler = permission_handler

    def _permission_request(self, call: ToolCallComplete) -> PermissionRequest | None:
        request = super()._permission_request(call)
        if request is None or self.permission_handler is None:
            return request
        result = self.permission_handler(request)
        if asyncio.iscoroutine(result):
            asyncio.create_task(result)
        return request

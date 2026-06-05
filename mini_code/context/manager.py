from __future__ import annotations

import os
import re
import shutil
from dataclasses import dataclass, field
from pathlib import Path

from mini_code.conversation import ConversationManager, Message, ToolResultBlock, estimate_tokens
from mini_code.events import StreamEnd, TextDelta

SINGLE_RESULT_CHAR_LIMIT = 50_000
AGGREGATE_CHAR_LIMIT = 200_000
PREVIEW_CHARS = 2_000
PERSISTED_TAG = "<persisted-output>"
SESSION_SUBDIR = ".mini_code/session/tool-results"

SUMMARY_OUTPUT_RESERVE = 20_000
AUTO_COMPACT_SAFETY_MARGIN = 13_000
MANUAL_COMPACT_SAFETY_MARGIN = 3_000
KEEP_RECENT_TOKENS = 10_000
MIN_KEEP_MESSAGES = 5
MIN_SUMMARIZE_PREFIX_TOKENS = 2_000


@dataclass
class CompactBoundary:
    summary: str
    keep: list[Message]


@dataclass
class CompactEvent:
    before_tokens: int
    boundary: CompactBoundary | None = None


@dataclass
class ContentReplacementState:
    seen_ids: set[str] = field(default_factory=set)
    replacements: dict[str, str] = field(default_factory=dict)


@dataclass
class ContentReplacementRecord:
    tool_use_id: str
    replacement: str
    kind: str = "tool-result"


def create_replacement_state() -> ContentReplacementState:
    return ContentReplacementState()


def ensure_session_dir(work_dir: str) -> Path:
    session_dir = Path(work_dir) / SESSION_SUBDIR
    session_dir.mkdir(parents=True, exist_ok=True)
    return session_dir


def cleanup_tool_results(session_dir: Path) -> None:
    if session_dir.exists():
        shutil.rmtree(session_dir)
    session_dir.mkdir(parents=True, exist_ok=True)


def persist_tool_result(tool_use_id: str, content: str, session_dir: Path) -> Path:
    session_dir.mkdir(parents=True, exist_ok=True)
    file_path = session_dir / f"{tool_use_id}.txt"
    try:
        fd = os.open(str(file_path), os.O_WRONLY | os.O_CREAT | os.O_EXCL)
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            fh.write(content)
    except FileExistsError:
        pass
    return file_path


def make_persisted_preview(content: str, file_path: Path) -> str:
    size_kb = len(content.encode("utf-8")) // 1024
    preview = content[:PREVIEW_CHARS]
    return (
        f"{PERSISTED_TAG}\n"
        f"Output is too large ({size_kb}KB). Full content saved to:\n"
        f"{file_path}\n\n"
        f"Preview:\n{preview}\n"
        f"</persisted-output>"
    )


def apply_tool_result_budget(
    conversation: ConversationManager,
    session_dir: Path,
    state: ContentReplacementState,
) -> tuple[ConversationManager, list[ContentReplacementRecord]]:
    records: list[ContentReplacementRecord] = []
    new_history: list[Message] = []

    for message in conversation.history:
        if not message.tool_results:
            new_history.append(message)
            continue

        new_results: list[ToolResultBlock] = []
        for result in message.tool_results:
            replacement = state.replacements.get(result.tool_use_id)
            if replacement is None and result.tool_use_id not in state.seen_ids:
                state.seen_ids.add(result.tool_use_id)
                if len(result.content) > SINGLE_RESULT_CHAR_LIMIT:
                    path = persist_tool_result(result.tool_use_id, result.content, session_dir)
                    replacement = make_persisted_preview(result.content, path)
                    state.replacements[result.tool_use_id] = replacement
                    records.append(ContentReplacementRecord(result.tool_use_id, replacement))
            new_results.append(
                ToolResultBlock(
                    tool_use_id=result.tool_use_id,
                    content=replacement if replacement is not None else result.content,
                    is_error=result.is_error,
                )
            )
        new_history.append(
            Message(
                role=message.role,
                content=message.content,
                tool_uses=list(message.tool_uses),
                tool_results=new_results,
                thinking_blocks=list(message.thinking_blocks),
            )
        )

    aggregate = sum(
        len(result.content)
        for message in new_history
        for result in message.tool_results
    )
    if aggregate > AGGREGATE_CHAR_LIMIT:
        for message in new_history:
            for result in message.tool_results:
                if len(result.content) <= PREVIEW_CHARS or result.content.startswith(PERSISTED_TAG):
                    continue
                path = persist_tool_result(result.tool_use_id, result.content, session_dir)
                replacement = make_persisted_preview(result.content, path)
                result.content = replacement
                state.replacements[result.tool_use_id] = replacement
                records.append(ContentReplacementRecord(result.tool_use_id, replacement))
                aggregate = sum(
                    len(item.content)
                    for msg in new_history
                    for item in msg.tool_results
                )
                if aggregate <= AGGREGATE_CHAR_LIMIT:
                    break
            if aggregate <= AGGREGATE_CHAR_LIMIT:
                break

    copy = ConversationManager()
    copy.replace_history(new_history)
    return copy, records


def compute_compact_threshold(context_window: int, manual: bool = False) -> int:
    margin = MANUAL_COMPACT_SAFETY_MARGIN if manual else AUTO_COMPACT_SAFETY_MARGIN
    return max(context_window - SUMMARY_OUTPUT_RESERVE - margin, context_window // 2)


def should_auto_compact(last_input_tokens: int, context_window: int) -> bool:
    return last_input_tokens >= compute_compact_threshold(context_window)


def extract_summary(llm_output: str) -> str:
    match = re.search(r"<summary>\s*(.*?)\s*</summary>", llm_output, re.DOTALL)
    if match:
        return match.group(1).strip()
    return llm_output.strip()


class CompactCircuitBreaker:
    def __init__(self, max_failures: int = 3) -> None:
        self.max_failures = max_failures
        self.failures = 0

    def is_open(self) -> bool:
        return self.failures >= self.max_failures

    def record_failure(self) -> None:
        self.failures += 1

    def record_success(self) -> None:
        self.failures = 0


def build_compact_messages(summary: str) -> list[Message]:
    return [
        Message(
            role="user",
            content=(
                "This conversation was compacted. Summary of earlier context:\n\n"
                + summary
            ),
        ),
        Message(role="assistant", content="I will continue from the compacted context."),
    ]


def _compute_keep_start_index(messages: list[Message]) -> int:
    if not messages:
        return 0
    total = 0
    count = 0
    index = len(messages)
    for index in range(len(messages) - 1, -1, -1):
        total += estimate_tokens([messages[index]])
        count += 1
        if total >= KEEP_RECENT_TOKENS or count >= MIN_KEEP_MESSAGES:
            break
    return max(index, 0)


def _prefix_too_small_to_compact(prefix: list[Message]) -> bool:
    return estimate_tokens(prefix) < MIN_SUMMARIZE_PREFIX_TOKENS


async def _summarize_prefix(client, prefix: list[Message], protocol: str) -> str:
    summary_conv = ConversationManager(list(prefix))
    summary_conv.add_user_message(
        "Summarize the conversation above for later continuation. "
        "Respond inside <summary> tags."
    )
    collected = ""
    async for event in client.stream(summary_conv, system="You summarize conversations."):
        if isinstance(event, TextDelta):
            collected += event.text
        elif isinstance(event, StreamEnd):
            pass
    return extract_summary(collected)


async def auto_compact(
    conversation: ConversationManager,
    client,
    context_window: int,
    session_dir: Path,
    protocol: str = "anthropic",
    manual: bool = False,
    breaker: CompactCircuitBreaker | None = None,
    **_: object,
) -> CompactEvent | str | None:
    if breaker and breaker.is_open():
        return "Compaction disabled after repeated failures"

    before_tokens = conversation.current_tokens()
    if not manual and not should_auto_compact(before_tokens, context_window):
        return None

    keep_start = _compute_keep_start_index(conversation.history)
    prefix = conversation.history[:keep_start]
    keep = conversation.history[keep_start:]
    if not prefix or _prefix_too_small_to_compact(prefix):
        return None

    try:
        summary = await _summarize_prefix(client, prefix, protocol)
    except Exception as exc:
        if breaker:
            breaker.record_failure()
        return f"Compaction failed: {exc}"

    if not summary:
        if breaker:
            breaker.record_failure()
        return "Compaction failed: empty summary"

    boundary = CompactBoundary(summary=summary, keep=list(keep))
    conversation.replace_history(build_compact_messages(summary) + keep)
    if breaker:
        breaker.record_success()
    return CompactEvent(before_tokens=before_tokens, boundary=boundary)

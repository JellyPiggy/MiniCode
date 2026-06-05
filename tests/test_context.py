from __future__ import annotations

import asyncio
from pathlib import Path
from typing import AsyncIterator

from mini_code.context import (
    AGGREGATE_CHAR_LIMIT,
    PERSISTED_TAG,
    SINGLE_RESULT_CHAR_LIMIT,
    CompactCircuitBreaker,
    CompactEvent,
    apply_tool_result_budget,
    auto_compact,
    build_compact_messages,
    cleanup_tool_results,
    compute_compact_threshold,
    create_replacement_state,
    ensure_session_dir,
    extract_summary,
    make_persisted_preview,
    persist_tool_result,
    should_auto_compact,
)
from mini_code.conversation import ConversationManager, Message, ToolResultBlock
from mini_code.events import StreamEnd, StreamEvent, TextDelta


class SummaryClient:
    async def stream(
        self,
        conversation: ConversationManager,
        system: str = "",
        tools: list[dict] | None = None,
    ) -> AsyncIterator[StreamEvent]:
        yield TextDelta("<summary>compact summary</summary>")
        yield StreamEnd("end_turn", input_tokens=1, output_tokens=1)


def test_persist_tool_result_is_idempotent(tmp_path: Path) -> None:
    path = persist_tool_result("t1", "first", tmp_path)
    persist_tool_result("t1", "second", tmp_path)

    assert path.read_text(encoding="utf-8") == "first"


def test_make_persisted_preview_contains_path_and_preview(tmp_path: Path) -> None:
    preview = make_persisted_preview("abc" * 1000, tmp_path / "t1.txt")

    assert preview.startswith(PERSISTED_TAG)
    assert "t1.txt" in preview
    assert "abc" in preview


def test_apply_tool_result_budget_persists_oversized_result(tmp_path: Path) -> None:
    conv = ConversationManager()
    content = "x" * (SINGLE_RESULT_CHAR_LIMIT + 1)
    conv.add_tool_results_message([ToolResultBlock("t1", content)])
    state = create_replacement_state()

    api_conv, records = apply_tool_result_budget(conv, tmp_path, state)

    assert api_conv.history[0].tool_results[0].content.startswith(PERSISTED_TAG)
    assert (tmp_path / "t1.txt").exists()
    assert len(records) == 1
    assert conv.history[0].tool_results[0].content == content


def test_apply_tool_result_budget_reduces_aggregate(tmp_path: Path) -> None:
    conv = ConversationManager()
    conv.add_tool_results_message(
        [
            ToolResultBlock("t1", "a" * (AGGREGATE_CHAR_LIMIT // 2)),
            ToolResultBlock("t2", "b" * (AGGREGATE_CHAR_LIMIT // 2 + 10_000)),
        ]
    )

    api_conv, _ = apply_tool_result_budget(conv, tmp_path, create_replacement_state())
    total = sum(len(result.content) for result in api_conv.history[0].tool_results)

    assert total <= AGGREGATE_CHAR_LIMIT


def test_compact_thresholds_and_summary_extraction() -> None:
    assert compute_compact_threshold(200_000) == 167_000
    assert compute_compact_threshold(200_000, manual=True) == 177_000
    assert should_auto_compact(167_000, 200_000) is True
    assert should_auto_compact(100_000, 200_000) is False
    assert extract_summary("<summary>hello</summary>") == "hello"
    assert extract_summary("plain") == "plain"


def test_compact_circuit_breaker() -> None:
    breaker = CompactCircuitBreaker(max_failures=2)
    breaker.record_failure()
    assert breaker.is_open() is False
    breaker.record_failure()
    assert breaker.is_open() is True
    breaker.record_success()
    assert breaker.is_open() is False


def test_build_compact_messages() -> None:
    messages = build_compact_messages("summary")

    assert len(messages) == 2
    assert "summary" in messages[0].content


def test_session_dir_helpers(tmp_path: Path) -> None:
    session_dir = ensure_session_dir(str(tmp_path))
    (session_dir / "x.txt").write_text("x", encoding="utf-8")

    cleanup_tool_results(session_dir)

    assert session_dir.exists()
    assert list(session_dir.iterdir()) == []


def test_auto_compact_replaces_prefix_and_keeps_tail(tmp_path: Path) -> None:
    conv = ConversationManager()
    for index in range(12):
        conv.add_user_message(f"old {index} " + "x" * 3000)
    conv.add_user_message("recent tail")
    conv.record_usage_anchor(input_tokens=200_000)

    result = asyncio.run(
        auto_compact(conv, SummaryClient(), 200_000, tmp_path)
    )

    assert isinstance(result, CompactEvent)
    assert result.boundary is not None
    assert result.boundary.summary == "compact summary"
    assert any("compact summary" in message.content for message in conv.history)
    assert conv.history[-1].content == "recent tail"
    assert conv.baseline_tokens == 0

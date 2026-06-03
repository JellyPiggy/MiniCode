from __future__ import annotations

import asyncio
from datetime import datetime, timedelta, timezone
from pathlib import Path

from mini_code.conversation import Message, ToolResultBlock, ToolUseBlock
from mini_code.memory import (
    MemoryManager,
    RecordType,
    SessionManager,
    SessionMeta,
    SessionRecord,
    generate_session_summary,
    records_to_messages,
    validate_message_chain,
)
from mini_code.conversation import ConversationManager


def test_session_record_roundtrip_user_message() -> None:
    record = SessionRecord.from_message(Message(role="user", content="hello"))[0]
    restored = SessionRecord.from_jsonl(record.to_jsonl())

    assert restored is not None
    assert restored.type == RecordType.USER
    assert restored.content == "hello"


def test_session_record_assistant_with_tool_use() -> None:
    records = SessionRecord.from_message(
        Message(
            role="assistant",
            content="Let me read",
            tool_uses=[
                ToolUseBlock("t1", "ReadFile", {"file_path": "README.md"})
            ],
        )
    )

    assert records[0].type == RecordType.ASSISTANT
    assert records[0].content[0]["type"] == "text"
    assert records[0].content[1]["type"] == "tool_use"


def test_records_to_messages_groups_tool_results() -> None:
    now = datetime.now(timezone.utc)
    records = [
        SessionRecord(RecordType.TOOL_RESULT, "one", now, tool_use_id="t1"),
        SessionRecord(RecordType.TOOL_RESULT, "two", now, tool_use_id="t2", is_error=True),
    ]

    messages = records_to_messages(records)

    assert len(messages) == 1
    assert messages[0].tool_results[0].tool_use_id == "t1"
    assert messages[0].tool_results[1].is_error is True


def test_validate_message_chain_returns_last_complete_index() -> None:
    now = datetime.now(timezone.utc)
    records = [
        SessionRecord(
            RecordType.ASSISTANT,
            [{"type": "tool_use", "id": "t1", "name": "ReadFile", "input": {}}],
            now,
        ),
        SessionRecord(RecordType.TOOL_RESULT, "ok", now, tool_use_id="t1"),
        SessionRecord(
            RecordType.ASSISTANT,
            [{"type": "tool_use", "id": "t2", "name": "ReadFile", "input": {}}],
            now,
        ),
    ]

    assert validate_message_chain(records) == 2


def test_session_manager_create_list_resume_delete(tmp_path: Path) -> None:
    manager = SessionManager(str(tmp_path))
    session = manager.create()
    session.append(Message(role="user", content="first question"))
    session.append(Message(role="assistant", content="answer"))
    session_id = session.session_id
    session.close()

    metas = manager.list()
    assert len(metas) == 1
    assert metas[0].title == "first question"

    resumed = manager.resume(session_id)
    assert resumed is not None
    assert len(resumed.conversation.history) == 2
    resumed.session.close()

    assert manager.delete(session_id) is True
    assert manager.list() == []


def test_session_manager_cleanup_removes_old_sessions(tmp_path: Path) -> None:
    manager = SessionManager(str(tmp_path))
    session = manager.create()
    session.meta.last_active = datetime.now(timezone.utc) - timedelta(days=40)
    session.meta.save(manager._sessions_dir / f"{session.session_id}.meta")
    session_id = session.session_id
    session.close()

    assert manager.cleanup(max_age_days=30) == 1
    assert manager.resume(session_id) is None


def test_session_meta_roundtrip(tmp_path: Path) -> None:
    path = tmp_path / "s.meta"
    meta = SessionMeta(id="s", title="Title", summary="Summary", message_count=3)

    meta.save(path)
    loaded = SessionMeta.load(path)

    assert loaded is not None
    assert loaded.id == "s"
    assert loaded.title == "Title"
    assert loaded.summary == "Summary"
    assert loaded.message_count == 3


def test_memory_manager_remember_load_display_and_clear(tmp_path: Path, monkeypatch) -> None:
    home = tmp_path / "home"
    project = tmp_path / "project"
    home.mkdir()
    project.mkdir()
    monkeypatch.setattr(Path, "home", lambda: home)
    manager = MemoryManager(str(project))

    manager.remember("- User prefers concise answers.", scope="user")
    manager.remember("- Project uses pytest.", scope="project")

    loaded = manager.load()
    assert "concise" in loaded
    assert "pytest" in loaded
    assert "[user]" in manager.get_display_text()
    assert "[project]" in manager.get_display_text()

    manager.clear()
    assert manager.load() == ""


def test_generate_session_summary_uses_first_user_message() -> None:
    conv = ConversationManager()
    conv.add_user_message("Explain the Mini Code session system in detail")

    summary = asyncio.run(generate_session_summary(None, conv))

    assert summary.startswith("Explain the Mini Code")

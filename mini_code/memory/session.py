from __future__ import annotations

import json
import random
import string
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from enum import Enum
from pathlib import Path
from typing import IO, Any

from mini_code.conversation import (
    ConversationManager,
    Message,
    ToolResultBlock,
    ToolUseBlock,
)

SESSIONS_DIR = ".mini_code/sessions"
DEFAULT_MAX_AGE_DAYS = 30
TITLE_MAX_LENGTH = 50


class RecordType(str, Enum):
    SYSTEM_PROMPT = "system_prompt"
    USER = "user"
    ASSISTANT = "assistant"
    TOOL_RESULT = "tool_result"
    COMPRESSION = "compression"


@dataclass
class SessionRecord:
    type: RecordType
    content: Any
    timestamp: datetime
    tool_use_id: str | None = None
    is_error: bool = False

    def to_jsonl(self) -> str:
        data: dict[str, Any] = {
            "type": self.type.value,
            "content": self.content,
            "timestamp": self.timestamp.isoformat(),
        }
        if self.tool_use_id is not None:
            data["tool_use_id"] = self.tool_use_id
        if self.type == RecordType.TOOL_RESULT:
            data["is_error"] = self.is_error
        return json.dumps(data, ensure_ascii=False)

    @classmethod
    def from_jsonl(cls, line: str) -> "SessionRecord | None":
        try:
            data = json.loads(line)
            return cls(
                type=RecordType(data["type"]),
                content=data["content"],
                timestamp=datetime.fromisoformat(data["timestamp"]),
                tool_use_id=data.get("tool_use_id"),
                is_error=data.get("is_error", False),
            )
        except (json.JSONDecodeError, KeyError, ValueError):
            return None

    @classmethod
    def from_message(cls, message: Message) -> list["SessionRecord"]:
        now = datetime.now(timezone.utc)
        records: list[SessionRecord] = []

        if message.tool_results:
            for result in message.tool_results:
                records.append(
                    cls(
                        type=RecordType.TOOL_RESULT,
                        content=result.content,
                        timestamp=now,
                        tool_use_id=result.tool_use_id,
                        is_error=result.is_error,
                    )
                )
        elif message.role == "assistant":
            if message.tool_uses:
                blocks: list[dict[str, Any]] = []
                if message.content:
                    blocks.append({"type": "text", "text": message.content})
                for tool_use in message.tool_uses:
                    blocks.append(
                        {
                            "type": "tool_use",
                            "id": tool_use.tool_use_id,
                            "name": tool_use.tool_name,
                            "input": tool_use.arguments,
                        }
                    )
                records.append(cls(RecordType.ASSISTANT, blocks, now))
            else:
                records.append(cls(RecordType.ASSISTANT, message.content, now))
        else:
            records.append(cls(RecordType.USER, message.content, now))

        return records


def records_to_messages(records: list[SessionRecord]) -> list[Message]:
    messages: list[Message] = []
    pending_results: list[ToolResultBlock] = []

    for record in records:
        if record.type == RecordType.TOOL_RESULT:
            pending_results.append(
                ToolResultBlock(
                    tool_use_id=record.tool_use_id or "",
                    content=record.content if isinstance(record.content, str) else json.dumps(record.content),
                    is_error=record.is_error,
                )
            )
            continue

        if pending_results:
            messages.append(Message(role="user", content="", tool_results=pending_results))
            pending_results = []

        if record.type == RecordType.SYSTEM_PROMPT:
            continue
        if record.type == RecordType.COMPRESSION:
            messages.append(
                Message(
                    role="user",
                    content=(
                        "This session continues from earlier conversation that was "
                        f"compressed:\n\n{record.content or ''}"
                    ),
                )
            )
        elif record.type == RecordType.USER:
            messages.append(Message(role="user", content=record.content or ""))
        elif record.type == RecordType.ASSISTANT:
            if isinstance(record.content, list):
                text = ""
                tool_uses: list[ToolUseBlock] = []
                for block in record.content:
                    if not isinstance(block, dict):
                        continue
                    if block.get("type") == "text":
                        text += block.get("text", "")
                    elif block.get("type") == "tool_use":
                        tool_uses.append(
                            ToolUseBlock(
                                tool_use_id=block.get("id", ""),
                                tool_name=block.get("name", ""),
                                arguments=block.get("input", {}),
                            )
                        )
                messages.append(Message(role="assistant", content=text, tool_uses=tool_uses))
            else:
                messages.append(Message(role="assistant", content=record.content or ""))

    if pending_results:
        messages.append(Message(role="user", content="", tool_results=pending_results))

    return messages


def validate_message_chain(records: list[SessionRecord]) -> int:
    last_valid = 0
    pending_tool_uses: set[str] = set()

    for index, record in enumerate(records):
        if record.type == RecordType.ASSISTANT and isinstance(record.content, list):
            for block in record.content:
                if isinstance(block, dict) and block.get("type") == "tool_use":
                    tool_id = block.get("id", "")
                    if tool_id:
                        pending_tool_uses.add(tool_id)
        if record.type == RecordType.TOOL_RESULT and record.tool_use_id:
            pending_tool_uses.discard(record.tool_use_id)
        if not pending_tool_uses:
            last_valid = index + 1
    return last_valid


@dataclass
class SessionMeta:
    id: str
    title: str = ""
    summary: str = ""
    message_count: int = 0
    total_tokens: int = 0
    created_at: datetime = field(default_factory=lambda: datetime.now(timezone.utc))
    last_active: datetime = field(default_factory=lambda: datetime.now(timezone.utc))

    def save(self, path: Path) -> None:
        path.write_text(
            json.dumps(
                {
                    "id": self.id,
                    "title": self.title,
                    "summary": self.summary,
                    "message_count": self.message_count,
                    "total_tokens": self.total_tokens,
                    "created_at": self.created_at.isoformat(),
                    "last_active": self.last_active.isoformat(),
                },
                ensure_ascii=False,
                indent=2,
            ),
            encoding="utf-8",
        )

    @classmethod
    def load(cls, path: Path) -> "SessionMeta | None":
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
            return cls(
                id=data["id"],
                title=data.get("title", ""),
                summary=data.get("summary", ""),
                message_count=data.get("message_count", 0),
                total_tokens=data.get("total_tokens", 0),
                created_at=datetime.fromisoformat(data["created_at"]),
                last_active=datetime.fromisoformat(data["last_active"]),
            )
        except (OSError, json.JSONDecodeError, KeyError, ValueError):
            return None


class Session:
    def __init__(self, session_id: str, file: IO[str], meta: SessionMeta, sessions_dir: Path) -> None:
        self.session_id = session_id
        self._file = file
        self.meta = meta
        self._sessions_dir = sessions_dir

    def append(self, message: Message) -> None:
        for record in SessionRecord.from_message(message):
            self._file.write(record.to_jsonl() + "\n")
            self.meta.message_count += 1
        if not self.meta.title and message.role == "user" and message.content:
            title = message.content.strip().replace("\n", " ")
            self.meta.title = title[:TITLE_MAX_LENGTH]
        self.meta.last_active = datetime.now(timezone.utc)
        self._file.flush()
        self.meta.save(self._sessions_dir / f"{self.session_id}.meta")

    def close(self) -> None:
        self._file.close()


@dataclass
class ResumeResult:
    session: Session
    conversation: ConversationManager
    records: list[SessionRecord]


def _generate_session_id() -> str:
    now = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S")
    suffix = "".join(random.choice(string.ascii_lowercase + string.digits) for _ in range(6))
    return f"session_{now}_{suffix}"


class SessionManager:
    def __init__(self, project_root: str) -> None:
        self._sessions_dir = Path(project_root) / SESSIONS_DIR
        self._sessions_dir.mkdir(parents=True, exist_ok=True)

    def create(self) -> Session:
        session_id = _generate_session_id()
        meta = SessionMeta(id=session_id)
        meta.save(self._sessions_dir / f"{session_id}.meta")
        file = (self._sessions_dir / f"{session_id}.jsonl").open("a", encoding="utf-8")
        return Session(session_id, file, meta, self._sessions_dir)

    def list(self) -> list[SessionMeta]:
        metas: list[SessionMeta] = []
        for path in self._sessions_dir.glob("*.meta"):
            meta = SessionMeta.load(path)
            if meta:
                metas.append(meta)
        metas.sort(key=lambda item: item.last_active, reverse=True)
        return metas

    def resume(self, session_id: str) -> ResumeResult | None:
        meta = SessionMeta.load(self._sessions_dir / f"{session_id}.meta")
        jsonl_path = self._sessions_dir / f"{session_id}.jsonl"
        if meta is None or not jsonl_path.exists():
            return None

        records: list[SessionRecord] = []
        for line in jsonl_path.read_text(encoding="utf-8").splitlines():
            record = SessionRecord.from_jsonl(line)
            if record:
                records.append(record)

        valid_count = validate_message_chain(records)
        records = records[:valid_count]
        conversation = ConversationManager(records_to_messages(records))
        file = jsonl_path.open("a", encoding="utf-8")
        return ResumeResult(Session(session_id, file, meta, self._sessions_dir), conversation, records)

    def delete(self, session_id: str) -> bool:
        removed = False
        for suffix in ("jsonl", "meta"):
            path = self._sessions_dir / f"{session_id}.{suffix}"
            if path.exists():
                path.unlink()
                removed = True
        return removed

    def cleanup(self, max_age_days: int = DEFAULT_MAX_AGE_DAYS) -> int:
        cutoff = datetime.now(timezone.utc) - timedelta(days=max_age_days)
        removed = 0
        for meta in self.list():
            if meta.last_active < cutoff and self.delete(meta.id):
                removed += 1
        return removed


async def generate_session_summary(client: Any, conversation: ConversationManager, protocol: str = "anthropic") -> str:
    messages = conversation.get_messages()
    first_user = next((message.content for message in messages if message.role == "user" and message.content), "")
    if not first_user:
        return "Empty session"
    return first_user.strip().replace("\n", " ")[:TITLE_MAX_LENGTH]

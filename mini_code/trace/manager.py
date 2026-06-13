from __future__ import annotations

import json
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


@dataclass
class TraceEvent:
    kind: str
    message: str
    task_id: str = ""
    agent_name: str = ""
    timestamp: str = field(
        default_factory=lambda: datetime.now(timezone.utc).isoformat()
    )
    data: dict[str, Any] = field(default_factory=dict)


class TraceManager:
    def __init__(self, work_dir: str, trace_file: Path | None = None) -> None:
        self.work_dir = Path(work_dir)
        self.trace_file = trace_file or self.work_dir / ".mini_code" / "trace.jsonl"

    def record(
        self,
        kind: str,
        message: str,
        task_id: str = "",
        agent_name: str = "",
        data: dict[str, Any] | None = None,
    ) -> TraceEvent:
        event = TraceEvent(
            kind=kind,
            message=message,
            task_id=task_id,
            agent_name=agent_name,
            data=data or {},
        )
        self.trace_file.parent.mkdir(parents=True, exist_ok=True)
        with self.trace_file.open("a", encoding="utf-8") as fh:
            fh.write(json.dumps(asdict(event), ensure_ascii=False) + "\n")
        return event

    def read_recent(self, limit: int = 20) -> list[TraceEvent]:
        if not self.trace_file.exists():
            return []
        lines = self.trace_file.read_text(encoding="utf-8").splitlines()
        events: list[TraceEvent] = []
        for line in lines[-limit:]:
            if not line.strip():
                continue
            try:
                data = json.loads(line)
            except json.JSONDecodeError:
                continue
            events.append(TraceEvent(**data))
        return events

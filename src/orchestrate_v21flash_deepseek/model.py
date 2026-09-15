from __future__ import annotations

import hashlib
from dataclasses import asdict, dataclass, field, fields
from datetime import datetime, timezone
from typing import Any


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def sha256_text(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8", errors="replace")).hexdigest()


def sha256_file(path: Any) -> str:
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


@dataclass
class AgentRun:
    agent: str
    task_id: str
    exit_code: int = -1
    stdout: str = ""
    stderr: str = ""
    output: str = ""
    command: list[str] = field(default_factory=list)
    duration_ms: int = 0
    started_at: str = ""
    finished_at: str = ""
    mock: bool = False
    error: str = ""
    prompt_path: str = ""
    permission_mode: str = ""
    stdout_path: str = ""
    stderr_path: str = ""
    result_path: str = ""
    stdout_hash: str = ""
    stderr_hash: str = ""
    output_hash: str = ""
    result_hash: str = ""

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict[str, Any] | None) -> "AgentRun | None":
        if not data:
            return None
        allowed = {item.name for item in fields(cls)}
        return cls(**{key: value for key, value in data.items() if key in allowed})


@dataclass
class TaskState:
    id: str
    title: str
    owner: str
    task_type: str
    prompt: str
    dependencies: list[str] = field(default_factory=list)
    max_attempts: int = 1
    artifacts: list[str] = field(default_factory=list)
    acceptance_criteria: list[str] = field(default_factory=list)
    output_contains: list[str] = field(default_factory=list)
    status: str = "pending"
    attempts: int = 0
    blocked_reason: str = ""
    prompt_path: str = ""
    result_path: str = ""
    evidence_path: str = ""
    run: AgentRun | None = None
    created_at: str = field(default_factory=now_iso)
    updated_at: str = field(default_factory=now_iso)

    def to_dict(self) -> dict[str, Any]:
        data = asdict(self)
        data["run"] = self.run.to_dict() if self.run else None
        return data

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "TaskState":
        run = AgentRun.from_dict(data.get("run"))
        allowed = {item.name for item in fields(cls) if item.name != "run"}
        state = cls(**{key: value for key, value in data.items() if key in allowed})
        state.run = run
        return state


def is_terminal(status: str) -> bool:
    return status in {"succeeded", "failed", "blocked"}

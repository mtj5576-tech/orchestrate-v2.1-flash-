from __future__ import annotations

import json
import os
import tempfile
import time
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Iterator

from .model import TaskState


INVALID_ID_CHARS = set('<>:"/\\|?*')


def safe_name(value: str) -> str:
    if not value or any(char in INVALID_ID_CHARS for char in value):
        raise ValueError(f"Invalid task id: {value!r}")
    return value


def atomic_write_text(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, temp_path = tempfile.mkstemp(prefix=path.name + ".", suffix=".tmp", dir=str(path.parent))
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as handle:
            handle.write(text)
        os.replace(temp_path, path)
    except BaseException:
        try:
            os.unlink(temp_path)
        except OSError:
            pass
        raise


def read_json(path: Path, default: Any = None) -> Any:
    if not path.exists():
        return default
    with path.open("r", encoding="utf-8") as handle:
        return json.load(handle)


def write_json(path: Path, data: Any) -> None:
    atomic_write_text(path, json.dumps(data, ensure_ascii=False, indent=2) + "\n")


class Workspace:
    def __init__(self, root: Path, config_path: Path | None = None) -> None:
        self.root = root.resolve()
        self.config_path = config_path or (self.root / "config" / "agents.json")
        config = read_json(self.config_path, default={})
        self.agents = config.get("agents", {})
        self.bus = self.root / "bus"
        self.dirs = {
            "tasks": self.bus / "tasks",
            "artifacts": self.bus / "artifacts",
            "discussions": self.bus / "discussions",
            "evidence": self.bus / "evidence",
            "logs": self.bus / "logs",
            "plans": self.bus / "plans",
            "prompts": self.bus / "prompts",
            "locks": self.bus / "locks",
        }
        for path in self.dirs.values():
            path.mkdir(parents=True, exist_ok=True)

    def task_path(self, task_id: str) -> Path:
        return self.dirs["tasks"] / f"{safe_name(task_id)}.json"

    def artifact_path(self, task_id: str) -> Path:
        return self.dirs["artifacts"] / f"{safe_name(task_id)}.md"

    def evidence_path(self, task_id: str) -> Path:
        return self.dirs["evidence"] / f"{safe_name(task_id)}.json"

    def discussion_dir(self, discussion_id: str) -> Path:
        return self.dirs["discussions"] / safe_name(discussion_id)

    def log_path(self, task_id: str) -> Path:
        return self.dirs["logs"] / f"{safe_name(task_id)}.log"

    def prompt_path(self, task_id: str) -> Path:
        return self.dirs["prompts"] / f"{safe_name(task_id)}.md"

    def plan_path(self, plan_id: str) -> Path:
        return self.dirs["plans"] / f"{safe_name(plan_id)}.json"

    def save_task(self, task: TaskState) -> None:
        from .model import now_iso

        task.updated_at = now_iso()
        write_json(self.task_path(task.id), task.to_dict())

    def load_task(self, task_id: str) -> TaskState | None:
        data = read_json(self.task_path(task_id))
        return TaskState.from_dict(data) if isinstance(data, dict) else None

    def list_tasks(self) -> list[TaskState]:
        tasks: list[TaskState] = []
        for path in sorted(self.dirs["tasks"].glob("*.json")):
            data = read_json(path)
            if isinstance(data, dict):
                try:
                    tasks.append(TaskState.from_dict(data))
                except (TypeError, ValueError):
                    continue
        return sorted(tasks, key=lambda item: item.updated_at, reverse=True)

    def resolve_artifact(self, value: str) -> Path:
        candidate = Path(value)
        if not candidate.is_absolute():
            candidate = self.root / candidate
        resolved = candidate.resolve()
        try:
            resolved.relative_to(self.root)
        except ValueError as exc:
            raise ValueError(f"Artifact escapes workspace: {value}") from exc
        return resolved

    @contextmanager
    def lock(self, name: str, timeout: float = 60.0, stale_after: float = 1800.0) -> Iterator[None]:
        lock_path = self.dirs["locks"] / f"{safe_name(name)}.lock"
        deadline = time.monotonic() + timeout
        while True:
            try:
                fd = os.open(lock_path, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
                with os.fdopen(fd, "w", encoding="utf-8") as handle:
                    handle.write(f"pid={os.getpid()} acquired_at={time.time()}\n")
                break
            except FileExistsError:
                try:
                    stale = time.time() - lock_path.stat().st_mtime > stale_after
                    if stale:
                        lock_path.unlink(missing_ok=True)
                        continue
                except OSError:
                    pass
                if time.monotonic() >= deadline:
                    raise TimeoutError(f"Timed out waiting for lock: {lock_path}")
                time.sleep(0.05)
        try:
            yield
        finally:
            lock_path.unlink(missing_ok=True)

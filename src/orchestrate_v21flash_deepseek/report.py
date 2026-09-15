from __future__ import annotations

from pathlib import Path
from typing import Any

from .model import TaskState
from .workspace import atomic_write_text


def render_report(goal: str, states: list[TaskState]) -> str:
    counts: dict[str, int] = {}
    for state in states:
        counts[state.status] = counts.get(state.status, 0) + 1
    lines = [
        "# Orchestrate V2.1FlashDeepSeek Report",
        "",
        f"- Goal: {goal}",
        f"- Tasks: {len(states)}",
        f"- Status summary: {counts}",
        "- Scope: light execution; this report is not a release approval.",
        "",
        "## Tasks",
        "",
        "| Task | Owner | Status | Gate | Mock | Evidence |",
        "|---|---|---|---|---|---|",
    ]
    for state in states:
        evidence = _read_evidence(state.evidence_path)
        gate = (evidence.get("machine_gate") or {}).get("status", "-")
        mock = evidence.get("mock", "-")
        lines.append(
            f"| {state.id} | {state.owner} | {state.status} | {gate} | {mock} | {state.evidence_path} |"
        )

    lines.extend(["", "## Details", ""])
    for state in states:
        evidence = _read_evidence(state.evidence_path)
        gate = evidence.get("machine_gate") or {}
        lines.extend(
            [
                f"### {state.id}",
                "",
                f"- Title: {state.title}",
                f"- Status: {state.status}",
                f"- Blocked reason: {state.blocked_reason or '-'}",
                f"- Gate: {gate.get('status', '-')}",
                f"- Artifact: {state.result_path}",
                "",
            ]
        )
        failed_checks = [item for item in gate.get("checks", []) if not item.get("passed")]
        if failed_checks:
            lines.append("Failed checks:")
            for item in failed_checks:
                lines.append(f"- {item.get('name')}: {item.get('detail')}")
            lines.append("")
    return "\n".join(lines).rstrip() + "\n"


def _read_evidence(path: str) -> dict[str, Any]:
    from .workspace import read_json

    if not path:
        return {}
    data = read_json(Path(path), default={})
    return data if isinstance(data, dict) else {}


def write_report(path: Path, goal: str, states: list[TaskState]) -> Path:
    atomic_write_text(path, render_report(goal, states))
    return path

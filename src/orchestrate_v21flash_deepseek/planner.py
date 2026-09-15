from __future__ import annotations

import copy
import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from .runtime import run_agent
from .workspace import Workspace, read_json, safe_name, write_json


TASK_TYPES = {"plan", "environment", "code", "integration", "review"}
ALLOWED_TASK_FIELDS = {
    "id",
    "title",
    "owner",
    "task_type",
    "prompt",
    "dependencies",
    "max_attempts",
    "artifacts",
    "acceptance_criteria",
    "output_contains",
}


def _string_list(value: Any, field_name: str) -> list[str]:
    if value is None:
        return []
    if not isinstance(value, list) or any(not isinstance(item, str) or not item.strip() for item in value):
        raise ValueError(f"{field_name} must be a list of non-empty strings")
    return list(value)


def normalize_task(raw: dict[str, Any], agent_ids: set[str]) -> dict[str, Any]:
    if not isinstance(raw, dict):
        raise ValueError("Task must be a JSON object")
    unknown = sorted(set(raw) - ALLOWED_TASK_FIELDS)
    if unknown:
        raise ValueError(f"Unknown task fields: {', '.join(unknown)}")

    task = copy.deepcopy(raw)
    task_id = safe_name(str(task.get("id") or "").strip())
    owner = str(task.get("owner") or "").strip()
    if owner not in agent_ids:
        raise ValueError(f"Unknown task owner: {owner!r}")
    task_type = str(task.get("task_type") or "code").strip()
    if task_type not in TASK_TYPES:
        raise ValueError(f"Unknown task type: {task_type!r}")
    prompt = str(task.get("prompt") or "")
    if not prompt.strip():
        raise ValueError(f"Task {task_id} requires a non-empty prompt")

    dependencies = _string_list(task.get("dependencies"), "dependencies")
    artifacts = _string_list(task.get("artifacts"), "artifacts")
    acceptance_criteria = _string_list(task.get("acceptance_criteria"), "acceptance_criteria")
    output_contains = _string_list(task.get("output_contains"), "output_contains")
    max_attempts = int(task.get("max_attempts", 1))
    if not 1 <= max_attempts <= 3:
        raise ValueError(f"Task {task_id} max_attempts must be between 1 and 3")

    return {
        "id": task_id,
        "title": str(task.get("title") or task_id),
        "owner": owner,
        "task_type": task_type,
        "prompt": prompt,
        "dependencies": dependencies,
        "max_attempts": max_attempts,
        "artifacts": artifacts,
        "acceptance_criteria": acceptance_criteria,
        "output_contains": output_contains,
    }


def validate_plan(plan: dict[str, Any], agent_ids: set[str]) -> list[dict[str, Any]]:
    if not isinstance(plan, dict):
        raise ValueError("Plan must be a JSON object")
    unknown = sorted(set(plan) - {"goal", "tasks"})
    if unknown:
        raise ValueError(f"Unknown plan fields: {', '.join(unknown)}")
    if not isinstance(plan.get("goal"), str) or not plan["goal"].strip():
        raise ValueError("Plan requires a non-empty goal")
    if not isinstance(plan.get("tasks"), list) or not plan["tasks"]:
        raise ValueError("Plan requires at least one task")

    specs = [normalize_task(item, agent_ids) for item in plan["tasks"]]
    by_id: dict[str, dict[str, Any]] = {}
    for spec in specs:
        if spec["id"] in by_id:
            raise ValueError(f"Duplicate task id: {spec['id']}")
        by_id[spec["id"]] = spec

    for spec in specs:
        seen_dependencies: set[str] = set()
        for dependency in spec["dependencies"]:
            if dependency in seen_dependencies:
                raise ValueError(f"Task {spec['id']} repeats dependency {dependency}")
            seen_dependencies.add(dependency)
            if dependency not in by_id:
                raise ValueError(f"Task {spec['id']} depends on missing task {dependency}")
            if dependency == spec["id"]:
                raise ValueError(f"Task {spec['id']} cannot depend on itself")
    return specs


def topological_order(specs: list[dict[str, Any]]) -> list[dict[str, Any]]:
    by_id = {spec["id"]: spec for spec in specs}
    visited: set[str] = set()
    visiting: set[str] = set()
    ordered: list[dict[str, Any]] = []

    def visit(task_id: str) -> None:
        if task_id in visited:
            return
        if task_id in visiting:
            raise ValueError(f"Cyclic dependency detected at task {task_id}")
        visiting.add(task_id)
        for dependency in by_id[task_id]["dependencies"]:
            visit(dependency)
        visiting.remove(task_id)
        visited.add(task_id)
        ordered.append(by_id[task_id])

    for spec in specs:
        visit(spec["id"])
    return ordered


def load_plan(path: Path, agent_ids: set[str]) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    plan = read_json(path)
    if not isinstance(plan, dict):
        raise ValueError(f"Invalid plan file: {path}")
    specs = validate_plan(plan, agent_ids)
    return plan, topological_order(specs)


def mock_plan(goal: str) -> dict[str, Any]:
    return {
        "goal": goal,
        "tasks": [
            {
                "id": "mock-execute",
                "title": "Mock execution",
                "owner": "deepseek",
                "task_type": "code",
                "prompt": goal,
                "dependencies": [],
                "max_attempts": 1,
                "artifacts": [],
                "acceptance_criteria": ["Return a non-empty result."],
                "output_contains": [],
            }
        ],
    }


def _parse_json_object(text: str) -> dict[str, Any] | None:
    value = (text or "").strip()
    if value.startswith("```"):
        value = value.strip("`").strip()
        if value.startswith("json"):
            value = value[4:].strip()
    start = value.find("{")
    end = value.rfind("}")
    if start < 0 or end <= start:
        return None
    try:
        parsed = json.loads(value[start : end + 1])
    except json.JSONDecodeError:
        return None
    return parsed if isinstance(parsed, dict) else None


def generate_plan(workspace: Workspace, goal: str) -> Path:
    if "codex" not in workspace.agents:
        raise ValueError("Codex agent is not configured")
    stamp = datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S")
    plan_id = f"plan-{stamp}"
    result_path = workspace.dirs["plans"] / f"{plan_id}.agent-output.md"
    prompt_path = workspace.prompt_path(plan_id)
    log_path = workspace.log_path(plan_id)
    schema_path = workspace.root / "config" / "plan.schema.json"
    schema = schema_path.read_text(encoding="utf-8")
    prompt = (
        "You are the V2.1FlashDeepSeek planner. Return only one valid JSON object and no markdown fences. "
        "The object must match this JSON schema exactly:\n\n"
        f"{schema}\n\n"
        "Create a small serial DAG. Prefer 1 to 5 tasks. Assign implementation to deepseek and "
        "planning/review/integration to codex when appropriate. Every task prompt must be self-contained. "
        "Do not add fields outside the schema.\n\n"
        f"Goal:\n{goal}"
    )
    run = run_agent(
        workspace=workspace.root,
        agent_id="codex",
        agent_config=workspace.agents["codex"],
        prompt=prompt,
        task_id=plan_id,
        result_path=result_path,
        log_path=log_path,
        prompt_path=prompt_path,
    )
    if run.error or run.exit_code != 0:
        raise RuntimeError(f"Codex planning failed: {run.error or run.stderr or run.exit_code}")
    plan = _parse_json_object(run.output)
    if plan is None:
        raise RuntimeError("Codex planning output was not valid JSON")
    validate_plan(plan, set(workspace.agents))
    path = workspace.plan_path(plan_id)
    write_json(path, plan)
    return path

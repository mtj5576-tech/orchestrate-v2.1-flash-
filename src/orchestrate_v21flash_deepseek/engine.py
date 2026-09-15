from __future__ import annotations

from pathlib import Path
from typing import Any

from .gates import evaluate_gate
from .model import AgentRun, TaskState, is_terminal, now_iso
from .planner import generate_plan, load_plan, mock_plan, normalize_task
from .runtime import run_agent
from .workspace import Workspace, write_json


class Engine:
    def __init__(self, workspace: Workspace) -> None:
        self.workspace = workspace

    def _write_blocked_dependency(self, spec: dict[str, Any], reason: str) -> TaskState:
        task = TaskState.from_dict(spec)
        task.status = "blocked"
        task.blocked_reason = reason
        task.prompt_path = str(self.workspace.prompt_path(task.id))
        task.result_path = str(self.workspace.artifact_path(task.id))
        task.evidence_path = str(self.workspace.evidence_path(task.id))
        gate = {
            "status": "FAIL",
            "checked_at": now_iso(),
            "checks": [
                {
                    "name": "dependency_succeeded",
                    "passed": False,
                    "detail": reason,
                }
            ],
        }
        evidence = {
            "schema_version": 1,
            "scope": "light",
            "task_id": task.id,
            "title": task.title,
            "owner": task.owner,
            "task_type": task.task_type,
            "status": task.status,
            "blocked_reason": reason,
            "dependencies": task.dependencies,
            "acceptance_criteria": task.acceptance_criteria,
            "declared_artifacts": [],
            "run": None,
            "machine_gate": gate,
            "mock": False,
            "updated_at": now_iso(),
        }
        write_json(self.workspace.evidence_path(task.id), evidence)
        self.workspace.save_task(task)
        return task

    def run_task(self, spec: dict[str, Any], mock: bool = False, force: bool = False) -> TaskState:
        normalized = normalize_task(spec, set(self.workspace.agents))
        task_id = normalized["id"]
        with self.workspace.lock(f"task-{task_id}"):
            existing = self.workspace.load_task(task_id)
            if existing and is_terminal(existing.status) and not force:
                return existing

            task = TaskState.from_dict(normalized)
            if existing:
                task.attempts = existing.attempts
                task.created_at = existing.created_at
            task.status = "running"
            task.attempts += 1
            task.prompt_path = str(self.workspace.prompt_path(task.id))
            task.result_path = str(self.workspace.artifact_path(task.id))
            task.evidence_path = str(self.workspace.evidence_path(task.id))
            self.workspace.save_task(task)

            run = run_agent(
                workspace=self.workspace.root,
                agent_id=task.owner,
                agent_config=self.workspace.agents[task.owner],
                prompt=task.prompt,
                task_id=task.id,
                result_path=self.workspace.artifact_path(task.id),
                log_path=self.workspace.log_path(task.id),
                prompt_path=self.workspace.prompt_path(task.id),
                mock=mock,
            )
            task.run = run
            gate, declared_artifacts = evaluate_gate(
                self.workspace,
                task,
                run,
                self.workspace.artifact_path(task.id),
            )
            if run.exit_code != 0 or run.error:
                task.status = "failed"
                task.blocked_reason = ""
            elif gate["status"] == "PASS":
                task.status = "succeeded"
                task.blocked_reason = ""
            else:
                task.status = "blocked"
                task.blocked_reason = "machine_gate_failed"

            evidence = {
                "schema_version": 1,
                "scope": "light",
                "task_id": task.id,
                "title": task.title,
                "owner": task.owner,
                "task_type": task.task_type,
                "status": task.status,
                "blocked_reason": task.blocked_reason,
                "dependencies": task.dependencies,
                "acceptance_criteria": task.acceptance_criteria,
                "output_contains": task.output_contains,
                "declared_artifacts": declared_artifacts,
                "run": run.to_dict(),
                "machine_gate": gate,
                "mock": run.mock,
                "delivery_eligible": False,
                "updated_at": now_iso(),
            }
            write_json(self.workspace.evidence_path(task.id), evidence)
            self.workspace.save_task(task)
            return task

    def run_plan(self, plan_path: Path, mock: bool = False, force: bool = False) -> tuple[dict[str, Any], list[TaskState]]:
        plan, specs = load_plan(plan_path.resolve(), set(self.workspace.agents))
        results: list[TaskState] = []
        states: dict[str, TaskState] = {}
        with self.workspace.lock(f"plan-{plan_path.stem}"):
            for spec in specs:
                failed_dependency = ""
                for dependency in spec["dependencies"]:
                    dependency_state = states.get(dependency) or self.workspace.load_task(dependency)
                    if dependency_state is None or dependency_state.status != "succeeded":
                        failed_dependency = dependency
                        break
                if failed_dependency:
                    dependency_state = self._write_blocked_dependency(
                        spec,
                        f"dependency_not_succeeded:{failed_dependency}",
                    )
                    results.append(dependency_state)
                    states[dependency_state.id] = dependency_state
                    continue

                state: TaskState | None = None
                for _ in range(spec["max_attempts"]):
                    state = self.run_task(spec, mock=mock, force=force)
                    if state.status != "failed":
                        break
                if state is not None:
                    results.append(state)
                    states[state.id] = state
        return plan, results

    def create_plan(self, goal: str, mock: bool = False) -> Path:
        if mock:
            plan = mock_plan(goal)
            stamp = now_iso().replace(":", "").replace("+00:00", "Z")
            path = self.workspace.plan_path(f"mock-plan-{stamp}")
            write_json(path, plan)
            return path
        return generate_plan(self.workspace, goal)

    def orchestrate(
        self,
        goal: str | None,
        plan_path: Path | None = None,
        mock: bool = False,
        force: bool = False,
    ) -> tuple[Path, dict[str, Any], list[TaskState]]:
        selected_plan = plan_path
        if selected_plan is None:
            if not goal:
                raise ValueError("A goal or plan path is required")
            selected_plan = self.create_plan(goal, mock=mock)
        plan, states = self.run_plan(selected_plan, mock=mock, force=force)
        return selected_plan, plan, states

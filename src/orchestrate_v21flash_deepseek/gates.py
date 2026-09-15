from __future__ import annotations

from pathlib import Path
from typing import Any

from .model import AgentRun, TaskState, now_iso, sha256_file, sha256_text
from .workspace import Workspace


def _check(name: str, passed: bool, detail: str = "") -> dict[str, Any]:
    return {"name": name, "passed": bool(passed), "detail": detail}


def evaluate_gate(
    workspace: Workspace,
    task: TaskState,
    run: AgentRun | None,
    result_path: Path,
) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    checks: list[dict[str, Any]] = []
    recorded_artifacts: list[dict[str, Any]] = []
    checks.append(_check("run_present", run is not None, "AgentRun"))
    if run is None:
        return {"status": "FAIL", "checked_at": now_iso(), "checks": checks}, recorded_artifacts

    checks.append(_check("exit_code_zero", run.exit_code == 0, str(run.exit_code)))
    checks.append(_check("no_execution_error", not bool(run.error), run.error))
    checks.append(_check("prompt_file_exists", bool(run.prompt_path) and Path(run.prompt_path).is_file(), run.prompt_path))
    checks.append(_check("output_present", bool(run.output.strip()), "empty output"))
    checks.append(
        _check(
            "output_hash_matches",
            bool(run.output_hash) and run.output_hash == sha256_text(run.output),
            run.output_hash,
        )
    )
    checks.append(
        _check(
            "stdout_hash_matches",
            bool(run.stdout_hash) and run.stdout_hash == sha256_text(run.stdout),
            run.stdout_hash,
        )
    )
    checks.append(
        _check(
            "stderr_hash_matches",
            bool(run.stderr_hash) and run.stderr_hash == sha256_text(run.stderr),
            run.stderr_hash,
        )
    )
    result_exists = result_path.is_file()
    checks.append(_check("result_file_exists", result_exists, str(result_path)))
    if result_exists:
        checks.append(
            _check(
                "result_hash_matches",
                bool(run.result_hash) and run.result_hash == sha256_file(result_path),
                run.result_hash,
            )
        )
        checks.append(
            _check(
                "result_matches_output",
                result_path.read_text(encoding="utf-8", errors="replace") == run.output,
                str(result_path),
            )
        )

    for expected in task.output_contains:
        checks.append(
            _check(
                f"output_contains:{expected}",
                expected in run.output,
                expected,
            )
        )

    for artifact in task.artifacts:
        try:
            path = workspace.resolve_artifact(artifact)
        except ValueError as exc:
            checks.append(_check(f"artifact_path:{artifact}", False, str(exc)))
            continue
        exists = path.is_file()
        checks.append(_check(f"artifact_exists:{artifact}", exists, str(path)))
        if exists:
            recorded_artifacts.append(
                {
                    "declared": artifact,
                    "path": str(path),
                    "sha256": sha256_file(path),
                    "size": path.stat().st_size,
                }
            )

    status = "PASS" if all(item["passed"] for item in checks) else "FAIL"
    return {"status": status, "checked_at": now_iso(), "checks": checks}, recorded_artifacts

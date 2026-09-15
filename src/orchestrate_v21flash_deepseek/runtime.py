from __future__ import annotations

import os
import shutil
import subprocess
import time
from pathlib import Path
from typing import Any

from .model import AgentRun, now_iso, sha256_file, sha256_text
from .workspace import atomic_write_text


def expand_env(value: str) -> str:
    output = value
    for key, replacement in os.environ.items():
        output = output.replace(f"%{key}%", replacement)
    return output


def resolve_command(command: str) -> str:
    expanded = expand_env(command)
    if os.path.isabs(expanded) or Path(expanded).exists():
        return expanded
    return shutil.which(expanded) or expanded


def build_command(
    agent_config: dict[str, Any],
    prompt: str,
    workspace: Path,
    result_path: Path,
) -> list[str]:
    replacements = {
        "{workspace}": str(workspace),
        "{result_path}": str(result_path),
        "{prompt}": prompt,
    }
    args: list[str] = []
    for raw in agent_config.get("args", []):
        value = str(raw)
        for marker, replacement in replacements.items():
            value = value.replace(marker, replacement)
        args.append(expand_env(value))

    command = resolve_command(str(agent_config.get("command", "")))
    if command.lower().endswith((".cmd", ".bat")):
        return [
            os.environ.get("COMSPEC", "cmd.exe"),
            "/d",
            "/s",
            "/c",
            "call",
            command,
            *args,
        ]
    return [command, *args]


def transport_prompt(prompt_path: Path) -> str:
    return (
        f"The complete task prompt is stored in {prompt_path}. "
        "Read that file completely before acting, execute only that task, "
        "do not modify the prompt file, and return the requested result."
    )


def write_log(log_path: Path, run: AgentRun) -> None:
    lines = [
        f"agent: {run.agent}",
        f"task: {run.task_id}",
        f"started_at: {run.started_at}",
        f"finished_at: {run.finished_at}",
        f"duration_ms: {run.duration_ms}",
        f"exit_code: {run.exit_code}",
        f"mock: {run.mock}",
        f"prompt_path: {run.prompt_path}",
        f"permission_mode: {run.permission_mode}",
        f"command: {run.command}",
        f"stdout_hash: {run.stdout_hash}",
        f"stderr_hash: {run.stderr_hash}",
        f"output_hash: {run.output_hash}",
        f"result_hash: {run.result_hash}",
        "",
        "--- stdout ---",
        run.stdout,
        "",
        "--- stderr ---",
        run.stderr,
        "",
        "--- extracted output ---",
        run.output,
        "",
    ]
    if run.error:
        lines.extend(["--- error ---", run.error, ""])
    atomic_write_text(log_path, "\n".join(lines))


def run_agent(
    workspace: Path,
    agent_id: str,
    agent_config: dict[str, Any],
    prompt: str,
    task_id: str,
    result_path: Path,
    log_path: Path,
    prompt_path: Path,
    mock: bool = False,
) -> AgentRun:
    started_at = now_iso()
    started_monotonic = time.monotonic()
    stdout_path = log_path.with_suffix(".stdout.log")
    stderr_path = log_path.with_suffix(".stderr.log")
    for path in (result_path, stdout_path, stderr_path):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.unlink(missing_ok=True)

    atomic_write_text(prompt_path, prompt)
    effective_prompt = transport_prompt(prompt_path)
    permission_mode = str(agent_config.get("permission_mode") or "")
    if not permission_mode:
        permission_mode = str((agent_config.get("env") or {}).get("DSH_PERMISSION_MODE", ""))

    if mock:
        output = f"[MOCK v21flash-deepseek:{agent_id}] {effective_prompt}"
        atomic_write_text(result_path, output)
        atomic_write_text(stdout_path, output)
        atomic_write_text(stderr_path, "")
        run = AgentRun(
            agent=agent_id,
            task_id=task_id,
            exit_code=0,
            stdout=output,
            output=output,
            command=["<mock>", agent_id, effective_prompt],
            duration_ms=1,
            started_at=started_at,
            finished_at=now_iso(),
            mock=True,
            prompt_path=str(prompt_path),
            permission_mode=permission_mode,
            stdout_path=str(stdout_path),
            stderr_path=str(stderr_path),
            result_path=str(result_path),
            stdout_hash=sha256_text(output),
            stderr_hash=sha256_text(""),
            output_hash=sha256_text(output),
            result_hash=sha256_file(result_path),
        )
        write_log(log_path, run)
        return run

    command = build_command(agent_config, effective_prompt, workspace, result_path)
    environment = os.environ.copy()
    for key, value in (agent_config.get("env") or {}).items():
        environment[str(key)] = expand_env(str(value))

    timeout_seconds = int(agent_config.get("timeout_seconds", 1200))
    stdout = ""
    stderr = ""
    exit_code = -1
    error = ""
    try:
        with stdout_path.open("w", encoding="utf-8", errors="replace") as stdout_handle, stderr_path.open(
            "w", encoding="utf-8", errors="replace"
        ) as stderr_handle:
            completed = subprocess.run(
                command,
                cwd=str(workspace),
                env=environment,
                stdin=subprocess.DEVNULL,
                stdout=stdout_handle,
                stderr=stderr_handle,
                shell=False,
                timeout=timeout_seconds,
                check=False,
            )
        stdout = stdout_path.read_text(encoding="utf-8", errors="replace")
        stderr = stderr_path.read_text(encoding="utf-8", errors="replace")
        exit_code = completed.returncode
    except subprocess.TimeoutExpired as exc:
        error = f"timeout after {timeout_seconds}s"
        stderr = str(exc)
    except OSError as exc:
        error = f"failed to launch command: {exc}"
        stderr = str(exc)

    if agent_id == "codex" and result_path.exists():
        output = result_path.read_text(encoding="utf-8", errors="replace").strip()
    else:
        output = stdout.strip()
    if output:
        atomic_write_text(result_path, output)

    run = AgentRun(
        agent=agent_id,
        task_id=task_id,
        exit_code=exit_code,
        stdout=stdout,
        stderr=stderr,
        output=output,
        command=command,
        duration_ms=int((time.monotonic() - started_monotonic) * 1000),
        started_at=started_at,
        finished_at=now_iso(),
        mock=False,
        error=error,
        prompt_path=str(prompt_path),
        permission_mode=permission_mode,
        stdout_path=str(stdout_path),
        stderr_path=str(stderr_path),
        result_path=str(result_path),
        stdout_hash=sha256_text(stdout),
        stderr_hash=sha256_text(stderr),
        output_hash=sha256_text(output),
        result_hash=sha256_file(result_path) if result_path.exists() else "",
    )
    write_log(log_path, run)
    return run

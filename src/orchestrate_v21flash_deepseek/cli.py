from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Any

from .discussion import run_discussion
from .engine import Engine
from .report import write_report
from .runtime import resolve_command
from .workspace import Workspace, read_json


def _workspace(args: argparse.Namespace) -> Workspace:
    config_path = Path(args.config).resolve() if args.config else None
    return Workspace(Path(args.root).resolve(), config_path=config_path)


def _print_task(task: Any) -> None:
    print(f"{task.id}: {task.status} owner={task.owner} attempts={task.attempts}")
    if task.blocked_reason:
        print(f"  blocked_reason={task.blocked_reason}")
    if task.run:
        print(f"  exit_code={task.run.exit_code} mock={task.run.mock} duration_ms={task.run.duration_ms}")
        if task.run.error:
            print(f"  error={task.run.error}")
    if task.evidence_path:
        print(f"  evidence={task.evidence_path}")


def cmd_doctor(args: argparse.Namespace) -> int:
    workspace = _workspace(args)
    failures = 0
    for agent_id, config in workspace.agents.items():
        command = resolve_command(str(config.get("command", "")))
        print(f"[{agent_id}] command={command}")
        if not command or not (Path(command).exists() or shutil.which(command)):
            print("  status: missing")
            failures += 1
            continue
        try:
            version_command = [command, "--version"]
            if command.lower().endswith((".cmd", ".bat")):
                version_command = [os.environ.get("COMSPEC", "cmd.exe"), "/d", "/s", "/c", "call", command, "--version"]
            completed = subprocess.run(
                version_command,
                shell=False,
                stdin=subprocess.DEVNULL,
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=15,
                check=False,
            )
            first_line = (completed.stdout or completed.stderr).strip().splitlines()
            print(f"  version: {first_line[0] if first_line else 'unknown'}")
            if completed.returncode != 0:
                print(f"  status: failed exit_code={completed.returncode}")
                failures += 1
            else:
                print("  status: ok")
        except Exception as exc:
            print(f"  status: failed error={exc}")
            failures += 1
    return 1 if failures else 0


def cmd_run(args: argparse.Namespace) -> int:
    workspace = _workspace(args)
    spec = read_json(Path(args.task).resolve())
    if not isinstance(spec, dict):
        print(f"Invalid task file: {args.task}", file=sys.stderr)
        return 2
    task = Engine(workspace).run_task(spec, mock=args.mock, force=args.force)
    _print_task(task)
    return 0 if task.status == "succeeded" else 1


def cmd_run_plan(args: argparse.Namespace) -> int:
    workspace = _workspace(args)
    plan_path = Path(args.plan).resolve()
    plan, tasks = Engine(workspace).run_plan(plan_path, mock=args.mock, force=args.force)
    for task in tasks:
        _print_task(task)
    succeeded = sum(1 for task in tasks if task.status == "succeeded")
    print(f"\nPlan complete: {succeeded}/{len(tasks)} tasks succeeded")
    report_path = Path(args.out_dir).resolve() / "v21flash-report.md"
    write_report(report_path, str(plan.get("goal", "")), tasks)
    print(f"report: {report_path}")
    return 0 if succeeded == len(tasks) else 1


def cmd_plan(args: argparse.Namespace) -> int:
    workspace = _workspace(args)
    path = Engine(workspace).create_plan(args.goal, mock=args.mock)
    print(f"plan: {path}")
    return 0


def cmd_orchestrate(args: argparse.Namespace) -> int:
    if not args.goal and not args.plan:
        print("orchestrate requires a goal or --plan", file=sys.stderr)
        return 2
    workspace = _workspace(args)
    plan_path = Path(args.plan).resolve() if args.plan else None
    selected_plan, plan, tasks = Engine(workspace).orchestrate(
        args.goal,
        plan_path=plan_path,
        mock=args.mock,
        force=args.force,
    )
    for task in tasks:
        _print_task(task)
    succeeded = sum(1 for task in tasks if task.status == "succeeded")
    report_path = Path(args.out_dir).resolve() / "v21flash-report.md"
    write_report(report_path, str(plan.get("goal", args.goal or "")), tasks)
    print(f"plan: {selected_plan}")
    print(f"report: {report_path}")
    print(f"Orchestration complete: {succeeded}/{len(tasks)} tasks succeeded")
    return 0 if succeeded == len(tasks) else 1


def cmd_status(args: argparse.Namespace) -> int:
    workspace = _workspace(args)
    tasks = workspace.list_tasks()
    if not tasks:
        print("no tasks")
        return 0
    for task in tasks[: args.limit]:
        _print_task(task)
    return 0


def cmd_report(args: argparse.Namespace) -> int:
    workspace = _workspace(args)
    tasks = workspace.list_tasks()
    out_dir = Path(args.out_dir).resolve()
    path = write_report(out_dir / "v21flash-report.md", args.goal or "Recent V2.1FlashDeepSeek tasks", tasks)
    print(f"report: {path}")
    return 0


def cmd_discuss(args: argparse.Namespace) -> int:
    if args.brief_file:
        brief = Path(args.brief_file).read_text(encoding="utf-8")
    else:
        brief = args.brief or ""
    if not brief.strip():
        print("discuss requires a brief or --brief-file", file=sys.stderr)
        return 2
    workspace = _workspace(args)
    result = run_discussion(
        workspace,
        brief=brief,
        constraints=args.constraints or "",
        mock=args.mock,
    )
    print(f"discussion: {result['discussion_id']}")
    print(f"status: {result['status']} mock={result['mock']}")
    for turn in result["turns"]:
        print(f"{turn['turn']}: owner={turn['owner']} passed={turn['passed']} output={turn['output_path']}")
    if result.get("decision_brief"):
        print(f"decision_brief: {result['decision_brief']}")
    if not result.get("decision_structure_passed", False):
        missing = [name for name, present in result.get("required_response_sections", {}).items() if not present]
        if missing:
            print(f"missing_response_sections: {', '.join(missing)}")
    print("scope: generic decision discussion; no delivery package")
    return 0 if result["status"] == "completed" else 1


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Orchestrate V2.1FlashDeepSeek generic decision discussion and lightweight executor")
    parser.add_argument("--root", default=".", help="workspace root")
    parser.add_argument("--config", help="path to agents.json")
    subparsers = parser.add_subparsers(dest="command", required=True)

    doctor = subparsers.add_parser("doctor", help="check configured agent commands")
    doctor.set_defaults(func=cmd_doctor)

    run = subparsers.add_parser("run", help="run one task JSON file")
    run.add_argument("task", help="path to task JSON")
    run.add_argument("--mock", action="store_true", help="run without model APIs")
    run.add_argument("--force", action="store_true", help="rerun terminal tasks")
    run.set_defaults(func=cmd_run)

    run_plan = subparsers.add_parser("run-plan", help="run a plan JSON file")
    run_plan.add_argument("plan", help="path to plan JSON")
    run_plan.add_argument("--mock", action="store_true", help="run without model APIs")
    run_plan.add_argument("--force", action="store_true", help="rerun terminal tasks")
    run_plan.add_argument("--out-dir", default="reports", help="report output directory")
    run_plan.set_defaults(func=cmd_run_plan)

    plan = subparsers.add_parser("plan", help="create a plan with Codex")
    plan.add_argument("goal", help="planning goal")
    plan.add_argument("--mock", action="store_true", help="create a deterministic mock plan")
    plan.set_defaults(func=cmd_plan)

    orchestrate = subparsers.add_parser("orchestrate", help="create or load a plan and execute it")
    orchestrate.add_argument("goal", nargs="?", help="planning goal when --plan is omitted")
    orchestrate.add_argument("--plan", help="existing plan JSON")
    orchestrate.add_argument("--mock", action="store_true", help="run without model APIs")
    orchestrate.add_argument("--force", action="store_true", help="rerun terminal tasks")
    orchestrate.add_argument("--out-dir", default="reports", help="report output directory")
    orchestrate.set_defaults(func=cmd_orchestrate)

    status = subparsers.add_parser("status", help="show recent task states")
    status.add_argument("--limit", type=int, default=20, help="maximum number of tasks")
    status.set_defaults(func=cmd_status)

    report = subparsers.add_parser("report", help="write a Markdown task report")
    report.add_argument("--goal", help="report title goal")
    report.add_argument("--out-dir", default="reports", help="report output directory")
    report.set_defaults(func=cmd_report)

    discuss = subparsers.add_parser(
        "discuss",
        help="run proposal, challenge, response, and produce a decision brief",
    )
    discuss.add_argument("brief", nargs="?", help="decision brief")
    discuss.add_argument("--brief-file", help="read the brief from a UTF-8 text file")
    discuss.add_argument("--constraints", help="budget, time, scope, risk, or other decision constraints")
    discuss.add_argument("--mock", action="store_true", help="run without model APIs")
    discuss.set_defaults(func=cmd_discuss)

    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    return int(args.func(args))


if __name__ == "__main__":
    raise SystemExit(main())

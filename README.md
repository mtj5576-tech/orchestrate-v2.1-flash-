# Orchestrate V2.1FlashDeepSeek

Orchestrate V2.1FlashDeepSeek is an independent, domain-neutral decision framework based on the V2Flash two-sided verification pattern. It does not import or modify Orchestrate V2Flash or Orchestrate V2.

[中文说明](README.zh-CN.md)

## Core Protocol

Every decision run follows four fixed steps:

1. DeepSeek proposes a concrete, verifiable path.
2. Codex challenges key assumptions and proposes an alternative.
3. DeepSeek responds to the challenge, revises the plan, and gives one final recommendation.
4. V2.1FlashDeepSeek generates a decision brief that states the feasible path and its benefits.

The final response must contain these sections:

```text
## 可行路径
## 带来的好处
## 证据计划
## 兜底方案
## 停止条件
## 挑战回应
```

The framework extracts those sections into `decision-brief.md`. Missing sections are reported in the decision brief and in machine evidence.

## What It Provides

- Two-sided proposal, challenge, and response.
- A decision brief that makes the feasible path and expected benefits explicit.
- Serial DAG execution for lightweight verification.
- Codex and DeepSeek agent configuration.
- Long prompt-file transport for Windows.
- Atomic writes, task locks, and recoverable state.
- Deterministic machine gates.
- JSON task state, evidence, and Markdown reports.

## Requirements

On a new machine, install these first:

- Windows PowerShell 5.1+ or PowerShell 7+.
- Python 3.10+.
- Codex CLI, installed and authenticated.
- DeepSeek Harness (DSH), installed and authenticated.

The default DSH path is:

```text
%APPDATA%\DSH Desktop\host-commands\desktop\bin\dsh.cmd
```

If DSH is installed elsewhere, edit `config\agents.json`.

## Install and Run

```powershell
git clone https://github.com/mtj5576-tech/orchestrate-v2.1-flash-.git
Set-Location .\orchestrate-v2.1-flash-
pwsh -ExecutionPolicy Bypass -File .\bootstrap.ps1
.\run.ps1 doctor
```

Run the mock verification path:

```powershell
.\verify.ps1
.\run.ps1 discuss --brief-file examples\decision_brief.md --mock
```

Run a real two-sided decision discussion:

```powershell
.\run.ps1 discuss --brief-file examples\decision_brief.md --constraints "budget and time are limited; decide within 7 days"
```

You can also pass the brief directly:

```powershell
.\run.ps1 discuss "Evaluate the fastest verifiable path for this optimization." --constraints "one operator; seven-day decision window"
```

## Commands

```text
doctor        Check Codex and DeepSeek commands.
discuss       Run proposal, challenge, response, and decision brief.
run           Run one task JSON file.
run-plan      Run a serial DAG plan.
plan          Ask Codex to generate a plan.
orchestrate   Create or load a plan and execute it.
status        Show recent task states.
report        Write a Markdown task report.
```

## Output Layout

```text
bus/
  discussions/  proposal, challenge, response, decision brief
  tasks/        task state
  evidence/     machine gates and evidence
  logs/         stdout, stderr, combined logs
  prompts/      complete task prompts
  plans/        generated plans
  artifacts/    task artifacts
```

## Scope

Use it for:

- Comparing executable paths.
- Challenging assumptions before spending resources.
- Defining evidence, benefits, fallback, and stop conditions.
- Lightweight decisions for video, software, product, research, operations, or market work.

Do not use it as:

- A renderer or remote media task runner.
- A replacement for a formal release pipeline.
- A high-risk deployment, permission, or financial execution system.

## License

MIT. See `LICENSE`.

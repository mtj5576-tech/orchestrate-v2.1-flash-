from __future__ import annotations

import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from .model import AgentRun, now_iso, sha256_file, sha256_text
from .runtime import run_agent, write_log
from .workspace import Workspace, atomic_write_text, write_json


RESPONSE_SECTIONS = (
    "可行路径",
    "带来的好处",
    "证据计划",
    "兜底方案",
    "停止条件",
    "挑战回应",
)


def _brief_prompt(brief: str, constraints: str = "") -> str:
    constraints_text = constraints.strip() or "No additional constraints were supplied."
    return f"Decision brief:\n{brief.strip()}\n\nConstraints:\n{constraints_text}"


def _proposal_prompt(brief: str, constraints: str, role: str) -> str:
    return (
        f"You are the {role}. Evaluate the decision brief and produce a concrete, testable proposal, "
        "not a finished deliverable package. Preserve facts, assumptions, unknowns, and evidence boundaries. "
        "Use this structure:\n"
        "1. Objective and interpretation\n"
        "2. Facts, assumptions, and unknowns\n"
        "3. Three practical options\n"
        "4. Recommended option and expected benefits\n"
        "5. Fast verification plan with 48-hour and 7-day checks when applicable\n"
        "6. Cost, time, and execution risks\n"
        "7. Stop conditions and evidence that would change the recommendation\n\n"
        + _brief_prompt(brief, constraints)
    )


def _challenge_prompt(brief: str, constraints: str, proposal_path: Path) -> str:
    return (
        "You are the independent challenger. Read the proposal and search for unverified assumptions, "
        "selection bias, hidden costs, missing evidence, unsafe ordering, and false certainty. Then produce "
        "a counter-memo with another viable route and a direct comparison. Do not repeat the first proposal. "
        "Make the challenge concrete enough to change the recommendation if the criticism is correct.\n\n"
        f"First proposal: {proposal_path}\n\n"
        + _brief_prompt(brief, constraints)
    )


def _response_prompt(brief: str, constraints: str, proposal_path: Path, challenge_path: Path) -> str:
    return (
        "You are responding to the independent challenge. Read both documents, explicitly accept or reject "
        "each material criticism, revise the recommendation if warranted, and give one final recommended path. "
        "Return a decision memo only; do not produce a delivery package. Use exactly these level-two headings:\n"
        "## 可行路径\n"
        "Give the single final path that should be adopted.\n"
        "## 带来的好处\n"
        "Give the concrete, verifiable benefits of that path.\n"
        "## 证据计划\n"
        "Give the fastest evidence-collection sequence and acceptance evidence.\n"
        "## 兜底方案\n"
        "Explain how the plan changes if a critical assumption fails.\n"
        "## 停止条件\n"
        "Give precise, measurable stop or change conditions.\n"
        "## 挑战回应\n"
        "Accept or reject every material challenge and explain the revision.\n\n"
        f"Original proposal: {proposal_path}\n"
        f"Challenge and alternative: {challenge_path}\n\n"
        + _brief_prompt(brief, constraints)
    )


def _run_turn(
    workspace: Workspace,
    discussion_id: str,
    turn_id: str,
    owner: str,
    prompt: str,
    output_path: Path,
    mock: bool,
) -> AgentRun:
    log_path = workspace.log_path(f"{discussion_id}-{turn_id}")
    run = run_agent(
        workspace=workspace.root,
        agent_id=owner,
        agent_config=workspace.agents[owner],
        prompt=prompt,
        task_id=f"{discussion_id}-{turn_id}",
        result_path=output_path,
        log_path=log_path,
        prompt_path=workspace.prompt_path(f"{discussion_id}-{turn_id}"),
        mock=mock,
    )
    if mock and turn_id == "response":
        output = "\n".join(
            [
                "# Decision Response",
                "",
                "## 可行路径",
                "采用经过挑战修正后的最小可验证路径：先完成小规模证据门，再决定扩容。",
                "",
                "## 带来的好处",
                "更快暴露关键假设，降低无效投入，并为后续执行提供可追溯证据。",
                "",
                "## 证据计划",
                "先生成最小闭环证据，再按通过条件决定是否进入下一阶段。",
                "",
                "## 兜底方案",
                "关键假设失败时降级为半自动或人工决策路径。",
                "",
                "## 停止条件",
                "证据门未通过时停止扩容并重新讨论。",
                "",
                "## 挑战回应",
                "接受关键假设必须先行验证的批评，并据此调整执行顺序。",
            ]
        )
        atomic_write_text(output_path, output)
        if run.stdout_path:
            atomic_write_text(Path(run.stdout_path), output)
        run.stdout = output
        run.output = output
        run.stdout_hash = sha256_text(output)
        run.output_hash = sha256_text(output)
        run.result_hash = sha256_file(output_path)
        write_log(log_path, run)
    return run


def _extract_section(markdown: str, heading: str) -> str:
    heading_pattern = re.compile(rf"^#{{2,3}}\s+{re.escape(heading)}\s*$", flags=re.MULTILINE)
    match = heading_pattern.search(markdown or "")
    if not match:
        return ""
    content_start = match.end()
    next_heading = re.search(r"^#{2,3}\s+.+$", markdown[content_start:], flags=re.MULTILINE)
    content_end = content_start + next_heading.start() if next_heading else len(markdown)
    return markdown[content_start:content_end].strip()


def _missing_section_text(heading: str, response_path: Path) -> str:
    return (
        f"未在最终回应中检测到 `## {heading}`。请查看最终回应原文：{response_path}"
    )


def _decision_brief(
    discussion_id: str,
    brief: str,
    constraints: str,
    proposal_path: Path,
    challenge_path: Path,
    response_path: Path,
    sections: dict[str, str],
) -> str:
    def section_value(heading: str) -> str:
        return sections.get(heading, "").strip() or _missing_section_text(heading, response_path)

    return "\n".join(
        [
            "# V2.1FlashDeepSeek 通用决策简报",
            "",
            f"- Discussion: {discussion_id}",
            "- Status: awaiting user comparison and selection",
            "- Scope: proposal, challenge, response, and decision brief only; no delivery package is created",
            "- Protocol: DeepSeek proposal -> Codex challenge -> DeepSeek response -> decision brief",
            "",
            "## Brief",
            "",
            brief.strip(),
            "",
            "## Constraints",
            "",
            constraints.strip() or "No additional constraints supplied.",
            "",
            "## 可行路径",
            "",
            section_value("可行路径"),
            "",
            "## 带来的好处",
            "",
            section_value("带来的好处"),
            "",
            "## 证据计划",
            "",
            section_value("证据计划"),
            "",
            "## 兜底方案",
            "",
            section_value("兜底方案"),
            "",
            "## 停止条件",
            "",
            section_value("停止条件"),
            "",
            "## 挑战回应",
            "",
            section_value("挑战回应"),
            "",
            "## Documents",
            "",
            f"1. DeepSeek proposal: {proposal_path}",
            f"2. Codex challenge and alternative: {challenge_path}",
            f"3. DeepSeek final response: {response_path}",
            "",
            "## User decision gate",
            "",
            "- Choose the recommended path, a hybrid, or a new option.",
            "- Validate the highest-cost assumption first.",
            "- Do not start broad execution until the evidence plan has a result.",
        ]
    ).rstrip() + "\n"


def run_discussion(
    workspace: Workspace,
    brief: str,
    constraints: str = "",
    mock: bool = False,
) -> dict[str, Any]:
    if not brief.strip():
        raise ValueError("Decision brief must not be empty")
    for agent_id in ("deepseek", "codex"):
        if agent_id not in workspace.agents:
            raise ValueError(f"Required discussion agent is missing: {agent_id}")

    stamp = datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S")
    discussion_id = f"decision-{stamp}"
    directory = workspace.discussion_dir(discussion_id)
    directory.mkdir(parents=True, exist_ok=True)
    proposal_path = directory / "01-deepseek-proposal.md"
    challenge_path = directory / "02-codex-challenge.md"
    response_path = directory / "03-deepseek-response.md"
    decision_path = directory / "decision-brief.md"
    evidence_path = directory / "discussion.json"

    turns = [
        (
            "proposal",
            "deepseek",
            _proposal_prompt(brief, constraints, "proposal strategist"),
            proposal_path,
        ),
        (
            "challenge",
            "codex",
            _challenge_prompt(brief, constraints, proposal_path),
            challenge_path,
        ),
        (
            "response",
            "deepseek",
            _response_prompt(brief, constraints, proposal_path, challenge_path),
            response_path,
        ),
    ]

    records: list[dict[str, Any]] = []
    status = "completed"
    for turn_id, owner, prompt, output_path in turns:
        run = _run_turn(workspace, discussion_id, turn_id, owner, prompt, output_path, mock)
        records.append(
            {
                "turn": turn_id,
                "owner": owner,
                "output_path": str(output_path),
                "run": run.to_dict(),
                "passed": run.exit_code == 0 and not run.error and bool(run.output.strip()),
            }
        )
        if run.exit_code != 0 or run.error or not run.output.strip():
            status = "failed"
            break

    sections: dict[str, str] = {}
    if status == "completed":
        response_text = response_path.read_text(encoding="utf-8", errors="replace")
        sections = {heading: _extract_section(response_text, heading) for heading in RESPONSE_SECTIONS}
        atomic_write_text(
            decision_path,
            _decision_brief(
                discussion_id,
                brief,
                constraints,
                proposal_path,
                challenge_path,
                response_path,
                sections,
            ),
        )

    section_gate = {heading: bool(value.strip()) for heading, value in sections.items()}
    evidence = {
        "schema_version": 1,
        "scope": "generic-decision-discussion",
        "discussion_id": discussion_id,
        "status": status,
        "brief": brief,
        "constraints": constraints,
        "mock": mock,
        "turns": records,
        "required_response_sections": section_gate,
        "decision_structure_passed": bool(section_gate) and all(section_gate.values()),
        "decision_brief": str(decision_path) if decision_path.exists() else "",
        "delivery_eligible": False,
        "updated_at": now_iso(),
    }
    write_json(evidence_path, evidence)
    return evidence

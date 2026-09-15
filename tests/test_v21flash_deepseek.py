from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

from orchestrate_v21flash_deepseek.engine import Engine  # noqa: E402
from orchestrate_v21flash_deepseek.discussion import run_discussion  # noqa: E402
from orchestrate_v21flash_deepseek.planner import load_plan, validate_plan  # noqa: E402
from orchestrate_v21flash_deepseek.runtime import build_command  # noqa: E402
from orchestrate_v21flash_deepseek.workspace import Workspace, read_json, write_json  # noqa: E402


class V21FlashDeepSeekTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        write_json(
            self.root / "config" / "agents.json",
            {
                "agents": {
                    "codex": {"command": "codex", "args": ["exec", "{prompt}"]},
                    "deepseek": {"command": "dsh.cmd", "args": ["--profile", "headless", "{prompt}"]},
                }
            },
        )
        self.workspace = Workspace(self.root)
        self.engine = Engine(self.workspace)

    def tearDown(self) -> None:
        self.temp.cleanup()

    def _task(self, **overrides):
        task = {
            "id": "task-one",
            "title": "Task one",
            "owner": "deepseek",
            "task_type": "code",
            "prompt": "line one\nline two",
            "dependencies": [],
            "max_attempts": 1,
            "artifacts": [],
            "acceptance_criteria": ["Return output."],
            "output_contains": [],
        }
        task.update(overrides)
        return task

    def test_mock_task_preserves_prompt_and_writes_evidence(self) -> None:
        task = self._task()
        state = self.engine.run_task(task, mock=True, force=True)
        self.assertEqual(state.status, "succeeded")
        self.assertEqual(self.workspace.prompt_path(state.id).read_text(encoding="utf-8"), task["prompt"])
        evidence = read_json(self.workspace.evidence_path(state.id), default={})
        self.assertEqual(evidence["scope"], "light")
        self.assertTrue(evidence["mock"])
        self.assertEqual(evidence["machine_gate"]["status"], "PASS")
        self.assertFalse(evidence["delivery_eligible"])

    def test_missing_declared_artifact_blocks(self) -> None:
        state = self.engine.run_task(self._task(artifacts=["missing.txt"]), mock=True, force=True)
        self.assertEqual(state.status, "blocked")
        self.assertEqual(state.blocked_reason, "machine_gate_failed")
        evidence = read_json(self.workspace.evidence_path(state.id), default={})
        failed = {item["name"] for item in evidence["machine_gate"]["checks"] if not item["passed"]}
        self.assertIn("artifact_exists:missing.txt", failed)

    def test_declared_existing_artifact_is_recorded(self) -> None:
        (self.root / "result.txt").write_text("ok", encoding="utf-8")
        state = self.engine.run_task(self._task(artifacts=["result.txt"]), mock=True, force=True)
        self.assertEqual(state.status, "succeeded")
        evidence = read_json(self.workspace.evidence_path(state.id), default={})
        self.assertEqual(evidence["declared_artifacts"][0]["declared"], "result.txt")
        self.assertEqual(len(evidence["declared_artifacts"][0]["sha256"]), 64)

    def test_output_contains_is_enforced(self) -> None:
        state = self.engine.run_task(
            self._task(output_contains=["[MOCK v21flash-deepseek:deepseek]"]),
            mock=True,
            force=True,
        )
        self.assertEqual(state.status, "succeeded")

    def test_dependency_failure_blocks_downstream_without_execution(self) -> None:
        plan = {
            "goal": "dependency block",
            "tasks": [
                self._task(id="first", artifacts=["missing.txt"]),
                self._task(id="second", dependencies=["first"]),
            ],
        }
        plan_path = self.root / "plan.json"
        write_json(plan_path, plan)
        _, states = self.engine.run_plan(plan_path, mock=True, force=True)
        by_id = {state.id: state for state in states}
        self.assertEqual(by_id["first"].status, "blocked")
        self.assertEqual(by_id["second"].status, "blocked")
        self.assertEqual(by_id["second"].blocked_reason, "dependency_not_succeeded:first")
        self.assertFalse(self.workspace.prompt_path("second").exists())

    def test_cycle_is_rejected_before_execution(self) -> None:
        plan = {
            "goal": "cycle",
            "tasks": [
                self._task(id="a", dependencies=["b"]),
                self._task(id="b", dependencies=["a"]),
            ],
        }
        plan_path = self.root / "cycle.json"
        write_json(plan_path, plan)
        with self.assertRaisesRegex(ValueError, "Cyclic dependency"):
            load_plan(plan_path, set(self.workspace.agents))

    def test_missing_dependency_is_rejected(self) -> None:
        plan = {
            "goal": "missing dependency",
            "tasks": [self._task(id="a", dependencies=["missing"])],
        }
        with self.assertRaisesRegex(ValueError, "missing task"):
            validate_plan(plan, set(self.workspace.agents))

    def test_real_nonzero_exit_is_failed(self) -> None:
        self.workspace.agents["deepseek"] = {
            "command": sys.executable,
            "args": ["-c", "raise SystemExit(7)"],
            "permission_mode": "workspace-write",
        }
        state = self.engine.run_task(self._task(), mock=False, force=True)
        self.assertEqual(state.status, "failed")
        self.assertEqual(state.run.exit_code, 7)

    def test_windows_batch_uses_explicit_cmd_without_shell(self) -> None:
        config = {
            "command": r"C:\tools\agent.cmd",
            "args": ["--profile", "headless", "{prompt}"],
        }
        command = build_command(config, "read the prompt file", self.root, self.root / "out.md")
        self.assertTrue(command[0].lower().endswith("cmd.exe"))
        self.assertEqual(command[1:5], ["/d", "/s", "/c", "call"])
        self.assertEqual(command[-1], "read the prompt file")

    def test_unknown_fields_are_rejected(self) -> None:
        plan = {"goal": "strict", "tasks": [self._task(unexpected=True)]}
        with self.assertRaisesRegex(ValueError, "Unknown task fields"):
            validate_plan(plan, set(self.workspace.agents))

    def test_status_round_trip(self) -> None:
        state = self.engine.run_task(self._task(), mock=True, force=True)
        loaded = self.workspace.load_task(state.id)
        self.assertIsNotNone(loaded)
        self.assertEqual(loaded.status, "succeeded")
        self.assertEqual(loaded.run.output_hash, state.run.output_hash)

    def test_generic_discussion_runs_two_sides_and_writes_decision_brief(self) -> None:
        result = run_discussion(
            self.workspace,
            brief="Choose the fastest verifiable optimization path for a production workflow.",
            constraints="Small budget, one operator, 7-day decision window.",
            mock=True,
        )
        self.assertEqual(result["status"], "completed")
        self.assertEqual([turn["owner"] for turn in result["turns"]], ["deepseek", "codex", "deepseek"])
        self.assertTrue(result["decision_structure_passed"])
        decision_path = Path(result["decision_brief"])
        self.assertTrue(decision_path.is_file())
        decision_text = decision_path.read_text(encoding="utf-8")
        self.assertIn("## 可行路径", decision_text)
        self.assertIn("## 带来的好处", decision_text)
        evidence = json.loads((self.workspace.discussion_dir(result["discussion_id"]) / "discussion.json").read_text(encoding="utf-8"))
        self.assertFalse(evidence["delivery_eligible"])
        self.assertEqual(evidence["scope"], "generic-decision-discussion")


if __name__ == "__main__":
    unittest.main()

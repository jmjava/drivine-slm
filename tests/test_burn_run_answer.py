from __future__ import annotations

import unittest
from pathlib import Path
from unittest.mock import patch

REPO = Path(__file__).resolve().parents[1]
TASK = REPO / "archive" / "pilot" / "pilot-query-001" / "task.json"
PROJECT = Path("/tmp/not-used")


def _refuse_oracle(*_args, **_kwargs):
    raise AssertionError("oracle started")


class TestBurnRunAnswer(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        import sys

        sys.path.insert(0, str(REPO / "python"))

    def _run(self, answer_text, project_dir):
        from drivine_runner.run import RunInput, run_task

        with patch("drivine_runner.run.run_oracle", side_effect=_refuse_oracle) as oracle:
            result = run_task(
                RunInput(
                    task_path=TASK,
                    answer_text=answer_text,
                    project_dir=project_dir,
                )
            )
        oracle.assert_not_called()
        return result

    def test_bytes_answer_must_be_text(self) -> None:
        result = self._run(b"```answer.txt\n42\n```\n", None)
        self.assertEqual(result["stage"], "input")
        self.assertEqual(result["failure_reason"], "answer must be text")
        self.assertFalse(result["passed"])
        self.assertFalse(result["full_task_success"])
        self.assertIsNone(result["oracle_exit_code"])

    def test_non_string_answer_must_be_text(self) -> None:
        result = self._run(123, None)
        self.assertEqual(result["stage"], "input")
        self.assertEqual(result["failure_reason"], "answer must be text")
        self.assertFalse(result["passed"])
        self.assertFalse(result["full_task_success"])
        self.assertIsNone(result["oracle_exit_code"])

    def test_nul_answer_is_rejected(self) -> None:
        result = self._run("```answer.txt\n42\n```\n\x00", None)
        self.assertEqual(result["stage"], "input")
        self.assertEqual(result["failure_reason"], "answer contains a NUL")
        self.assertFalse(result["passed"])
        self.assertFalse(result["full_task_success"])
        self.assertIsNone(result["oracle_exit_code"])

    def test_missing_answer_and_project_still_missing_input(self) -> None:
        result = self._run(None, None)
        self.assertEqual(result["stage"], "input")
        self.assertEqual(result["failure_reason"], "missing answer_text or project_dir")

    def test_both_inputs_still_rejected(self) -> None:
        result = self._run("```answer.txt\n42\n```\n", PROJECT)
        self.assertEqual(result["stage"], "input")
        self.assertEqual(result["failure_reason"], "specify answer_text or project_dir, not both")

    def test_bytes_with_project_dir_still_rejects_both(self) -> None:
        result = self._run(b"bytes", PROJECT)
        self.assertEqual(result["stage"], "input")
        self.assertEqual(
            result["failure_reason"],
            "specify answer_text or project_dir, not both",
        )

    def test_nul_with_project_dir_still_rejects_both(self) -> None:
        result = self._run("has\x00nul", PROJECT)
        self.assertEqual(result["stage"], "input")
        self.assertEqual(
            result["failure_reason"],
            "specify answer_text or project_dir, not both",
        )
        self.assertNotIn("NUL", result["failure_reason"])

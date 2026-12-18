from __future__ import annotations

import json
import os
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
PILOT_QUERY = REPO / "archive" / "pilot" / "pilot-query-001"
PILOT_TIMEOUT = REPO / "archive" / "pilot" / "pilot-timeout-001"


class TestDrivineRunner(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        import sys

        sys.path.insert(0, str(REPO / "python"))

    def test_schema_rejects_unknown_fields(self) -> None:
        from drivine_runner.schema import TaskSpecError, validate_task_dict

        data = json.loads((PILOT_QUERY / "task.json").read_text(encoding="utf-8"))
        data["extra_field"] = "nope"
        with self.assertRaises(TaskSpecError) as ctx:
            validate_task_dict(data, task_path=PILOT_QUERY / "task.json")
        self.assertIn("unknown task fields", str(ctx.exception))

    def test_project_symlink_outside_task_is_rejected(self) -> None:
        from drivine_runner.extract import ExtractionError, load_project_outputs

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            project = root / "proj"
            secret = root / "secret"
            project.mkdir()
            secret.mkdir()
            (secret / "answer.txt").write_text("secret\n", encoding="utf-8")
            os.symlink(secret / "answer.txt", project / "answer.txt")
            with self.assertRaises(ExtractionError):
                load_project_outputs(project, ("answer.txt",))

    def test_schema_rejects_path_traversal_checks(self) -> None:
        from drivine_runner.schema import TaskSpecError, validate_task_dict

        data = json.loads((PILOT_QUERY / "task.json").read_text(encoding="utf-8"))
        data["checks"][0]["path"] = "../escape.txt"
        with self.assertRaises(TaskSpecError) as ctx:
            validate_task_dict(data, task_path=PILOT_QUERY / "task.json")
        self.assertIn("unsafe", str(ctx.exception))

    def test_schema_rejects_path_traversal_fixture(self) -> None:
        from drivine_runner.schema import TaskSpecError, validate_task_dict

        data = json.loads((PILOT_QUERY / "task.json").read_text(encoding="utf-8"))
        data["fixture_dir"] = "../outside"
        with self.assertRaises(TaskSpecError) as ctx:
            validate_task_dict(data, task_path=PILOT_QUERY / "task.json")
        self.assertIn("unsafe", str(ctx.exception))

    def test_schema_rejects_non_hex_sha256(self) -> None:
        from drivine_runner.schema import TaskSpecError, validate_task_dict

        data = json.loads((PILOT_QUERY / "task.json").read_text(encoding="utf-8"))
        data["checks"] = [
            {
                "type": "file_sha256",
                "path": "answer.txt",
                "expected_sha256": "g" * 64,
            }
        ]
        with self.assertRaises(TaskSpecError) as ctx:
            validate_task_dict(data, task_path=PILOT_QUERY / "task.json")
        self.assertIn("expected_sha256", str(ctx.exception))

    def test_schema_rejects_duplicate_check_paths(self) -> None:
        from drivine_runner.schema import TaskSpecError, validate_task_dict

        data = json.loads((PILOT_QUERY / "task.json").read_text(encoding="utf-8"))
        data["checks"] = [dict(data["checks"][0]), dict(data["checks"][0])]
        with self.assertRaises(TaskSpecError) as ctx:
            validate_task_dict(data, task_path=PILOT_QUERY / "task.json")
        self.assertIn("duplicate check path", str(ctx.exception))

    def test_schema_lowercases_sha256(self) -> None:
        from drivine_runner.schema import validate_task_dict

        data = json.loads((PILOT_QUERY / "task.json").read_text(encoding="utf-8"))
        digest = "ab" * 32
        data["checks"] = [
            {
                "type": "file_sha256",
                "path": "answer.txt",
                "expected_sha256": digest.upper(),
            }
        ]
        spec = validate_task_dict(data, task_path=PILOT_QUERY / "task.json")
        self.assertEqual(spec.checks[0].expected_sha256, digest)

    def test_fixture_symlink_is_refused(self) -> None:
        from drivine_runner.extract import ExtractionError, copy_fixture_tree

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            outside = root / "secret.txt"
            outside.write_text("secret\n", encoding="utf-8")
            fixture = root / "fixture"
            fixture.mkdir()
            os.symlink(outside, fixture / "linked.txt")
            with self.assertRaises(ExtractionError) as ctx:
                copy_fixture_tree(fixture, root / "dest")
            self.assertIn("symlink", str(ctx.exception))
            self.assertFalse((root / "dest" / "linked.txt").exists())

    def test_file_check_refuses_symlink(self) -> None:
        from drivine_runner.run import _run_file_checks
        from drivine_runner.schema import FileCheck

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            outside = root / "secret.txt"
            outside.write_text("secret\n", encoding="utf-8")
            project = root / "project"
            project.mkdir()
            os.symlink(outside, project / "answer.txt")
            ok, reason = _run_file_checks(
                project,
                (FileCheck(type="file_equals", path="answer.txt", expected_content="secret\n"),),
            )
        self.assertFalse(ok)
        self.assertIn("symlink", reason or "")

    def test_schema_rejects_path_traversal_outputs(self) -> None:
        from drivine_runner.schema import TaskSpecError, validate_task_dict

        data = json.loads((PILOT_QUERY / "task.json").read_text(encoding="utf-8"))
        data["expected_output_files"] = ["../escape.txt"]
        with self.assertRaises(TaskSpecError) as ctx:
            validate_task_dict(data, task_path=PILOT_QUERY / "task.json")
        self.assertIn("unsafe", str(ctx.exception))

    def test_schema_rejects_absolute_oracle_argv(self) -> None:
        from drivine_runner.schema import TaskSpecError, validate_task_dict

        data = json.loads((PILOT_QUERY / "task.json").read_text(encoding="utf-8"))
        data["oracle_argv"] = ["/usr/bin/python3", "oracle_check.py"]
        with self.assertRaises(TaskSpecError) as ctx:
            validate_task_dict(data, task_path=PILOT_QUERY / "task.json")
        self.assertIn("relative path inside the fixture", str(ctx.exception))

    def test_load_task_spec_refuses_symlink_task_path(self) -> None:
        from drivine_runner.schema import TaskSpecError, load_task_spec

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            target = root / "real-task.json"
            target.write_bytes(b"\xff\xfe")
            link = root / "task-link.json"
            os.symlink(target, link)
            with self.assertRaises(TaskSpecError) as ctx:
                load_task_spec(link)
            self.assertIn("symlink", str(ctx.exception))
            self.assertNotIn("UTF-8", str(ctx.exception))

            missing = root / "missing.json"
            with self.assertRaises(FileNotFoundError):
                load_task_spec(missing)

            bad = root / "bad.json"
            bad.write_bytes(b"\xff\xfe")
            with self.assertRaises(TaskSpecError) as ctx:
                load_task_spec(bad)
            self.assertIn("UTF-8", str(ctx.exception))

    def test_require_number_rejects_nonfinite_timeout(self) -> None:
        from drivine_runner.schema import TaskSpecError, validate_task_dict

        for timeout in (float("nan"), float("inf"), float("-inf")):
            data = json.loads((PILOT_QUERY / "task.json").read_text(encoding="utf-8"))
            data["timeout_seconds"] = timeout
            with self.assertRaises(TaskSpecError) as ctx:
                validate_task_dict(data, task_path=PILOT_QUERY / "task.json")
            self.assertIn("finite", str(ctx.exception))

        data = json.loads((PILOT_QUERY / "task.json").read_text(encoding="utf-8"))
        data["timeout_seconds"] = 1.5
        spec = validate_task_dict(data, task_path=PILOT_QUERY / "task.json")
        self.assertEqual(spec.timeout_seconds, 1.5)

    def test_schema_rejects_oracle_argv_backslash_or_parent_segment(self) -> None:
        from drivine_runner.schema import TaskSpecError, validate_task_dict

        unsafe = (
            "bin\\oracle.sh",
            "..\\oracle.sh",
            "../oracle.sh",
            "bin/../oracle.sh",
            "..",
        )
        for command in unsafe:
            data = json.loads((PILOT_QUERY / "task.json").read_text(encoding="utf-8"))
            data["oracle_argv"] = [command, "oracle_check.py"]
            with self.assertRaises(TaskSpecError) as ctx:
                validate_task_dict(data, task_path=PILOT_QUERY / "task.json")
            self.assertIn("relative path inside the fixture", str(ctx.exception))

        for command in ("oracle.sh", "bin/oracle.sh", "my..script.sh"):
            data = json.loads((PILOT_QUERY / "task.json").read_text(encoding="utf-8"))
            data["oracle_argv"] = [command]
            spec = validate_task_dict(data, task_path=PILOT_QUERY / "task.json")
            self.assertEqual(spec.oracle_argv, (command,))

    def test_schema_rejects_task_id_with_slash_space_or_newline(self) -> None:
        from drivine_runner.schema import TaskSpecError, validate_task_dict

        for task_id in ("bad/id", "bad id", "bad\nid"):
            data = json.loads((PILOT_QUERY / "task.json").read_text(encoding="utf-8"))
            data["task_id"] = task_id
            with self.assertRaises(TaskSpecError) as ctx:
                validate_task_dict(data, task_path=PILOT_QUERY / "task.json")
            self.assertIn("task_id", str(ctx.exception))

    def test_schema_rejects_pins_package_newline(self) -> None:
        from drivine_runner.schema import TaskSpecError, validate_task_dict

        data = json.loads((PILOT_QUERY / "task.json").read_text(encoding="utf-8"))
        data["pins"] = {"source": data["pins"]["source"], "package": "pkg\ninject"}
        with self.assertRaises(TaskSpecError) as ctx:
            validate_task_dict(data, task_path=PILOT_QUERY / "task.json")
        self.assertIn("pins.package", str(ctx.exception))

    def test_schema_rejects_whitespace_oracle_argv_entry(self) -> None:
        from drivine_runner.schema import TaskSpecError, validate_task_dict

        data = json.loads((PILOT_QUERY / "task.json").read_text(encoding="utf-8"))
        data["oracle_argv"] = ["python3", "   "]
        with self.assertRaises(TaskSpecError) as ctx:
            validate_task_dict(data, task_path=PILOT_QUERY / "task.json")
        self.assertIn("non-empty", str(ctx.exception))

    def test_refuses_write_when_parent_directory_is_symlink(self) -> None:
        from unittest.mock import patch

        from drivine_runner.run import RunInput, run_task

        data = json.loads((PILOT_QUERY / "task.json").read_text(encoding="utf-8"))
        data["expected_output_files"] = ["nested/answer.txt"]
        data["checks"] = [
            {
                "type": "file_equals",
                "path": "nested/answer.txt",
                "expected_content": "hello\n",
            }
        ]
        answer = "```nested/answer.txt\nhello\n```"
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            task_dir = root / "task"
            (task_dir / "fixture").mkdir(parents=True)
            task_path = task_dir / "task.json"
            task_path.write_text(json.dumps(data), encoding="utf-8")
            outside = root / "outside"
            outside.mkdir()

            def plant_symlink(_fixture_root: Path, dest: Path) -> None:
                os.symlink(outside, dest / "nested", target_is_directory=True)

            with patch("drivine_runner.run.copy_fixture_tree", side_effect=plant_symlink):
                result = run_task(RunInput(task_path=task_path, answer_text=answer))
            self.assertFalse((outside / "answer.txt").exists())
            self.assertIn("symlink", result["failure_reason"] or "")

    def test_known_good_passes(self) -> None:
        from drivine_runner.run import RunInput, run_task

        good = (PILOT_QUERY / "answers" / "good.md").read_text(encoding="utf-8")
        result = run_task(RunInput(task_path=PILOT_QUERY / "task.json", answer_text=good))
        self.assertTrue(result["full_task_success"])
        self.assertEqual(result["task_id"], "pilot-query-001")
        self.assertEqual(result["runner_version"], "0.1.0")
        self.assertIsNotNone(result["stdout_sha256"])
        self.assertEqual(result["stage"], "complete")

    def test_known_bad_fails(self) -> None:
        from drivine_runner.run import RunInput, run_task

        bad = (PILOT_QUERY / "answers" / "bad.md").read_text(encoding="utf-8")
        result = run_task(RunInput(task_path=PILOT_QUERY / "task.json", answer_text=bad))
        self.assertFalse(result["full_task_success"])
        self.assertFalse(result["passed"])

    def test_extraction_failure(self) -> None:
        from drivine_runner.run import RunInput, run_task

        result = run_task(
            RunInput(
                task_path=PILOT_QUERY / "task.json",
                answer_text="no fences here",
            )
        )
        self.assertFalse(result["full_task_success"])
        self.assertEqual(result["stage"], "extraction")

    def test_timeout(self) -> None:
        from unittest.mock import patch

        from drivine_runner.oracle import OracleResult
        from drivine_runner.run import RunInput, run_task

        answer = "```stub.txt\nok\n```"
        timed = OracleResult(
            exit_code=None,
            timed_out=True,
            stdout=b"",
            stderr=b"",
            transport_error=None,
        )
        with patch(
            "drivine_runner.run.run_oracle",
            return_value=timed,
        ) as mock_oracle:
            result = run_task(
                RunInput(task_path=PILOT_TIMEOUT / "task.json", answer_text=answer)
            )
            mock_oracle.assert_called_once()
        self.assertFalse(result["full_task_success"])
        self.assertTrue(result["oracle_timed_out"])
        self.assertEqual(result["failure_reason"], "oracle timed out")

    def test_result_fields_bounded_previews(self) -> None:
        from drivine_runner.constants import STDOUT_STDERR_PREVIEW_MAX
        from drivine_runner.run import RunInput, run_task

        good = (PILOT_QUERY / "answers" / "good.md").read_text(encoding="utf-8")
        result = run_task(RunInput(task_path=PILOT_QUERY / "task.json", answer_text=good))
        self.assertLessEqual(len(result["stdout_preview"]), STDOUT_STDERR_PREVIEW_MAX + 1)
        self.assertLessEqual(len(result["stderr_preview"]), STDOUT_STDERR_PREVIEW_MAX + 1)

    def test_validate_relative_path_rejects_nul(self) -> None:
        from drivine_runner.paths import PathSafetyError, validate_relative_path

        with self.assertRaises(PathSafetyError):
            validate_relative_path("a\x00b")

    def test_validate_relative_path_rejects_backslash_traversal(self) -> None:
        from drivine_runner.paths import PathSafetyError, validate_relative_path

        with self.assertRaises(PathSafetyError):
            validate_relative_path("..\\x")

    def test_resolve_under_refuses_base_directory(self) -> None:
        from drivine_runner.paths import PathSafetyError, resolve_under

        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            with self.assertRaises(PathSafetyError):
                resolve_under(base, ".")

    def test_assert_no_duplicate_paths_treats_dot_segment_as_duplicate(self) -> None:
        from drivine_runner.paths import PathSafetyError, assert_no_duplicate_paths

        with self.assertRaises(PathSafetyError):
            assert_no_duplicate_paths(["a/./b", "a/b"])

    def test_extract_ignores_unterminated_fence(self) -> None:
        from drivine_runner.extract import extract_fenced_files

        text = "```dangling.txt\nrest of the answer\n```ok.txt\nhello\n```\n"
        files = extract_fenced_files(text)
        self.assertEqual([item.path for item in files], ["ok.txt"])
        self.assertNotIn("rest of the answer", files[0].content)

    def test_extract_rejects_duplicate_paths(self) -> None:
        from drivine_runner.extract import ExtractionError, extract_fenced_files

        text = "```a.txt\none\n```\n```a.txt\ntwo\n```\n"
        with self.assertRaises(ExtractionError) as ctx:
            extract_fenced_files(text)
        self.assertIn("a.txt", str(ctx.exception))

    def test_fence_label_ending_in_slash_is_not_a_file(self) -> None:
        from drivine_runner.extract import extract_fenced_files

        text = "```dir/\nnope\n```\n```ok.txt\nhello\n```\n"
        files = extract_fenced_files(text)
        self.assertEqual([item.path for item in files], ["ok.txt"])

    def test_filter_declared_outputs_reports_undeclared(self) -> None:
        from drivine_runner.extract import (
            ExtractedFile,
            ExtractionError,
            filter_declared_outputs,
        )

        with self.assertRaises(ExtractionError) as ctx:
            filter_declared_outputs(
                [ExtractedFile(path="extra.txt", content="x\n")],
                ("answer.txt",),
            )
        self.assertIn("extra.txt", str(ctx.exception))

    def test_load_project_outputs_fails_when_declared_output_is_directory(self) -> None:
        from drivine_runner.extract import ExtractionError, load_project_outputs

        with tempfile.TemporaryDirectory() as tmp:
            project = Path(tmp) / "proj"
            project.mkdir()
            (project / "answer.txt").mkdir()
            with self.assertRaises(ExtractionError):
                load_project_outputs(project, ("answer.txt",))

    def test_load_project_outputs_refuses_internal_symlink(self) -> None:
        from drivine_runner.extract import ExtractionError, load_project_outputs

        with tempfile.TemporaryDirectory() as tmp:
            project = Path(tmp)
            (project / "real.txt").write_text("inside\n", encoding="utf-8")
            os.symlink(project / "real.txt", project / "answer.txt")
            with self.assertRaises(ExtractionError):
                load_project_outputs(project, ("answer.txt",))

    def test_copy_fixture_tree_refuses_nonempty_destination(self) -> None:
        from drivine_runner.extract import ExtractionError, copy_fixture_tree

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            fixture = root / "fixture"
            fixture.mkdir()
            (fixture / "a.txt").write_text("a\n", encoding="utf-8")
            dest = root / "dest"
            dest.mkdir()
            (dest / "keep.txt").write_text("keep\n", encoding="utf-8")
            with self.assertRaises(ExtractionError):
                copy_fixture_tree(fixture, dest)
            self.assertEqual((dest / "keep.txt").read_text(encoding="utf-8"), "keep\n")

    def test_build_oracle_env_drops_secret_names(self) -> None:
        from unittest.mock import patch

        from drivine_runner.oracle import build_oracle_env

        with patch.dict(
            os.environ,
            {
                "PATH": "/usr/bin",
                "SECRET": "s",
                "API_KEY": "k",
                "TOKEN": "t",
                "DB_PASSWORD": "p",
            },
            clear=False,
        ):
            env = build_oracle_env()
        for key in env:
            upper = key.upper()
            self.assertNotIn("TOKEN", upper)
            self.assertNotIn("KEY", upper)
            self.assertNotIn("SECRET", upper)
            self.assertNotIn("PASSWORD", upper)

    def test_run_oracle_timeout_is_not_nonzero_exit(self) -> None:
        import subprocess
        from unittest.mock import patch

        from drivine_runner.oracle import run_oracle

        timeout = subprocess.TimeoutExpired(cmd=["python3"], timeout=1, output=b"out", stderr=b"err")
        with patch("drivine_runner.oracle.subprocess.run", side_effect=timeout):
            result = run_oracle(("python3", "x"), cwd=".", timeout_seconds=1)
        self.assertTrue(result.timed_out)
        self.assertIsNone(result.exit_code)

    def test_run_oracle_caps_captured_output(self) -> None:
        from drivine_runner.constants import ORACLE_CAPTURE_MAX_BYTES
        from drivine_runner.oracle import run_oracle

        extra = ORACLE_CAPTURE_MAX_BYTES + 32
        script = (
            "import sys; "
            f"sys.stdout.buffer.write(b'x'*{extra}); "
            f"sys.stderr.buffer.write(b'y'*{extra})"
        )
        with tempfile.TemporaryDirectory() as tmp:
            result = run_oracle(
                ("python3", "-c", script),
                cwd=tmp,
                timeout_seconds=10,
            )
        self.assertEqual(len(result.stdout), ORACLE_CAPTURE_MAX_BYTES)
        self.assertEqual(len(result.stderr), ORACLE_CAPTURE_MAX_BYTES)

    def test_run_oracle_rejects_empty_argv(self) -> None:
        from drivine_runner.oracle import run_oracle

        with self.assertRaises(ValueError):
            run_oracle((), cwd=".", timeout_seconds=1)

    def test_run_task_missing_fixture_is_task_validation(self) -> None:
        from drivine_runner.run import RunInput, run_task

        data = json.loads((PILOT_QUERY / "task.json").read_text(encoding="utf-8"))
        with tempfile.TemporaryDirectory() as tmp:
            task_path = Path(tmp) / "task.json"
            task_path.write_text(json.dumps(data), encoding="utf-8")
            result = run_task(
                RunInput(
                    task_path=task_path,
                    answer_text="```answer.txt\n42\n```\n",
                )
            )
        self.assertEqual(result["stage"], "task_validation")

    def test_format_result_json_sorts_keys(self) -> None:
        from drivine_runner.run import format_result_json

        first = format_result_json({"z": 1, "a": {"b": 1, "a": 2}})
        second = format_result_json({"a": {"a": 2, "b": 1}, "z": 1})
        self.assertEqual(first, second)

    def test_require_number_rejects_boolean_timeout(self) -> None:
        from drivine_runner.schema import TaskSpecError, validate_task_dict

        data = json.loads((PILOT_QUERY / "task.json").read_text(encoding="utf-8"))
        data["timeout_seconds"] = True
        with self.assertRaises(TaskSpecError):
            validate_task_dict(data, task_path=PILOT_QUERY / "task.json")

    def test_require_str_rejects_whitespace_only(self) -> None:
        from drivine_runner.schema import TaskSpecError, validate_task_dict

        data = json.loads((PILOT_QUERY / "task.json").read_text(encoding="utf-8"))
        data["prompt"] = "   "
        with self.assertRaises(TaskSpecError):
            validate_task_dict(data, task_path=PILOT_QUERY / "task.json")

    def test_validate_task_dict_rejects_nonpositive_timeout(self) -> None:
        from drivine_runner.schema import TaskSpecError, validate_task_dict

        for timeout in (0, -1):
            data = json.loads((PILOT_QUERY / "task.json").read_text(encoding="utf-8"))
            data["timeout_seconds"] = timeout
            with self.assertRaises(TaskSpecError):
                validate_task_dict(data, task_path=PILOT_QUERY / "task.json")

    def test_load_task_spec_non_utf8_is_task_validation(self) -> None:
        from drivine_runner.run import RunInput, run_task

        with tempfile.TemporaryDirectory() as tmp:
            task_path = Path(tmp) / "task.json"
            task_path.write_bytes(b"\xff\xfe")
            result = run_task(
                RunInput(task_path=task_path, answer_text="```answer.txt\n42\n```\n")
            )
        self.assertEqual(result["stage"], "task_validation")

    def test_cmd_validate_nonzero_when_any_pilot_task_fails(self) -> None:
        import argparse
        import shutil

        from drivine_runner.__main__ import cmd_validate

        with tempfile.TemporaryDirectory() as tmp:
            pilot = Path(tmp) / "pilot"
            shutil.copytree(PILOT_QUERY, pilot / "good")
            bad = pilot / "bad"
            bad.mkdir()
            (bad / "task.json").write_text("{", encoding="utf-8")
            code = cmd_validate(argparse.Namespace(task=str(pilot)))
        self.assertNotEqual(code, 0)

    def test_export_jsonl_refuses_existing_output(self) -> None:
        from drivine_lab.export_jsonl import main

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            source = root / "in.json"
            source.write_text(
                json.dumps(
                    [{"instruction": "a", "response": "b", "topic": "t", "id": "1"}]
                ),
                encoding="utf-8",
            )
            output = root / "out.jsonl"
            output.write_text("keep\n", encoding="utf-8")
            with self.assertRaises(SystemExit):
                main(["--input", str(source), "--output", str(output)])
            self.assertEqual(output.read_text(encoding="utf-8"), "keep\n")

    def test_load_rows_rejects_blank_line_and_non_object(self) -> None:
        from train.train_lora import _load_rows

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            blank = root / "blank.json"
            blank.write_text(
                '[\n{"instruction": "a", "response": "b"}\n\n]\n',
                encoding="utf-8",
            )
            with self.assertRaises(ValueError):
                _load_rows(blank)
            non_object = root / "row.json"
            non_object.write_text("[null]\n", encoding="utf-8")
            with self.assertRaises(ValueError):
                _load_rows(non_object)

    def test_normalize_fence_label_python_case_is_same(self) -> None:
        from drivine_runner.extract import _normalize_fence_label

        self.assertEqual(_normalize_fence_label("Python"), _normalize_fence_label("python"))
        self.assertEqual(
            _normalize_fence_label("Python answer.py"),
            _normalize_fence_label("python answer.py"),
        )
        self.assertEqual(_normalize_fence_label("Python answer.py"), "answer.py")

    def test_extract_fenced_files_keeps_crlf_body(self) -> None:
        from drivine_runner.extract import extract_fenced_files

        text = "```answer.txt\r\nhello\r\nworld\r\n```\r\n"
        files = extract_fenced_files(text)
        self.assertEqual([item.path for item in files], ["answer.txt"])
        self.assertEqual(files[0].content, "hello\r\nworld\r\n")

    def test_preview_says_truncated_when_over_limit(self) -> None:
        from drivine_runner.constants import STDOUT_STDERR_PREVIEW_MAX
        from drivine_runner.oracle import _preview

        preview = _preview(b"y" * (STDOUT_STDERR_PREVIEW_MAX + 5))
        self.assertIn("output was truncated", preview)
        self.assertNotIn("truncated", _preview(b"ok"))

    def test_sha256_text_empty_string(self) -> None:
        from drivine_runner.run import _sha256_text

        self.assertEqual(
            _sha256_text(""),
            "e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855",
        )

    def test_run_task_unnamed_file_is_task_validation(self) -> None:
        from drivine_runner.run import RunInput, run_task

        result = run_task(
            RunInput(
                task_path=PILOT_QUERY / "task.json",
                answer_text="```Python:\nprint(1)\n```\n",
            )
        )
        self.assertEqual(result["stage"], "task_validation")

    def test_run_oracle_rejects_nonpositive_timeout_before_process(self) -> None:
        from unittest.mock import patch

        from drivine_runner.oracle import run_oracle

        for timeout in (0, -1):
            with patch("drivine_runner.oracle.subprocess.run") as mock_run:
                with self.assertRaises(ValueError):
                    run_oracle(
                        ("python3", "-c", "print(1)"),
                        cwd=".",
                        timeout_seconds=timeout,
                    )
                mock_run.assert_not_called()

    def test_export_jsonl_refuses_symlink_output(self) -> None:
        from drivine_lab.export_jsonl import main

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            source = root / "in.json"
            source.write_text(
                json.dumps(
                    [{"instruction": "a", "response": "b", "topic": "t", "id": "1"}]
                ),
                encoding="utf-8",
            )
            secret = root / "secret"
            secret.mkdir()
            target = secret / "out.jsonl"
            link = root / "out.jsonl"
            os.symlink(target, link)
            with self.assertRaises(SystemExit) as ctx:
                main(["--input", str(source), "--output", str(link)])
            self.assertIn("symlink", str(ctx.exception))
            self.assertFalse(target.exists())
            self.assertTrue(link.is_symlink())

    def test_schema_rejects_oracle_argv_newline(self) -> None:
        from drivine_runner.schema import TaskSpecError, validate_task_dict

        for entry in ("oracle\ncheck.py", "oracle\rcheck.py"):
            data = json.loads((PILOT_QUERY / "task.json").read_text(encoding="utf-8"))
            data["oracle_argv"] = ["python3", entry]
            with self.assertRaises(TaskSpecError) as ctx:
                validate_task_dict(data, task_path=PILOT_QUERY / "task.json")
            self.assertIn("newline", str(ctx.exception))

    def test_extract_fenced_files_rejects_newline_in_label(self) -> None:
        from drivine_runner.extract import ExtractionError, extract_fenced_files

        with self.assertRaises(ExtractionError) as ctx:
            extract_fenced_files("```bad\rname.txt\nprint(1)\n```\n")
        self.assertIn("newline", str(ctx.exception))
        files = extract_fenced_files("```answer.txt\r\nhello\r\n```\r\n")
        self.assertEqual([item.path for item in files], ["answer.txt"])

    def test_copy_fixture_tree_refuses_symlink_root(self) -> None:
        from drivine_runner.extract import ExtractionError, copy_fixture_tree

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            real = root / "real-fixture"
            real.mkdir()
            (real / "a.txt").write_text("a\n", encoding="utf-8")
            link = root / "fixture-link"
            os.symlink(real, link, target_is_directory=True)
            dest = root / "dest"
            with self.assertRaises(ExtractionError) as ctx:
                copy_fixture_tree(link, dest)
            self.assertIn("symlink", str(ctx.exception))
            self.assertFalse(dest.exists())

    def test_copy_fixture_tree_refuses_symlink_destination(self) -> None:
        from drivine_runner.extract import ExtractionError, copy_fixture_tree

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            fixture = root / "fixture"
            fixture.mkdir()
            (fixture / "a.txt").write_text("a\n", encoding="utf-8")
            target = root / "real-dest"
            target.mkdir()
            dest = root / "dest-link"
            os.symlink(target, dest, target_is_directory=True)
            with self.assertRaises(ExtractionError) as ctx:
                copy_fixture_tree(fixture, dest)
            self.assertIn("symlink", str(ctx.exception))
            self.assertEqual(list(target.iterdir()), [])
            self.assertTrue(dest.is_symlink())

    def test_copy_fixture_tree_refuses_destination_dotdot_segment(self) -> None:
        from drivine_runner.extract import ExtractionError, copy_fixture_tree

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            fixture = root / "fixture"
            fixture.mkdir()
            (fixture / "a.txt").write_text("a\n", encoding="utf-8")
            nested = root / "nested"
            nested.mkdir()
            dest = nested / ".." / "escaped"
            self.assertIn("..", dest.parts)
            with self.assertRaises(ExtractionError) as ctx:
                copy_fixture_tree(fixture, dest)
            self.assertIn("..", str(ctx.exception))
            self.assertFalse((root / "escaped").exists())

    def test_copy_fixture_tree_refuses_missing_root(self) -> None:
        from drivine_runner.extract import ExtractionError, copy_fixture_tree

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            missing = root / "no-such-fixture"
            dest = root / "dest"
            with self.assertRaises(ExtractionError):
                copy_fixture_tree(missing, dest)
            self.assertFalse(dest.exists())


if __name__ == "__main__":
    unittest.main()
#!/usr/bin/env python3
"""Holds `macos.py` to what GitHub answers, with no network."""

import contextlib
import io
import os
import pathlib
import subprocess
import tempfile
import unittest
from unittest import mock

import macos

# As GitHub gave them, less what is not read.
RAN = {"conclusion": "success", "runner_id": 1000036069, "steps": [{"conclusion": "success"}]}
NO_MACHINE = {"conclusion": "cancelled", "runner_id": 0, "steps": []}
URL = "https://github.com/o/r/actions/runs/7"
ENDED = {"status": "completed", "html_url": URL}


class VerdictOf(unittest.TestCase):
    def test_a_job_with_no_machine_is_apart_from_one_that_was_stopped(self):
        for jobs, verdict in [
            ([RAN], macos.Verdict.PASSED),
            ([NO_MACHINE], macos.Verdict.NO_MACHINE),
            ([NO_MACHINE | {"runner_id": None}], macos.Verdict.NO_MACHINE),
            ([RAN | {"conclusion": "failure"}], macos.Verdict.FAILED),
            ([RAN | {"conclusion": "cancelled"}], macos.Verdict.FAILED),
            ([NO_MACHINE | {"runner_id": 5}], macos.Verdict.FAILED),
            ([NO_MACHINE | {"steps": [{"conclusion": "cancelled"}]}], macos.Verdict.FAILED),
            ([NO_MACHINE | {"conclusion": "failure"}], macos.Verdict.FAILED),
            ([], macos.Verdict.FAILED),
            ([RAN, RAN], macos.Verdict.FAILED),
        ]:
            with self.subTest(jobs=jobs):
                self.assertIs(macos.verdict_of(jobs), verdict)


class Ask(unittest.TestCase):
    def test_a_body_is_posted_as_json_and_the_answer_is_read(self):
        for body, more, sent in [
            (None, [], None),
            ({"ref": "b"}, ["--method", "POST", "--input", "-"], '{"ref": "b"}'),
        ]:
            answer = subprocess.CompletedProcess([], 0, stdout='{"status": "queued"}')
            with (
                self.subTest(body=body),
                mock.patch.dict(os.environ, {"GITHUB_REPOSITORY": "o/r"}),
                mock.patch.object(macos.subprocess, "run", return_value=answer) as run,
            ):
                self.assertEqual(macos.ask("runs/7", body), {"status": "queued"})
                run.assert_called_once_with(
                    ["gh", "api", "repos/o/r/actions/runs/7", *more],
                    input=sent,
                    stdout=subprocess.PIPE,
                    text=True,
                    check=True,
                )


class Start(unittest.TestCase):
    def test_it_starts_the_branch_at_the_commit_and_gives_the_number(self):
        for head_ref, ref_name, branch in [("", "master", "master"), ("topic", "5/merge", "topic")]:
            with self.subTest(branch=branch), tempfile.TemporaryDirectory() as folder:
                output = pathlib.Path(folder, "output")
                environment = {
                    "GITHUB_HEAD_REF": head_ref,
                    "GITHUB_REF_NAME": ref_name,
                    "GITHUB_SHA": "c0",
                    "GITHUB_OUTPUT": str(output),
                }
                started = {"workflow_run_id": 7, "html_url": URL}
                with (
                    mock.patch.dict(os.environ, environment),
                    mock.patch.object(macos, "ask", return_value=started) as ask,
                    contextlib.redirect_stdout(io.StringIO()),
                ):
                    macos.start("gate.yml", "macos-26")
                self.assertEqual(output.read_text(encoding="utf-8"), "run=7\n")
                ask.assert_called_once_with(
                    "workflows/gate.yml/dispatches",
                    {
                        "ref": branch,
                        "inputs": {"os": "macos-26", "commit": "c0"},
                        "return_run_details": True,
                    },
                )


class Wait(unittest.TestCase):
    def wait(self, answers):
        """The status, the lines said, the paths asked for, and the count of pauses."""
        said = io.StringIO()
        with (
            mock.patch.object(macos, "ask", side_effect=answers) as ask,
            mock.patch.object(macos.time, "sleep") as sleep,
            contextlib.redirect_stdout(said),
        ):
            status = macos.wait(7)
        paths = [call.args[0] for call in ask.call_args_list]
        return status, said.getvalue().splitlines(), paths, sleep.call_count

    def test_it_asks_until_the_run_has_ended(self):
        status, said, paths, pause_count = self.wait(
            [
                {"status": "queued"},
                subprocess.CalledProcessError(1, "gh"),
                {"status": "in_progress"},
                ENDED,
                {"jobs": [RAN]},
            ]
        )
        self.assertEqual((status, said[-1], pause_count), (0, f"passed: {URL}", 3))
        self.assertEqual(paths, ["runs/7"] * 4 + ["runs/7/jobs"])

    def test_no_machine_is_a_warning_and_a_failure_fails(self):
        for job, status, line in [
            (NO_MACHINE, 0, f"::warning::not tested on macOS, as no machine took the job: {URL}"),
            (RAN | {"conclusion": "failure"}, 1, f"::error::failed on macOS: {URL}"),
        ]:
            with self.subTest(job=job):
                self.assertEqual(self.wait([ENDED, {"jobs": [job]}])[:2], (status, [line]))


class Main(unittest.TestCase):
    def test_the_command_line_of_the_action_reaches_each_command(self):
        with (
            mock.patch.object(macos.sys, "argv", ["macos.py", "start", "gate.yml", "macos-26"]),
            mock.patch.object(macos, "start") as start,
        ):
            macos.main()
        start.assert_called_once_with("gate.yml", "macos-26")

        for status in [0, 1]:
            with (
                self.subTest(status=status),
                mock.patch.object(macos.sys, "argv", ["macos.py", "wait", "7"]),
                mock.patch.object(macos, "wait", return_value=status) as wait,
                self.assertRaises(SystemExit) as ended,
            ):
                macos.main()
            wait.assert_called_once_with(7)
            self.assertEqual(ended.exception.code, status)


if __name__ == "__main__":
    unittest.main()

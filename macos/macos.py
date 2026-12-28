#!/usr/bin/env python3
"""Starts a workflow on macOS for the commit of this run, and says how it ended.

`start <workflow> <label>` gives the number of the run it started as the output `run`. `wait <run>`
ends as that run does, but where no machine took it: that is a warning.

Both ask GitHub by `gh`, with the token in `GH_TOKEN`. The time limit of the job bounds the wait.
"""

import argparse
import enum
import json
import os
import subprocess
import sys
import time

PAUSE_S = 30


class Verdict(enum.Enum):
    PASSED = enum.auto()
    NO_MACHINE = enum.auto()
    FAILED = enum.auto()


def verdict_of(jobs):
    """Judges the jobs of a run that ended.

    A job that waited for a machine in vain is `cancelled`, as is one that was stopped, but it has no
    runner and no step. One that a person cancelled as it waited looks the same, and is as untested.
    """
    if len(jobs) != 1:
        return Verdict.FAILED
    [job] = jobs
    if job["conclusion"] == "success":
        return Verdict.PASSED
    if job["conclusion"] == "cancelled" and not job["runner_id"] and not job["steps"]:
        return Verdict.NO_MACHINE
    return Verdict.FAILED


def ask(path, body=None):
    """GitHub's answer for a path under the repository's `actions`: a GET, or a POST of `body`."""
    command = ["gh", "api", f"repos/{os.environ['GITHUB_REPOSITORY']}/actions/{path}"]
    sent = None
    if body is not None:
        command += ["--method", "POST", "--input", "-"]
        sent = json.dumps(body)
    answer = subprocess.run(command, input=sent, stdout=subprocess.PIPE, text=True, check=True)
    return json.loads(answer.stdout)


def start(workflow, label):
    # A pull request's `GITHUB_REF_NAME` is `<number>/merge`, which is no branch to start a run on.
    branch = os.environ.get("GITHUB_HEAD_REF") or os.environ["GITHUB_REF_NAME"]
    # The commit too, as the branch may have moved on.
    inputs = {"os": label, "commit": os.environ["GITHUB_SHA"]}
    body = {"ref": branch, "inputs": inputs, "return_run_details": True}
    started = ask(f"workflows/{workflow}/dispatches", body)
    print(started["html_url"])
    with open(os.environ["GITHUB_OUTPUT"], "a", encoding="utf-8") as output:
        output.write(f"run={started['workflow_run_id']}\n")


def wait_for_end(number):
    """The run once it has ended, and its jobs. A request that fails is made again."""
    while True:
        try:
            run = ask(f"runs/{number}")
            if run["status"] == "completed":
                return run, ask(f"runs/{number}/jobs")["jobs"]
        except subprocess.CalledProcessError as error:
            print(f"asking again in {PAUSE_S} s: {error}", flush=True)
        time.sleep(PAUSE_S)


def wait(number):
    """The exit status."""
    run, jobs = wait_for_end(number)
    match verdict_of(jobs):
        case Verdict.PASSED:
            print(f"passed: {run['html_url']}")
            return 0
        case Verdict.NO_MACHINE:
            print(f"::warning::not tested on macOS, as no machine took the job: {run['html_url']}")
            return 0
        case Verdict.FAILED:
            print(f"::error::failed on macOS: {run['html_url']}")
            return 1


def main():
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    commands = parser.add_subparsers(dest="command", required=True)
    start_parser = commands.add_parser("start")
    start_parser.add_argument("workflow")
    start_parser.add_argument("label")
    commands.add_parser("wait").add_argument("run", type=int)
    args = parser.parse_args()
    if args.command == "start":
        start(args.workflow, args.label)
    else:
        sys.exit(wait(args.run))


if __name__ == "__main__":
    main()

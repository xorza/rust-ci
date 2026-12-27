#!/usr/bin/env bash
# Holds `judge.sh` to what it says of lists of jobs, cut from those that GitHub gave.
set -euo pipefail

here="$(dirname "${BASH_SOURCE[0]}")"
folder="$(mktemp -d)"
trap 'rm -rf "$folder"' EXIT

ran='"runner_id": 7, "steps": [{}]'
none='"runner_id": 0, "steps": []'
judge='{"name": "result", "conclusion": null, "runner_id": 8, "runner_name": "the judge", "steps": [{}]}'

# What a list gives: its name, the status, what is said, and each job of it.
check() {
    local name="$1" status="$2" said="$3" given=0
    shift 3
    # A page a job, as a long list has more than one.
    for job in "$@" "$judge"; do
        echo "{\"jobs\": [$job]}"
    done >"$folder/jobs.json"
    : >"$folder/summary.md"
    RUNNER_NAME="the judge" GITHUB_STEP_SUMMARY="$folder/summary.md" bash "$here/judge.sh" "$folder/jobs.json" >"$folder/said" 2>&1 || given=$?
    diff <(echo "status $status${said:+$'\n'$said}") <(echo "status $given" && cat "$folder/said") ||
        { echo "::error::$name" && exit 1; }
    # The summary has the same lines, and a run with nothing to say has none.
    diff <(sed -E 's/^::[a-z]+::/- /' "$folder/said" | grep '^- ' || true) "$folder/summary.md" ||
        { echo "::error::$name, in the summary" && exit 1; }
}

well="{\"name\": \"gate (ubuntu-26.04)\", \"conclusion\": \"success\", $ran}"
skipped='{"name": "bootstrap-c", "conclusion": "skipped", "runner_id": null, "steps": []}'
failed="{\"name\": \"gate (macos-26)\", \"conclusion\": \"failure\", $ran}"
untaken="{\"name\": \"gate (macos-26)\", \"conclusion\": \"cancelled\", $none}"
unknown='{"name": "gate (macos-26)", "conclusion": "cancelled", "runner_id": null, "steps": []}'
going='{"name": "gate (macos-26)", "conclusion": null, "runner_id": 9, "runner_name": "another", "steps": [{}]}'
queued='{"name": "gate (macos-26)", "conclusion": null, "runner_id": null, "runner_name": null, "steps": []}'
stopped="{\"name\": \"bootstrap-c (ubuntu-26.04)\", \"conclusion\": \"cancelled\", $ran}"
unnamed='::error::gate (macos-26): it has not ended, so the job that judges does not name it in `needs`'
no_machine='::warning::not tested: gate (macos-26), as GitHub had no machine for it'

check 'all well' 0 '' "$well" "$skipped"
check 'one that failed' 1 '::error::gate (macos-26): failure' "$well" "$failed"
check 'one with no machine' 0 "$no_machine" "$well" "$untaken"
check 'one with no machine and no number for it' 0 "$no_machine" "$well" "$unknown"
check 'one that still runs' 1 "$unnamed" "$well" "$going"
check 'one that waits' 1 "$unnamed" "$well" "$queued"
check 'one that ran and was stopped' 1 '::error::bootstrap-c (ubuntu-26.04): cancelled' "$well" "$stopped"
check 'one with no machine beside one that failed' 1 "$no_machine"$'\n''::error::bootstrap-c (ubuntu-26.04): cancelled' "$untaken" "$stopped"
check 'no job but the one that judges' 1 '::error::the list holds no other job'
echo 'every list is judged as it should be'

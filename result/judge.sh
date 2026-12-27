#!/usr/bin/env bash
# Judges the jobs of a run by the file given, which holds each page of GitHub's list of them.
set -euo pipefail

# The job that judges is in the list too, and has not ended. One that no machine took is `cancelled`
# with no runner and no step, where one that was stopped, as by its time limit, has both.
judged="$(jq --raw-output --slurp --arg self "$RUNNER_NAME" '
    [.[].jobs[] | select(.conclusion != null or .runner_name != $self)]
    | if length == 0 then "unlisted" else .[] end
    | if . == "unlisted" then .
      elif .conclusion == null then "unended \(.name)"
      elif .conclusion == "success" or .conclusion == "skipped" then empty
      elif .conclusion == "cancelled" and (.runner_id // 0) == 0 and (.steps | length) == 0
      then "untested \(.name)"
      else "\(.conclusion) \(.name)" end
' "$1")"

is_red=false
while read -r how name; do
    case "$how" in
    '') continue ;;
    unlisted) line='the list holds no other job' kind=error is_red=true ;;
    unended) line="$name: it has not ended, so the job that judges does not name it in \`needs\`" kind=error is_red=true ;;
    untested) line="not tested: $name, as GitHub had no machine for it" kind=warning ;;
    *) line="$name: $how" kind=error is_red=true ;;
    esac
    echo "::$kind::$line"
    echo "- $line" >>"$GITHUB_STEP_SUMMARY"
done <<<"$judged"

if "$is_red"; then
    exit 1
fi

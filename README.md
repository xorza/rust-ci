# rust-ci

Composite GitHub Actions that give each Rust repository the same CI lane on Linux, macOS and Windows,
and a failure that says what broke. A repository pins the commit of a tag, here `<sha>`, with the tag
in a comment for Dependabot:

```yaml
# .github/workflows/gate.yml: the gate, once for every OS
name: Gate
run-name: gate (${{ inputs.os }})
on:
  workflow_call:
    inputs:
      os: { required: true, type: string }
  workflow_dispatch:
    inputs:
      os: { required: true, type: string }
      commit: { type: string }
permissions:
  contents: read
defaults:
  run:
    shell: bash

jobs:
  gate:
    name: gate (${{ inputs.os }})
    runs-on: ${{ inputs.os }}
    timeout-minutes: 120
    steps:
      - uses: actions/checkout@<sha> # v7
        with:
          ref: ${{ inputs.commit }}
          persist-credentials: false
      - uses: xorza/rust-ci/setup@<sha> # v2
        with:
          apt-packages: libclang-dev
      - id: prepared
        uses: xorza/rust-ci/lavapipe@<sha> # v2
      - run: cargo fmt --all --check
      - name: Test
        uses: xorza/rust-ci/test@<sha> # v2
        if: ${{ !cancelled() && steps.prepared.outcome == 'success' }}
        timeout-minutes: 60
        with:
          command: cargo --locked test
      - uses: xorza/rust-ci/failure-report@<sha> # v2
        if: failure()
        with:
          paths: test_output/**
```

```yaml
# .github/workflows/ci.yml
jobs:
  gate:
    name: gate
    strategy:
      fail-fast: false
      matrix:
        os: [ubuntu-26.04, windows-2025]
    uses: ./.github/workflows/gate.yml
    with:
      os: ${{ matrix.os }}

  macos:
    name: macos
    if: ${{ !github.event.pull_request.head.repo.fork }} # The token of a fork may start nothing.
    runs-on: ubuntu-26.04
    timeout-minutes: 140 # What GitHub takes to give up on a machine, some 17, and the gate's limit.
    permissions:
      actions: write
    steps:
      - uses: xorza/rust-ci/macos@<sha> # v2
        with:
          workflow: gate.yml
          os: macos-26

  workflows:
    name: workflow checks
    runs-on: ubuntu-26.04
    steps:
      - uses: actions/checkout@<sha> # v7
        with:
          persist-credentials: false
      - uses: xorza/rust-ci/workflow-check@<sha> # v2
```

| Action | What it does |
|---|---|
| `setup` | Installs the toolchain of the `rust-toolchain.toml` in `folder`, the root where none is named, and the `apt-packages`, sets `RUST_BACKTRACE=full`, restores the build cache, and arms the OS's route from a crash to a stack, which it proves with one crash |
| `lavapipe` | Installs Mesa lavapipe on Linux and Windows, and prints the adapter on each OS |
| `test` | Runs a test command and keeps its output for `failure-report` |
| `macos` | Starts the gate on macOS as a run of its own, waits for it and ends as it did; no machine is a warning |
| `failure-report` | Prints each crash's stack, lists crashes and failed tests in the job summary, and uploads `paths` |
| `workflow-check` | Runs `actionlint` and `zizmor` |

## Decisions

- **The shared steps live in this repository**, which each caller pins by a tag's commit, as
  [rust-lang/simpleinfra](https://github.com/rust-lang/simpleinfra) holds shared actions. Refused:
  actions in one caller, which the others cannot see in a standalone checkout; a copy in each caller,
  which drifts.
- **`cargo test` in each caller.** Tests keep one process and any device they share, and a crash's
  stack names the test by its frames, and by its thread name, which Linux cuts to 15 characters.
  Refused: nextest, which runs slower with a process per test and can hide a crash that needs two
  tests in one process; nextest in CI alone, as CI and a local gate would then differ. Cost: no JUnit
  and no per-test timeout.
- **A `rust-toolchain.toml` in each caller**, so CI and a local build use one compiler, and a new lint
  arrives in a commit. Refused: `stable`, which can turn a master red with no commit that caused it; a
  version in `setup`, as a local gate could then pass where CI fails. Cost: a bump in each caller, and
  rustup installs that version on each machine.
- **A push cancels the older run on master too.** Refused: cancelling pull request runs alone, as
  [wgpu](https://github.com/gfx-rs/wgpu/blob/trunk/.github/workflows/ci.yml) does, for its CI minutes;
  a push that waits for the older run, which gives more commits a result and the newest one's later.
  Cost: a cancelled commit has no result, and in a series of quick pushes only the last one has.
- **A push of Markdown that nothing builds or compares starts no run**, by `paths` on the caller's
  `push`, and so cancels none. Refused: every push, as notes then cancel the run of code. Cost: the
  newest commit may have no run, and the last one that has is read.
- **macOS is a run of its own**, which the job `macos` starts, waits for and ends as. GitHub gives up
  on a Mac after 15 minutes, cancels the job, and fails its run whatever `continue-on-error` says
  ([one such run](https://github.com/xorza/rust-ci/actions/runs/52130179747)). The job reads how the
  other run ended, and tells a Mac that never came, a warning, from a failure. The token of the
  caller's run starts it, as
  [`workflow_dispatch`](https://docs.github.com/en/actions/how-tos/write-workflows/choose-when-workflows-run/trigger-a-workflow)
  lets it, so it is a run of `github-actions[bot]` and the owner gets no notice for it. Refused:
  `continue-on-error`; another label, as [others report](https://github.com/orgs/community/discussions/211885)
  the same of `macos-latest`; a second try, 15 minutes more for a machine that seldom comes. Cost: a Linux machine
  that waits; a green run may have no macOS in it, which its warning says; none for a pull request
  from a fork.
- **The gate is one file, `gate.yml`**, which `ci.yml` calls for Linux and Windows and `macos` starts,
  so the steps stand once. Refused: a composite action of them, which GitHub shows as one step.
- **A lane runs past an earlier lane's failure, and not past a failed preparation**: its `if` reads the
  outcome of the last step before the lanes, `prepared`. Refused: `!cancelled()` alone, by which one
  failed checkout reads as a failure of each lane.
- **`actionlint`, `zizmor` and Dependabot in each caller.** Refused: no checks, as a workflow error
  then shows only on a run. Cost: Dependabot pull requests, and findings to fix or waive.
- **A step limit ends a hang, with no stack.** Refused for now: a signal on timeout, as cirunner sends
  it, until a hang shows.
- **A proof in each lane.** `setup` fails unless one crash gives a stack with the program's own
  frame, so "no crash" in a report means none. Refused: arming alone, as in
  [ci-core-dumper](https://github.com/mdavidsaver/ci-core-dumper), where a missed limit reads as no
  crash.
- **Each OS's own route to one report.** Linux: `core_pattern` and `gdb`. macOS: CrashReporter's `.ips`
  report, which needs no sudo and no entitlement, where a core needs
  [`get-task-allow`](https://nasa.github.io/trick/howto_guides/How-to-dump-core-file-on-MacOS). Windows:
  [WER `LocalDumps`](https://learn.microsoft.com/windows/win32/wer/collecting-user-mode-dumps) and
  `cdb`, as [cirunner](https://github.com/pjsip/cirunner) uses them, with `MSYS=winjitdebug`, as bash
  otherwise [stops WER](https://gist.github.com/jeremyd2019/3069ae1d44e86f4695087b98271af5d9) for its
  children.
- **A stack in the log, not a dump in an artifact.** A core can take gigabytes, and a stack is what a
  person reads first.
- **A hash on each download.** Refused: the retry alone, as
  [wgpu's install-mesa](https://github.com/gfx-rs/wgpu/blob/trunk/.github/actions/install-mesa/action.yml)
  has it, where a changed archive runs unseen.

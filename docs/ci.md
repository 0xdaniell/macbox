# Where to run Apple checks

Use Linux for tests that need no Apple frameworks. Run Xcode and iPhone tests on
a hosted Mac for pull requests. Use a dedicated MacBox guest when the test needs
the local graphics stack, installed software or a persistent Mac. Keep the
interactive desktop separate from unattended jobs.

## Pull requests

- [Desktop](../.github/workflows/desktop.yml) checks the launcher, browser and MCP
  against a disposable QEMU guest on Ubuntu. It can catch a broken transport
  without downloading macOS. It cannot tell whether an Apple application runs.
- [Apple Silicon reference](../.github/workflows/apple-reference.yml) runs on
  [GitHub's Xcode 27 image](https://blog.github.com/changelog/2026-10-15-xcode-27-runner-image-generally-available/).
  Changes to the Apple or translation benchmarks and this workflow trigger it.
  It runs the Mac probe, a clean Xcode build, an unchanged rebuild, three edits,
  an iPhone XCTest suite and the CPU reference. Manual runs can select
  `macos-26`. Check the logged Xcode build and simulator OS before comparing
  results. Hosted jobs skip Metal because a GPU is not guaranteed.
- [Website](../.github/workflows/pages.yml) builds the site and checks its links
  and CLI examples. Publishing happens separately.

Each pull request uses a fresh hosted worker. A newer revision cancels an
obsolete Apple benchmark. Runtime on the worker excludes time in GitHub's
queue, provisioning and checkout. Measure both before choosing a CI service.

## Check a Mac

Install Xcode from Apple, complete first launch with the owner's approval and
[install the iOS runtime](https://developer.apple.com/documentation/xcode/downloading-and-installing-additional-xcode-components)
in Xcode's Components settings. An SDK permits compilation. A test also
needs a concrete simulator destination. From a checkout in macOS, run

```sh
xcode-select -p
xcodebuild -version
xcodebuild -checkFirstLaunchStatus
xcodebuild -showsdks
time bash src/bench/apple/smoke.sh
python3 src/bench/apple/run.py --edits 3
python3 src/bench/apple/simulator.py
```

The [smoke check](../src/bench/apple/smoke.sh) compiles a command-line tool,
launches it five times, checks the index and round-trips text through RTF.
Pass `--metal` to compile a shader, render ten frames and check both final
images. To separate Mac execution from compilation, pass `--prebuilt FILE`
before `--metal` with a trusted, matching Mach-O executable. The script runs
that executable with your account's permissions.

[The Xcode benchmark](../src/bench/apple/README.md) checks the complete index
and changed revision after each build. Use `--skip-metal` to match the hosted
run. The [iPhone check](../src/bench/apple/simulator.py) selects an eligible
iPhone from Xcode, runs the package's XCTest target once with parallel testing
off, reads the result bundle and fails on a missing destination, failed tests
or fewer than two passes. It measures discovery separately from build and test.
It uses temporary DerivedData. Xcode may keep simulator state and system caches.
These library tests do not cover app UI, signing or distribution.

## Private worker

For a trial, run the commands above in an already running Mac. A browser stream
is unnecessary. For continuous use, provision a separate licensed guest with a
dedicated non-admin build account. Keep personal files, signing keys, MCP
credentials and access to the shared desktop out of the guest. Use a logged-in
GUI session for simulator jobs. Follow GitHub's
[runner setup](https://docs.github.com/en/actions/how-tos/manage-runners/self-hosted-runners/add-runners)
inside the guest. Restrict registration to a trusted private repository and
add a custom `macbox` label. Run one job at a time per guest.

A self-hosted worker can retain changes from earlier jobs. Only run reviewed
code and dependencies. Never attach the shared Mac or a persistent runner to
public pull requests. Labels and branch filters route jobs. They provide no
isolation against a writer who can change workflows.

This example is for a private copy with a protected main branch, the same
probe sources and a dedicated ARM64 MacBox runner. It is intentionally absent
from the public workflows.

```yaml
name: Check the private Mac
on:
  workflow_dispatch:
permissions:
  contents: read
concurrency: macbox-desktop
jobs:
  verify:
    if: github.ref == 'refs/heads/main' && github.event.repository.private
    runs-on: [self-hosted, macOS, ARM64, macbox]
    timeout-minutes: 20
    steps:
      - uses: actions/checkout@v7
        with:
          persist-credentials: false
      - run: xcodebuild -checkFirstLaunchStatus
      - run: time bash src/bench/apple/smoke.sh --metal
      - run: python3 src/bench/apple/simulator.py
```

For an app repository replace the probes with its own build and test scheme.
Measure a typical change, a full build, the simulator's first boot and a repeat.
Record queue time, job time and failures. A small command-line package cannot
predict a React Native, SwiftUI or multi-target build.

## Measured on MacBox

On December 30, 2026 we ran Xcode 27.3 (27C47), Swift 6.4.4 and macOS 27.3.1
(26C91) on an ARM64 desktop under Rootstock on an Intel Core Ultra 7 265.
The guest was already running. Each invocation of `run.py --edits 3` created
a separate package copy, module cache and DerivedData directory. Both runs
passed the output, RTF and Metal checks. System caches survived across runs.

| Elapsed seconds | First run | Repeat |
| --- | ---: | ---: |
| Fresh build through receiving the result | 29.478 | 13.520 |
| No source change through result | 3.175 | 3.051 |
| Edit 1 through result | 4.456 | 4.287 |
| Edit 2 through result | 4.314 | 4.232 |
| Edit 3 through result | 4.487 | 4.463 |
| RTF round trip | 0.224 | 0.205 |
| Whole benchmark, including Metal, rounded to seconds | 48 | 31 |

The median edit took 4.39 seconds across six changes. In the repeat run
the build command took 3.90–3.98 seconds per edit. Starting
the process and reading its output took 0.31–0.52 seconds. Reusing build
state matters even for this small package.

We also compiled the same sources for arm64 macOS on Linux. A direct
`swiftc` invocation took 2.248 seconds with a fresh module cache and 0.605
seconds repeating the same command. Three separate runs of
`smoke.sh --prebuilt FILE --metal` inside the Mac took 2.544, 1.101 and
1.037 seconds. Each included five launches, document conversion and GPU
readback. File transfer, VM startup and queueing were outside these times.
This path exercises the Mac binary and frameworks. Keep the Xcode job for
project configuration, dependency resolution and incremental build coverage.

# Measuring ARM translation

There are three different questions.

* How much active vCPU time does the translator itself spend generating code?
  Use a separate monitor with counters and a new code store.
* How long does an application take? Use the installed monitor without counters.
  [guest.py](../desktop/guest.md) compares a fresh store, a persisted store,
  native x86-64 in KVM and QEMU TCG. The ARM and x86 builds use the same
  source and package versions but different binaries and kernels.
* How fast do the same ARM instructions execute on Apple silicon? Use the
  Apple reference and the disposable ARM guest. This includes differences
  in the two host CPUs and their memory systems.

None of these gives a percentage for an entire macOS session. Use the
[Mac application workload](../apple/README.md) on both Macs for that application.

## Reference

On an Apple silicon Mac with the command line tools, Python 3, make and
sqlite3, run from the repository root.

```sh
python3 src/bench/translation/reference.py
```

The Apple Silicon reference workflow runs this on a hosted arm64 machine and
separately checks an Xcode build, edit, launch and document round trip.
The runner is virtualized. Check the reported CPU and OS on each run.
On Linux x86-64 with AVX2 and FMA use `--intel` for a control with equivalent
loops in a different ISA. Use identical CPU affinity for all local comparisons.

Each probe checks all answers. The ARM probe also checks the length and
fingerprint of the instructions between `mb_integer` and `mb_end`. For each
of the six loops discard iteration zero, take the median of the next seven,
then the median across runs. Divide reference time by translated time for
relative throughput. Results above 100% are possible. The memory tests
depend on the working set and cache sizes. The build, edit and SQLite
comparisons also include differences in toolchains, process launch and OS.

## Disposable ARM guest

Use the pinned [guest images](../desktop/guest.md) and a Reims directory
with Rootstock. Set `Q` to its `qemu` subdirectory and `IMAGES` to an image
directory. Use the GKI set above four vCPUs. The host needs Python 3,
GNU cpio, Clang and LLD with aarch64 Linux support. Check the
[host requirements](../../../docs/desktop.md) before running.

```sh
python3 src/bench/translation/atlas.py "$Q" "$IMAGES" --cpus 3 --pairs 3 > runs.jsonl
```

Each pair starts with a new translation store, then reboots a new guest
with that store. The guest has no network, persistent OS disk or connection
to the desktop. Both starts build Lua 5.4.8, change a line and check that
only one source file is recompiled, run six checked loops, run the same
SQLite workload in two fresh processes with separate in-memory databases,
rebuild from clean objects and run the CPU probe. Rebuilding in the same
boot can reuse both code and guest filesystem caches. Workload wall times
include the serial round trip. The Lua loop timings use process CPU time.

## Counters

Build an instrumented monitor in a separate checkout of the matching
[Rootstock revision](https://github.com/steelbrain/rootstock/tree/546ff12e0490e280afc7d0c0d9ad12c52d6ae7a0).
Use its pinned Rust toolchain. In that checkout run

```sh
cargo build --locked --profile dist -p monitor --target x86_64-unknown-none --features counts
cargo run --locked -p run-vm --example flat -- target/x86_64-unknown-none/dist/monitor "$PWD/counts.bin"
cargo xtask speed
cargo xtask speed --cost
```

Set `RS` to that checkout. Back in MacBox use a new log directory.

```sh
python3 src/bench/translation/atlas.py "$Q" "$IMAGES" --cpus 6 --pairs 3 \
  --counts "$RS/counts.bin" --counts-dir profiles > checked.jsonl
log=$PWD/profiles/0-cold-build.log
(cd "$RS" && cargo xtask budget "$log")
```

The Linux guest executes the monitor's reset and report instructions around
each stage. The markers are built on the host to avoid warming the guest
compiler. The budget uses active time summed over vCPUs, excluding sleep and
watching for work. Translation is a subset of the monitor total. The two
translated-code rows include execution in user and kernel mode. The monitor
also handles links, cache management, exceptions and cross-CPU work.
Small rows can be grouped in the budget. Use the raw time and event counts
for those. Check the estimated counting overhead. Use uninstrumented runs
for timing comparisons. Never install this monitor over a live one.

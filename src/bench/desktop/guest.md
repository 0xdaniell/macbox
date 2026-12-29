# CPU workloads in disposable Linux guests

Run the same Lua 5.4.8 build, source edit, execution and SQLite integrity
check on x86 KVM, ARM TCG or ARM Rootstock. These guests run from RAM without
network access. Their results measure CPU translation and startup with Linux.
Use [the Mac workload](../apple/README.md) for Xcode and Metal.

## Build and run

Use x86-64 Linux with KVM, Python 3.12+, Bash, GNU coreutils, curl, tar, cpio,
awk, find and pigz. Set `MACBOX_REIMS_DIR` to a [Rootstock-capable Reims
build](reims-source.md) and `TMPDIR` to an executable volume with a few GiB
free. Run as a regular user from the repository root.

```bash
bench=src/bench/desktop
qemu="${MACBOX_REIMS_DIR:?}/qemu"
images=$(mktemp -d "${TMPDIR:?}/macbox-cpu.XXXXXXXX")
"$bench/guest-images.sh" "$images/alpine"
python3 "$bench/guest-gki.py" "$images/alpine" "$images/gki"
runner=(python3 "$bench/guest.py" "$qemu/bin/qemu-system-aarch64"
        "$qemu/share/qemu/rootstock.bin" "$qemu/bin/qemu-system-x86_64")
"${runner[@]}" "$images/gki" --pairs 1 --cpus 4 --modes cold
```

The second image set is optional. Use `"$images/alpine"` in the final command
to run the original guest. The [Alpine builder](guest-images.sh) pins each
download by SHA-256, names the four package versions and checks the signed
package inventory for both architectures. An upstream package change can
stop a fresh build. Retain the images for repeat trials.

Try `--modes cold warm` to boot twice with a shared translation store in each
pair. Omitting `--modes` adds KVM and TCG and alternates their positions in
successive pairs. The store starts empty for each pair. The host page cache
can stay warm. To test higher CPU counts use the GKI directory and increase
`--cpus` within your host budget. Check that `online_cpus` matches each request.

## Why a second ARM kernel?

The [Alpine 3.25.1 Pi configuration](https://dl-cdn.alpinelinux.org/alpine/v3.25/releases/aarch64/netboot-3.25.1/config-6.18.68-0-rpi)
caps online CPUs at four. Its [virt sibling](https://dl-cdn.alpinelinux.org/alpine/v3.25/releases/aarch64/netboot-3.25.1/config-7.3.9-0-virt)
uses 48-bit virtual addresses, which Rootstock beta 2 rejected on Atlas with
a 47-bit limit. The [prebuilt Google Generic Kernel Image](https://android.googlesource.com/kernel/prebuilts/6.12/arm64/+/2f9157ee30383c0296faadbc601121d4f8e53222/)
has 39-bit addressing and a configured ceiling of 32 CPUs. This ceiling
doesn't establish host capacity or speed. Hold the kernel fixed within a
scaling experiment.

[guest-gki.py](guest-gki.py) verifies both SHA-256 digests below. To use
an offline copy, add `--kernel-gz /path/to/kernel-6.12-gz` to its invocation.
The gzip file is the decoded binary from Google's base64 response.

```text
6ed5960524bf51889ad923e9fe5aad7f69be76c5bdcd5fb8b89ef963f45462c8  kernel-6.12-gz
d837db4f294002539fc20796d58a089803b28207d802d3ffc65651a38a69001d  vmlinuz-gki
```

The GKI disables devtmpfs and includes `console=ttynull`. The builder appends
a [second initramfs archive](https://docs.kernel.org/driver-api/early-userspace/buffer-format.html)
to a copy of the ARM image. The guest gets static devices and an interactive
shell connected to the PL011 serial port. The x86 kernel and image are links
to the original directory. Keep that directory in place. The builder never
installs a host kernel, creates host devices or changes the bootloader.

## Read the JSON

- `kernel_image` and `guest_kernel` record the selected file and guest release.
  The runner stops if the Linux guest reports fewer or more CPUs than requested.
- `boot_ms` includes shell setup. Stage timers use a host monotonic clock through
  confirmed command completion on the serial console. `wall_ms` ends after the
  SQL check, before sampling process PSS or shutting down.
- `guest_build_ms` uses the guest's uptime clock around the build and version
  check. `build_cpu_ms` and `cpu_ms` count host CPU time across QEMU threads,
  for the build and whole workload respectively. Dividing `build_cpu_ms` by
  `build_ms` estimates mean host cores occupied during compilation.
- `vcpu_retries` counts allocation retry messages before the shell prompt
  on Rootstock. `store_on_open` reports the monitor's view of the translation
  store. `store_mib` samples allocated blocks after shutdown. Delayed block
  accounting can understate that value.

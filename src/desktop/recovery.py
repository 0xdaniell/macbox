"""One unattended boot attempt, serialized with every interactive install and start."""
import hashlib
import math
import os
from pathlib import Path
import re
import shutil
import time
import tomllib

import main
from verify import verify

SHA256 = "92b0957141a4685d6beed7c9b8c58b2384ca18c28c3bac627b0aa9e0c45845e8"
GIB = 1 << 30


class Hold(ValueError):
    def __init__(self, stage, message, *, retry=False):
        super().__init__(message)
        self.stage = stage
        self.retry = retry


def progress(home, stage):
    tmp = home / "stage.tmp"
    tmp.write_text(stage + "\n")
    tmp.chmod(0o600)
    tmp.replace(home / "stage")
    print(f"MacBox recovery: {stage}", flush=True)


def kernel_ready():
    info = main.kernel_info()
    base = info["kernel_base"]
    if not base or tuple(map(int, base.split("."))) < (7, 3, 9) or "-rc" in info["kernel"]:
        raise Hold("kernel", f"Running Linux base {base}. Unattended startup requires stable Linux 7.3.9+.")
    main.check_kernel()


def storage_budget(home, config):
    """Bytes writable before either filesystem or physical pool hits its guard."""
    volume = Path(config["volume"])
    if not volume.is_mount() or not home.is_relative_to(volume.resolve()):
        raise Hold("storage", "Expected desktop volume is not mounted")
    data = home / "data"
    for path in (home, data, data / "vms"):
        if path.is_symlink() or (path.exists() and path.stat().st_dev != volume.stat().st_dev):
            raise Hold("storage", "Unexpected VM storage path or volume")
    usage = shutil.disk_usage(volume)
    budget = usage.free - math.ceil(usage.total / 10)
    # A dedicated thick volume may omit this. Atlas's thin NVMe pool must
    # account for the independent physical threshold in the root health report.
    if "pool_report" in config:
        report = Path(config["pool_report"])
        try:
            age = time.time() - report.stat().st_mtime
            if not 0 <= age <= 1200 or report.stat().st_mtime < time.time() - float(
                    Path("/proc/uptime").read_text().split()[0]):
                raise ValueError("No fresh physical pool reading from this boot")
            fields = dict(line.split(": ", 1) for line in report.read_text().splitlines() if ": " in line)
            size = fields["physical_size"]
            if not re.fullmatch(r"[0-9]+(?:\.[0-9]+)?g", size):
                raise ValueError("Expected a pool size in GiB")
            used = float(fields["physical_used_percent"])
            if not 0 <= used <= 100 or float(size[:-1]) <= 0:
                raise ValueError("Invalid pool usage")
            budget = min(budget, int(float(size[:-1]) * (90 - used) / 100 * GIB))
        except (OSError, KeyError, ValueError) as exc:
            raise Hold("storage", str(exc), retry=True) from exc
    return budget


def restore_budget():
    # The installer is already on disk. Leave 4 GiB for first boot and the
    # translation store in addition to the 10% volume/pool guard.
    return 4 * GIB + main.IPSW_BYTES + main.IPSW_BYTES // 4 + (64 << 20)


def capacity(home, config, vm):
    required = restore_budget() if vm is None else 4 * GIB
    budget = storage_budget(home, config)
    if budget < required:
        raise Hold("storage", f"Need {required / GIB:.2f} GiB before the 90% limit, "
                   f"have {budget / GIB:.2f} GiB", retry=True)
    available = main.free_memory()
    if vm:
        root = Path(vm["dir"]).resolve()
        if root != home / "data/vms" / main.VM:
            raise Hold("failed", "Unexpected registered VM directory")
        settings = tomllib.loads((root / "vm.toml").read_text())
        memory = math.ceil(settings["memory_mib"] / 1024)
    else:
        memory = int(main.resources(available, len(os.sched_getaffinity(0)))["memory"][:-1])
    if available < memory + 4 + 1:
        raise Hold("memory", f"Need {memory + 5} GiB available, have {available} GiB", retry=True)


def restore_image(home):
    path = home / "data/installers" / main.IPSW
    if not path.is_file() or path.stat().st_size != main.IPSW_BYTES:
        raise Hold("failed", "Cached installer is missing or incomplete")
    with path.open("rb") as image:
        if hashlib.file_digest(image, "sha256").hexdigest() != SHA256:
            raise Hold("failed", "Cached installer SHA-256 mismatch")
    return str(path.resolve())


def boot(ctl, home, release, env, *, existing_only=False):
    config = tomllib.loads((home / "recovery.toml").read_text())
    kernel_ready()
    vm = main.lookup(ctl)
    if existing_only:
        if not vm or Path(vm["dir"]).resolve() != home / "data/vms" / main.VM:
            raise Hold("failed", "No registered desktop here. Only recovery can restore it.")
        if (home / "restore.started").exists():
            raise Hold("failed", "Inspect the previous restore before continuing")
    if vm and vm["state"] == "running":
        if not main.check_path(home).is_socket():
            raise Hold("failed", "Running VM has no display socket")
        return
    if vm and vm["state"] == "suspended":
        raise Hold("suspended", "Preserving suspended VM")
    if vm and vm["state"] != "stopped":
        raise Hold("failed", f"Unexpected VM state {vm['state']}")
    marker = home / "restore.started"
    if marker.exists() or (not vm and (home / "data/vms" / main.VM).exists()):
        raise Hold("failed", "Inspect the previous restore before continuing")
    if config.get("authorized") is not True:
        raise Hold("rights", "Unattended startup requires authorization for this host")
    capacity(home, config, vm)
    progress(home, "checking")
    report = verify(release, env, main.MACOS)
    if not report["rootstock_integrated"] or not report["doctor_passed"]:
        raise Hold("failed", f"Reims verification failed: {report}")
    # Never request a download, accept terms or substitute a different release.
    image = None if vm else restore_image(home)
    capacity(home, config, vm)
    video = None
    if config.get("video") is True:
        import video
        video.check(home, 0)
        for key in ("DISPLAY", "XAUTHORITY", "WAYLAND_DISPLAY", "WAYLAND_SOCKET", "SWAYSOCK"):
            env.pop(key, None)

    def guarded(action, *args, **kwargs):
        if action == "create":
            if vm or not image:
                raise Hold("failed", "VM registry changed during checks")
            marker.touch(exist_ok=False)
            progress(home, "restoring")
            ctl(action, *args, **kwargs)
            marker.unlink()
            return
        if action == "start":
            progress(home, "starting")
        return ctl(action, *args, **kwargs)

    main.start(guarded, home, main.check_path(home), video=video, translator_gib=4,
               ipsw=image or main.MACOS, expected=vm)
    running = main.lookup(ctl)
    if not running or running["state"] != "running" or not running.get("pid"):
        raise Hold("failed", "Reims did not report a running guest after startup")
    (home / "managed").write_text(identity(running))


def identity(vm):
    pid = int(vm["pid"])
    started = Path(f"/proc/{pid}/stat").read_text().rsplit(")", 1)[1].split()[19]
    return f"{Path('/proc/sys/kernel/random/boot_id').read_text().strip()} {pid} {started}"


def stop_owned(ctl, home):
    """Request a normal shutdown only for the VM started by this service."""
    marker = home / "managed"
    if not marker.exists():
        return
    vm = main.lookup(ctl)
    if vm and vm["state"] == "running" and marker.read_text() == identity(vm):
        ctl("stop", main.VM, "--timeout", "0")
    marker.unlink()


def run(ctl, home, release, env, *, existing_only=False):
    try:
        boot(ctl, home, release, env, existing_only=existing_only)
    except Hold as error:
        progress(home, error.stage)
        print(error, flush=True)
        # Only retry checks that failed before creating or starting a guest.
        raise SystemExit(75 if error.retry else 78) from None
    except Exception:
        progress(home, "failed")
        raise
    progress(home, "ready")

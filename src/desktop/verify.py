"""Cross-check a complete x86-64 Reims distribution without starting a VM."""
import platform
import re
import subprocess


def verify(release, env, macos):
    if platform.machine() != "x86_64":
        raise ValueError("Rootstock verification requires an x86-64 host. Use doctor for ARM64 KVM.")
    ctl = release / "bin/reims-ctl"
    qemu = release / "qemu/bin/qemu-system-aarch64"

    def run(*args):
        return subprocess.run(args, stdin=subprocess.DEVNULL, env=env, text=True,
                              capture_output=True, timeout=60)

    def output(*args):
        result = run(*args)
        if result.returncode:
            raise ValueError(f"{args[0]}: {result.stderr.strip() or result.stdout.strip()}")
        return result.stdout.strip()

    doctor = run(ctl, "doctor")
    lines = doctor.stdout.splitlines()
    failures = [s for s in lines if s.startswith("FAIL ")]
    selection = next((s for s in lines if re.match(r"ok\s+accelerator:", s)), "")
    # An in-place reims-ctl update may select qemu-<version> over qemu/.
    selected = next((s.partition(": ")[2].split(" (QEMU ", 1)[0] for s in lines
                     if re.match(r"ok\s+qemu for vmapple-arm64 VMs:", s)), "")
    checks = dict(
        selected_qemu=selected == str(qemu),
        vmapple="vmapple" in output(qemu, "-machine", "help").split(),
        graphics='"reims-graphics-pci"' in output(qemu, "-device", "help"),
        guest_drivers=any(re.match(r"ok\s+arm64 bundle:", s) for s in lines),
        accelerator="rootstock" in output(qemu, "-accel", "help").split(),
        monitor=(release / "qemu/share/qemu/rootstock.bin").is_file(),
        selected_by_ctl="for arm64 VMs: Rootstock" in selection,
    )
    notes = {}
    if checks["accelerator"]:
        for key, query in (("abi", "abi"), ("macos", macos)):
            result = run(qemu, "-machine", "none", "-nodefaults", "-display", "none",
                         "-accel", f"rootstock,check={query}")
            checks[key] = result.returncode == 0
            notes[key] = (result.stdout or result.stderr).strip()
        checks["persistent_cache"] = "store=<string>" in output(qemu, "-object", "rootstock-accel,help")
    return dict(version=output(ctl, "--version"), macos=macos, selected_qemu=selected,
                selection=selection, checks=checks, notes=notes, rootstock_integrated=all(checks.values()),
                doctor_passed=doctor.returncode == 0 and not failures,
                doctor_failures=failures or ([doctor.stderr.strip()] if doctor.returncode else []))

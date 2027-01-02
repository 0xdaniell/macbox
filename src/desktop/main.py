"""A macOS 27 desktop on Linux, for people and their agents."""
import argparse
import fcntl
import json
import os
from pathlib import Path
import platform
import re
import subprocess
import sys
import tarfile

import install

MACOS = "27.3.1"
# Pinned alongside Reims crates/reims-restore/src/releases.rs.
IPSW = f"UniversalMac_{MACOS}_26C91_Restore.ipsw"
IPSW_BYTES = 25_731_481_818
VM = "macbox27"
NOTICE = ("Apple restricts macOS virtualization to qualifying Apple hardware. "
          "Review https://www.apple.com/legal/sla/docs/macOS27.pdf before installation.")
ACTIONS = ("screenshot", "click", "move", "scroll", "drag", "key", "type", "find", "wait",
           "record", "send", "receive", "logs", "suspend", "show")
COMMANDS = ("setup", "up", "video", "plan", "install", "verify", "doctor", "start", "web", "portal",
            "recover", "release", "wake", "on", "type-password", "password", "status", "stats", "stop", "mcp", *ACTIONS)


def free_memory():
    for line in Path("/proc/meminfo").read_text().splitlines():
        if line.startswith("MemAvailable:"):
            return int(line.split()[1]) >> 20
    raise ValueError("Cannot determine available RAM from /proc/meminfo")


def resources(available, cores):
    # Reims cannot enlarge an ARM guest disk after restore. A larger sparse disk is
    # useful for Xcode without allocating all that space up front.
    disk = os.getenv("MACBOX_DESKTOP_DISK_GIB", "64")
    if not disk.isdecimal() or not 32 <= int(disk) <= 2840:
        raise ValueError("MACBOX_DESKTOP_DISK_GIB must be 32–2840")
    lean = available < 16 or cores <= 6
    return {"cpus": min(max(1, cores - 1), 4 if lean else 6),
            "memory": "6G" if lean else "8G", "resolution": "1280x800" if lean else "1600x900",
            "disk-size": f"{int(disk)}G", "ssh-port": "0", "audio": "false"}


def check_host():
    if platform.system() != "Linux" or platform.machine() not in install.ARCHIVES:
        raise ValueError("Requires Linux on x86-64 or ARM64")
    if sys.version_info < (3, 12):
        raise ValueError("Requires Python 3.12 or later")


def check_kernel():
    version = platform.release()
    match = re.match(r"(\d+)\.(\d+)", version)
    if not match or tuple(map(int, match.groups())) < (7, 2):
        raise ValueError(f"Linux {version} cannot use this Reims GPU. Linux 7.2+ required "
                         "(udmabuf memory corruption risk). Use 7.3.9+ under swap pressure.")


def kernel_info():
    # Ubuntu's uname release encodes the ABI. Its last component is not the
    # upstream patch level. Only the running kernel is relevant to the guard.
    release = platform.release()
    signature = Path("/proc/version_signature")
    try:
        fields = signature.read_text().split()
    except OSError:
        fields = []
    version = fields[-1] if len(fields) == 3 and fields[0] == "Ubuntu" else release
    match = re.match(r"(\d+)\.(\d+)\.(\d+)", version)
    base = match[0] if match else None
    usage = {line.split(":")[0]: int(line.split()[1]) for line in Path("/proc/meminfo").read_text().splitlines()
             if line.startswith(("SwapTotal:", "SwapFree:"))}
    swapped = (usage["SwapTotal"] - usage["SwapFree"]) >> 10
    note = None
    if swapped and (not match or tuple(map(int, match.groups())) < (7, 3, 9)):
        note = ("Swap is in use. Prefer Linux 7.3.9+ or verify a vendor backport of "
                "mm/vmscan fix 5cac0245ebe6 before running a desktop.")
    return dict(kernel=release, kernel_base=base, minimum_kernel="7.2", recommended_kernel="7.3.9+",
                swap_used_mib=swapped, kernel_advice=note)


def storage(home):
    """Follow a separate installer cache. Never treat thin provisioning as a guarantee."""
    import shutil

    def volume(path):
        return next(p for p in [path, *path.parents] if p.exists())

    machines = volume(home / "data/vms")
    directory = home / "data/installers"
    cache = volume(directory)
    image = directory / IPSW
    # Match reims-ctl restore::space_needed. Reims checks the exact size later.
    restore = IPSW_BYTES + IPSW_BYTES // 4 + (64 << 20)
    return dict(filesystem_free_gib=shutil.disk_usage(machines).free >> 30,
                installer_directory=str(directory.resolve()),
                installer_free_gib=shutil.disk_usage(cache).free >> 30,
                shared_filesystem=cache.stat().st_dev == machines.stat().st_dev,
                installer_expected_bytes=IPSW_BYTES,
                installer_size_matches=image.is_file() and image.stat().st_size == IPSW_BYTES,
                restore_estimate_gib=round(restore / (1 << 30), 2))


def prerequisites(home):
    """Read-only hints before installing the large tool bundle or a guest."""
    import ctypes
    import shutil
    missing = []
    libraries = ["libslirp.so.0", "libfdt.so.1", "libvulkan.so.1"]
    if platform.machine() == "x86_64":
        libraries.append("libspice-server.so.1")
        if not os.getenv("MACBOX_REIMS_DIR"):
            libraries.extend(["libpulse.so.0", "libpipewire-0.3.so.0", "libasound.so.2", "libgtk-3.so.0"])
    for soname in libraries:
        try:
            ctypes.CDLL(soname)
        except OSError:
            missing.append(soname)
    nodes = ("/dev/kvm", "/dev/udmabuf", os.getenv("MACBOX_RENDER_NODE", "/dev/dri/renderD128"))
    return dict(**kernel_info(),
                devices={node: os.access(node, os.R_OK | os.W_OK) for node in nodes},
                missing_libraries=missing, **storage(home),
                missing_video_tools=[x for x in ("sway", "selkies") if not shutil.which(x)])


def check_path(home):
    path = home / "display.sock"
    # Leave room for the VM's longer QMP and monitor socket names too.
    if len(bytes(home / "data/vms" / VM / "qmp.sock")) > 107 or any(c in str(path) for c in ",\\\n\r'\""):
        raise ValueError("Choose a shorter MACBOX_DESKTOP_HOME without commas, quotes or backslashes")
    return path


def private_dir(home):
    home.mkdir(mode=0o700, parents=True, exist_ok=True)
    info = home.stat()
    if info.st_uid != os.getuid() or info.st_mode & 0o077:
        raise ValueError(f"Choose a private directory (mode 700) for MACBOX_DESKTOP_HOME: {home}")


def environment(home):
    env = dict(os.environ, REIMS_CTL_CONFIG_DIR=str(home / "config"),
               REIMS_CTL_DATA_DIR=str(home / "data"), XDG_CACHE_HOME=str(home / "cache"))
    # These override even a complete unpacked distribution, invalidating the probe.
    for name in ("REIMS_CTL_QEMU", "REIMS_CTL_UTIL"):
        env.pop(name, None)
    return env


def engine(release, *, required=False):
    if platform.machine() == "aarch64":
        return "ARM64 KVM (requires a compatible host CPU)"
    binary = release / "qemu/bin/qemu-system-aarch64"
    result = subprocess.run([binary, "-accel", "help"], capture_output=True, text=True, timeout=60)
    if result.returncode:
        if required:
            raise ValueError(f"Cannot run {binary}: {result.stderr.strip() or result.stdout.strip()}")
        return f"unavailable ({result.stderr.strip()})"
    if "rootstock" not in result.stdout.split():
        return "TCG (this QEMU has no Rootstock)"
    probe = subprocess.run([binary, "-machine", "none", "-nodefaults", "-display", "none",
                            "-accel", f"rootstock,check={MACOS}"], capture_output=True, text=True, timeout=60)
    return ("Rootstock candidate" if probe.returncode == 0 else "TCG fallback") + " — " + (
        probe.stdout.strip() or probe.stderr.strip())


def translator_memory(cpu):
    # Reims engine::beside_ram_mib. This is a planning allowance, not resident usage.
    if platform.machine() == "aarch64":
        return 0
    return 4 if cpu.startswith("Rootstock") else 1


def configure(ctl, path, config):
    # Persist across the automatic first-boot reset and starts from an MCP client.
    import shlex
    import tomllib
    settings = tomllib.loads(config.read_text())
    vnc = f"unix:{path},display=gfx,connections=1"
    extra = settings.get("extra_args", [])
    if extra == ["-vnc", vnc] and settings.get("extra_env", {}).get("REIMS_VGPU_WINDOW") == "0":
        return
    if extra and extra != ["-vnc", vnc]:
        raise ValueError(f"Conflicting QEMU arguments in {config}. Refusing to overwrite them.")
    ctl("set", VM, "--env", "REIMS_VGPU_WINDOW=0", "--extra-args",
        "-vnc " + shlex.quote(vnc))


def lookup(ctl):
    vms = json.loads(ctl("list", "--json", capture=True))
    return next((entry for entry in vms if entry["name"] == VM), None)


def start(ctl, home, path, *, video=None, translator_gib=0, ipsw=MACOS, expected=None):
    vm = lookup(ctl)
    if expected and (not vm or vm["state"] != "stopped" or vm["dir"] != expected["dir"]):
        raise ValueError("VM registry changed during checks")
    if vm and vm["state"] == "running":
        if not path.is_socket():
            raise ValueError("VM running without its browser socket. Check 'macbox show'.")
        return
    if vm and vm["state"] not in ("stopped", "suspended"):
        raise ValueError(f"VM is {vm['state']}. Check 'macbox show'.")
    check_kernel()
    if vm is None:
        print(NOTICE, flush=True)
        available = free_memory()
        options = resources(available, len(os.sched_getaffinity(0)))
        if available < int(options["memory"][:-1]) + translator_gib + 1:
            raise ValueError("Too little available RAM for the VM, CPU translator and host. Free memory first.")
        ctl("doctor")
        args = [part for key, value in options.items() for part in ("--" + key, str(value))]
        ctl("create", VM, "--ipsw", ipsw, *args)
        vm = lookup(ctl)
        if not vm:
            raise ValueError("Restore returned without registering the VM")
    if vm["state"] == "stopped":
        directory = Path(vm["dir"]).resolve()
        if not directory.is_relative_to(home / "data"):
            raise ValueError("Refusing to configure a VM outside this desktop's data directory")
        configure(ctl, path, directory / "vm.toml")
    if video:
        video.launch(home, vm, lambda *args: ctl("start", VM, *args), lambda: lookup(ctl))
    else:
        ctl("start", VM, "--headless")
    if not path.is_socket():
        raise ValueError("Display socket missing after start. Check 'macbox logs'.")


def main():
    parser = argparse.ArgumentParser(prog="macbox", description=__doc__,
                                     epilog="Start with setup. "
                                     "Agent actions take reims-ctl arguments without a VM name. " + NOTICE)
    parser.add_argument("command", nargs="?", default="up", choices=COMMANDS)
    parser.add_argument("args", nargs=argparse.REMAINDER)
    args = parser.parse_args()
    cmd = args.command
    if cmd == "release" and not any(
        row.endswith("/macbox-recovery.service") for row in Path("/proc/self/cgroup").read_text().splitlines()
    ):
        parser.error("release is the recovery service shutdown hook. Use plan for installed versions.")
    if cmd == "stats":
        if args.args and (len(args.args) != 1 or not args.args[0].isdigit() or not 1 <= int(args.args[0]) <= 3600):
            parser.error("stats takes a duration of 1 to 3600 seconds (default 5)")
    elif args.args and cmd not in ("setup", *ACTIONS):
        parser.error(f"{cmd} takes no arguments")
    check_host()
    os.umask(0o077)
    default = Path(os.getenv("XDG_DATA_HOME", Path.home() / ".local/share")) / "macbox/desktop"
    home = Path(os.getenv("MACBOX_DESKTOP_HOME", default)).expanduser().resolve()
    path = check_path(home)
    if cmd == "setup":
        import onboard
        return onboard.run(home, args.args)
    external = os.getenv("MACBOX_REIMS_DIR")
    tools = install.tools_dir(home, external)
    release = Path(external or tools).resolve()
    binary = release / "bin/reims-ctl"
    if cmd == "plan":
        available = free_memory()
        options = resources(available, len(os.sched_getaffinity(0)))
        cpu = engine(release) if binary.exists() else "check after install"
        managed = {}
        if (home / "recovery.toml").exists():
            import recovery
            import tomllib
            config = tomllib.loads((home / "recovery.toml").read_text())
            try:
                headroom = recovery.storage_budget(home, config)
                managed["writable_before_limit_gib"] = round(headroom / recovery.GIB, 2)
            except recovery.Hold as error:
                managed["storage_hold"] = str(error)
            managed["initial_restore_budget_gib"] = round(recovery.restore_budget() / recovery.GIB, 2)
            managed["recovery_minimum_kernel"] = "7.3.9"
        print(json.dumps(dict(macos=MACOS, profile="vmapple-arm64",
                              host=platform.machine(), directory=str(home), available_ram_gib=available,
                              **prerequisites(home), **managed,
                              create=options,
                              translated_by=cpu, reims=str(release),
                              translator_reserve_gib=translator_memory(cpu),
                              notice=NOTICE), indent=2))
        if managed:
            recovery.kernel_ready()
        else:
            check_kernel()
        return
    if cmd == "verify":
        from verify import verify
        report = verify(release, environment(home), MACOS)
        print(json.dumps(report, indent=2))
        if not report["rootstock_integrated"] or not report["doctor_passed"]:
            sys.exit(1)
        return
    if cmd in ("up", "start", "video", "mcp", "on", "wake"):
        # The upstream MCP server can start and resume VMs without going through start().
        check_kernel()
        if (home / "recovery.toml").exists():
            import recovery
            recovery.kernel_ready()
        if advice := kernel_info()["kernel_advice"]:
            print(f"macbox: {advice}", file=sys.stderr)
    if cmd in ("up", "video", "web", "portal"):
        port = int(os.getenv("MACBOX_DESKTOP_PORT", "6082"))
        if not 1024 <= port <= 65535:
            raise ValueError("MACBOX_DESKTOP_PORT must be 1024–65535")
    video = None
    if cmd == "video":
        import video
        video.check(home, port)
    private_dir(home)
    env = environment(home)
    if video:
        # The private socket is passed only to QEMU. Do not let it inherit a second display.
        for name in ("DISPLAY", "XAUTHORITY", "WAYLAND_DISPLAY", "WAYLAND_SOCKET", "SWAYSOCK"):
            env.pop(name, None)

    def ctl(*arguments, capture=False):
        return subprocess.run([binary, *arguments], env=env, text=True,
                              stdin=subprocess.DEVNULL if arguments[0] == "doctor" else None,
                              stdout=subprocess.PIPE if capture else None, check=True).stdout

    if cmd == "password":
        import agent
        return agent.show_password(home)
    if cmd == "type-password":
        import agent
        return agent.type_password(home, binary, env)
    if cmd == "on":
        import agent
        print(agent.power_on(ctl, home, env))
        return
    if cmd in ("up", "start", "install", "video", "recover", "release", "wake"):
        with (home / ".lock").open("a") as lock:
            try:
                fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError:
                raise ValueError("Another install or start is still in progress") from None
            if external and not binary.is_file():
                raise ValueError(f"Missing reims-ctl in {release}/bin")
            if cmd in ("recover", "release", "wake"):
                import recovery
                if cmd != "release":
                    recovery.run(ctl, home, release, env, existing_only=cmd == "wake")
                else:
                    recovery.stop_owned(ctl, home)
                return
            if cmd != "install" and (home / "recovery.toml").exists():
                # An interactive start must not bypass a hold, recreate a
                # partial restore or fetch a different installer.
                vm = lookup(ctl)
                if not vm or vm["state"] != "running":
                    raise ValueError("Managed desktop is offline. Check macbox-recovery.service and the stage file.")
            tools = install.install(home, external)
            if not external:
                release = tools.resolve()
                binary = release / "bin/reims-ctl"
            ctl("--version")
            cpu = engine(release, required=True)
            print("ARM64 engine:", cpu, flush=True)
            if cmd == "install":
                return
            start(ctl, home, path, video=video, translator_gib=translator_memory(cpu))
            if cmd == "start":
                return
    if cmd in ("web", "up", "video", "portal"):
        if cmd != "portal" and not path.is_socket():
            raise ValueError("No display socket. Run 'macbox start' first.")
        if video:
            video.serve(home, lookup(ctl), port)
            return
        import asyncio
        install.validate(tools, web_only=True)
        sys.path.insert(0, str(tools / "websockets.whl"))
        import browser
        if cmd != "portal":
            print("Open this private link. Ctrl-C closes access and leaves the VM running.", flush=True)
        if cmd == "portal" and os.getenv("MACBOX_SERVE_VIDEO") == "1":
            from portal_video import PortalVideo
            video = PortalVideo(home, lambda: lookup(ctl))
        asyncio.run(browser.run(path, tools / "novnc", port, portal=cmd == "portal", video=video))
        return
    if not binary.is_file():
        raise ValueError("Run 'macbox install' first")
    if cmd == "doctor":
        print("ARM64 engine:", engine(release), flush=True)
        ctl("doctor")
        check_kernel()
    elif cmd == "status":
        print(ctl("list", "--json", capture=True), end="")
    elif cmd == "stats":
        import stats
        print(json.dumps(stats.sample(lookup(ctl), int(args.args[0]) if args.args else 5)))
    elif cmd == "mcp":
        if (home / "recovery.toml").exists():
            raise ValueError("Use the macbox27 command for a managed desktop")
        os.execve(binary, [str(binary), "mcp-server", VM], env)
    elif cmd == "stop":
        ctl("stop", VM, "--timeout", "0")
    else:
        os.execve(binary, [str(binary), cmd, VM, *args.args], env)


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        pass
    except subprocess.CalledProcessError as error:
        sys.exit(error.returncode)
    except (OSError, ValueError, tarfile.TarError, subprocess.TimeoutExpired) as error:
        sys.exit(f"macbox: {error}")

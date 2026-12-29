"""The macOS 27 desktop, kept separate from MacBox's Intel VM."""
import argparse
import asyncio
import fcntl
import json
import os
from pathlib import Path
import platform
import re
import shlex
import subprocess
import sys
import tarfile

import install

MACOS = "27.3.1"
VM = "macbox27"
NOTICE = ("Apple restricts macOS virtualization to qualifying Apple hardware. "
          "Review https://www.apple.com/legal/sla/docs/macOS27.pdf before installation.")
ACTIONS = ("screenshot", "click", "move", "scroll", "drag", "key", "type", "find", "wait",
           "record", "send", "receive", "logs", "suspend", "show")
COMMANDS = ("up", "plan", "install", "doctor", "start", "web", "status", "stats", "stop", "mcp", *ACTIONS)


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
                         "(udmabuf memory corruption risk). No macOS download started.")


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
    return dict(os.environ, REIMS_CTL_CONFIG_DIR=str(home / "config"),
                REIMS_CTL_DATA_DIR=str(home / "data"), XDG_CACHE_HOME=str(home / "cache"))


def engine(release):
    if platform.machine() == "aarch64":
        return "ARM64 KVM (requires a compatible host CPU)"
    binary = release / "qemu/bin/qemu-system-aarch64"
    result = subprocess.run([binary, "-accel", "help"], capture_output=True, text=True, timeout=10)
    if result.returncode:
        return f"unavailable ({result.stderr.strip()})"
    if "rootstock" not in result.stdout.split():
        return "TCG (this QEMU has no Rootstock)"
    probe = subprocess.run([binary, "-machine", "none", "-nodefaults", "-display", "none",
                            "-accel", f"rootstock,check={MACOS}"], capture_output=True, text=True, timeout=20)
    return ("Rootstock candidate" if probe.returncode == 0 else "TCG fallback") + " — " + (
        probe.stdout.strip() or probe.stderr.strip())


def configure(ctl, path, config):
    # Persist across the automatic first-boot reset and starts from an MCP client.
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


def start(ctl, home, path):
    vm = lookup(ctl)
    if vm and vm["state"] == "running":
        if not path.is_socket():
            raise ValueError("VM running without its browser socket. Check 'macbox desktop show'.")
        return
    if vm and vm["state"] not in ("stopped", "suspended"):
        raise ValueError(f"VM is {vm['state']}. Check 'macbox desktop show'.")
    check_kernel()
    if vm is None:
        print(NOTICE, flush=True)
        available = free_memory()
        options = resources(available, len(os.sched_getaffinity(0)))
        if available < int(options["memory"][:-1]) + 1:
            raise ValueError("Too little available RAM for the proposed VM and host. Free memory first.")
        ctl("doctor")
        args = [part for key, value in options.items() for part in ("--" + key, str(value))]
        ctl("create", VM, "--ipsw", MACOS, *args)
        vm = lookup(ctl)
        if not vm:
            raise ValueError("Restore returned without registering the VM")
    if vm["state"] == "stopped":
        directory = Path(vm["dir"]).resolve()
        if not directory.is_relative_to(home / "data"):
            raise ValueError("Refusing to configure a VM outside this desktop's data directory")
        configure(ctl, path, directory / "vm.toml")
    ctl("start", VM, "--headless")
    if not path.is_socket():
        raise ValueError("Display socket missing after start. Check 'macbox desktop logs'.")


def main():
    parser = argparse.ArgumentParser(prog="macbox desktop", description=__doc__,
                                     epilog="Default: up. Use plan first for a read-only check. "
                                     "Agent actions take reims-ctl arguments without a VM name. " + NOTICE)
    parser.add_argument("command", nargs="?", default="up", choices=COMMANDS)
    parser.add_argument("args", nargs=argparse.REMAINDER)
    args = parser.parse_args()
    cmd = args.command
    if cmd == "stats":
        if args.args and (len(args.args) != 1 or not args.args[0].isdigit() or not 1 <= int(args.args[0]) <= 3600):
            parser.error("stats takes a duration of 1 to 3600 seconds (default 5)")
    elif args.args and cmd not in ACTIONS:
        parser.error(f"{cmd} takes no arguments")
    check_host()
    os.umask(0o077)
    default = Path(os.getenv("XDG_DATA_HOME", Path.home() / ".local/share")) / "macbox/desktop"
    home = Path(os.getenv("MACBOX_DESKTOP_HOME", default)).expanduser().resolve()
    path = check_path(home)
    tools = home / install.archive()[1]
    release = Path(os.getenv("MACBOX_REIMS_DIR", tools)).resolve()
    binary = release / "bin/reims-ctl"
    if cmd == "plan":
        available = free_memory()
        options = resources(available, len(os.sched_getaffinity(0)))
        print(json.dumps(dict(macos=MACOS, profile="vmapple-arm64", kernel=platform.release(),
                              host=platform.machine(), directory=str(home), available_ram_gib=available,
                              devices={node: os.access(node, os.R_OK | os.W_OK)
                                       for node in ("/dev/kvm", "/dev/udmabuf")},
                              create=options,
                              translated_by=engine(release) if binary.exists() else "check after install",
                              notice=NOTICE), indent=2))
        check_kernel()
        return
    if cmd in ("up", "start"):
        check_kernel()
    private_dir(home)
    env = environment(home)

    def ctl(*arguments, capture=False):
        return subprocess.run([binary, *arguments], env=env, text=True,
                              stdout=subprocess.PIPE if capture else None, check=True).stdout

    if cmd in ("up", "start", "install"):
        with (home / ".lock").open("a") as lock:
            try:
                fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError:
                raise ValueError("Another install or start is still in progress") from None
            install.install(home)
            ctl("--version")
            print("ARM64 engine:", engine(release), flush=True)
            if cmd == "install":
                return
            start(ctl, home, path)
            if cmd == "start":
                return
    if cmd in ("web", "up"):
        if not path.is_socket():
            raise ValueError("No display socket. Run 'macbox desktop start' first.")
        port = int(os.getenv("MACBOX_DESKTOP_PORT", "6082"))
        if not 1024 <= port <= 65535:
            raise ValueError("MACBOX_DESKTOP_PORT must be 1024–65535")
        install.validate(tools)
        sys.path.insert(0, str(tools / "websockets.whl"))
        import browser
        print("Open this private link. Ctrl-C closes access and leaves the VM running.", flush=True)
        asyncio.run(browser.run(path, tools / "novnc", port))
        return
    if not binary.is_file():
        raise ValueError("Run 'macbox desktop install' first")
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
        os.execve(binary, [str(binary), "mcp-server", VM], env)
    elif cmd == "stop":
        ctl("stop", VM, "--timeout", "0")
    else:
        ctl(cmd, VM, *args.args)


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        pass
    except subprocess.CalledProcessError as error:
        sys.exit(error.returncode)
    except (OSError, ValueError, tarfile.TarError, subprocess.TimeoutExpired) as error:
        sys.exit(f"macbox desktop: {error}")

"""One command from a checkout to a Mac that an agent can operate."""
import argparse
import fcntl
import hashlib
import json
import os
from pathlib import Path
import platform
import re
import secrets
import shutil
import subprocess
import sys
import tempfile

import install
import main
import recovery
from verify import verify

ROOT = Path(__file__).resolve().parents[2]
SHIPPED = ("macbox", "src/desktop")
PACKAGES = {
    "libslirp.so.0": "libslirp0", "libfdt.so.1": "libfdt1", "libvulkan.so.1": "libvulkan1",
    "libspice-server.so.1": "libspice-server1", "libpulse.so.0": "libpulse0",
    "libpipewire-0.3.so.0": "libpipewire-0.3-0t64", "libasound.so.2": "libasound2t64",
    "libgtk-3.so.0": "libgtk-3-0t64",
}
PORTABLE = ("libslirp.so.0", "libfdt.so.1", "libspice-server.so.1")
DEVICES = {
    "/dev/kvm": "turn on virtualization in the BIOS and add this user to the kvm group",
    "/dev/udmabuf": "load the udmabuf module and give this user access to it",
}
SERVE_PORT = 8481
PORTAL_PORT = 6081


def user_home():
    return Path.home()


def units_dir():
    return Path(os.getenv("XDG_CONFIG_HOME", user_home() / ".config")) / "systemd/user"


def mount_of(path):
    return next(p for p in (path, *path.parents) if p.is_mount())


def succeeds(*command):
    try:
        return subprocess.run(command, stdin=subprocess.DEVNULL, capture_output=True, timeout=30).returncode == 0
    except (OSError, subprocess.TimeoutExpired):
        return False


def absent_libraries(home, facts):
    return [name for name in facts["missing_libraries"] if not (home / "lib" / name).is_file()]


def can_unpack():
    return bool(shutil.which("apt-get") and shutil.which("dpkg-deb"))


def private_libraries(home):
    missing = absent_libraries(home, main.prerequisites(home))
    if not missing:
        return
    (home / "lib").mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(dir=home) as work:
        subprocess.run(["apt-get", "download", *(PACKAGES[name] for name in missing)], cwd=work, check=True)
        for package in Path(work).glob("*.deb"):
            subprocess.run(["dpkg-deb", "-x", package, Path(work) / "root"], check=True)
        for name in missing:
            source = next((Path(work) / "root").rglob(name), None)
            if source is None:
                raise ValueError(f"{PACKAGES[name]} has no {name}. Install the library with the system's packages.")
            shutil.copyfile(source, home / "lib" / name)


def checks(home, vm):
    facts = main.prerequisites(home)
    rows = [(platform.machine() == "x86_64", "x86-64 processor", "this setup needs an x86-64 PC")]
    try:
        recovery.kernel_ready()
        kernel = True
    except ValueError:
        kernel = False
    rows.append((kernel, f"Linux {facts['kernel_base'] or facts['kernel']}", "install Linux 7.3.9 or newer and restart"))
    for node, usable in facts["devices"].items():
        rows.append((usable, node, DEVICES.get(
            node, "install the GPU's Mesa driver and add this user to the render group")))
    missing = absent_libraries(home, facts)
    private = can_unpack() and all(name in PORTABLE for name in missing)
    names = " ".join(PACKAGES[name] for name in missing)
    rows.append((not missing or private, "QEMU libraries" + (f", with {names} added privately" if missing else ""),
                 f"sudo apt install {names} (Ubuntu names)"))
    rows.append((succeeds("systemctl", "--user", "show-environment"), "systemd user session",
                 "log in as this user in a normal session, or run loginctl enable-linger"))
    if vm and vm["state"] != "stopped":
        return rows
    available = main.free_memory()
    memory = int(main.resources(available, len(os.sched_getaffinity(0)))["memory"][:-1]) + 5
    rows.append((available >= memory, f"{available} GB of free memory", f"free up {memory} GB"))
    required = 4 * recovery.GIB
    if not vm:
        required = recovery.restore_budget()
        if not facts["installer_size_matches"]:
            required += main.IPSW_BYTES
    try:
        budget = recovery.storage_budget(home, {"volume": str(mount_of(home))})
        room, fix = budget >= required, f"free up {max(0, required - budget) / recovery.GIB:.0f} GB more"
    except recovery.Hold as error:
        budget, room, fix = 0, False, str(error)
    rows.append((room, f"{max(0, budget) >> 30} GB usable on {mount_of(home)} with 10% kept free", fix))
    return rows


def show(rows):
    for passed, name, fix in rows:
        print(f"ok    {name}" if passed else f"FIX   {name}: {fix}", flush=True)
    return all(row[0] for row in rows)


def relink(link, target):
    temporary = link.with_name(link.name + ".new")
    temporary.unlink(missing_ok=True)
    temporary.symlink_to(target)
    temporary.replace(link)


def conflict(home):
    command = user_home() / ".local/bin/macbox27"
    if (command.is_symlink() or command.exists()) and command.resolve() != home / "agent":
        raise ValueError(f"{command} already belongs to the Mac in {command.resolve().parent}. "
                         "Use that Mac, or set MACBOX_DESKTOP_HOME to its directory to update it.")
    for name in ("macbox-portal.service", "macbox-recovery.service"):
        unit = units_dir() / name
        if unit.exists() and f"ExecStart={home}/desktop" not in unit.read_text():
            raise ValueError(f"{unit} belongs to another installation. Leave it in place and check it first.")


def publish(home):
    files = []
    for name in SHIPPED:
        path = ROOT / name
        files.extend(sorted(p for p in path.rglob("*") if p.is_file() and "__pycache__" not in p.parts)
                     if path.is_dir() else [path])
    digest = hashlib.sha256()
    for file in files:
        digest.update(f"{file.relative_to(ROOT)}\0{file.stat().st_mode & 0o100}\0".encode() + file.read_bytes())
    target = home / f"app-{digest.hexdigest()[:12]}"
    if not target.exists():
        with tempfile.TemporaryDirectory(dir=home) as work:
            staged = Path(work) / "app"
            for file in files:
                copy = staged / file.relative_to(ROOT)
                copy.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy(file, copy)
            staged.rename(target)
    for link in ("app", "agent-app"):
        relink(home / link, target.name)
    for name in ("agent", "desktop", "notify"):
        staged = home / f"{name}.new"
        shutil.copy(ROOT / "src/desktop/systemd" / name, staged)
        staged.chmod(0o700)
        staged.replace(home / name)


def expose(home):
    command = user_home() / ".local/bin/macbox27"
    command.parent.mkdir(parents=True, exist_ok=True)
    relink(command, home / "agent")
    skill = home / "agent-app/src/desktop/skills/macbox27"
    for agent in (".claude", ".agents"):
        link = user_home() / agent / "skills/macbox27"
        if link.exists() and not link.is_symlink():
            print(f"Kept your own {link}", flush=True)
            continue
        link.parent.mkdir(parents=True, exist_ok=True)
        relink(link, skill)


def save(path, text):
    staged = path.with_name(path.name + ".new")
    staged.write_text(text)
    staged.chmod(0o600)
    staged.replace(path)


def new_login(home):
    words = "-".join(secrets.token_hex(2) for _ in range(4))
    target = home / "macbox-login.cred"
    try:
        made = subprocess.run(["systemd-creds", "--user", "encrypt", "--name=macbox-login", "-", target],
                              input=json.dumps(dict(username="mac", password=words)), text=True,
                              capture_output=True).returncode == 0
    except OSError:
        made = False
    if not made:
        target.unlink(missing_ok=True)
        print("No saved Mac login: this needs systemd 256 or newer. "
              "The owner types a password in the browser view instead.", flush=True)


def restore(ctl, home, cpu):
    marker = home / "restore.started"
    machine = home / "data/vms" / main.VM
    if machine.exists():
        raise ValueError(f"An earlier restore stopped halfway. Ask the owner before removing {machine} and {marker}.")

    def guarded(action, *args, **kwargs):
        if action != "create":
            return ctl(action, *args, **kwargs)
        marker.touch()
        recovery.progress(home, "restoring")
        ctl(action, *args, **kwargs)
        marker.unlink()
        recovery.progress(home, "starting")

    main.start(guarded, home, main.check_path(home), translator_gib=main.translator_memory(cpu))
    recovery.progress(home, "ready")


def tailnet():
    try:
        status = json.loads(subprocess.check_output(["tailscale", "status", "--json"], text=True, timeout=30))
        device = status["Self"]
        host = device["DNSName"].rstrip(".")
        owner = status["User"][str(device["UserID"])]["LoginName"]
    except (OSError, ValueError, KeyError, subprocess.SubprocessError) as error:
        raise ValueError("Install Tailscale and sign in to it first, then repeat with --tailscale") from error
    if device.get("Tags") or not re.fullmatch(r"[a-z0-9.-]+\.ts\.net", host):
        raise ValueError("The browser view needs a Tailscale device signed in as one person, without tags")
    return host, owner


def service(home, *names, enable):
    directory = units_dir()
    directory.mkdir(parents=True, exist_ok=True)
    for name in names:
        unit = (ROOT / "src/desktop/systemd" / name).read_text().replace("@HOME@", str(home))
        (directory / name).write_text(unit)
    subprocess.run(["systemctl", "--user", "daemon-reload"], check=True)
    subprocess.run(["systemctl", "--user", "enable", "--now", "--no-block", enable], check=True)


def browser(home, host, owner):
    save(home / "portal.env", f"MACBOX_SERVE_HOST={host}:{SERVE_PORT}\nMACBOX_SERVE_OWNER={owner}\n")
    service(home, "macbox-portal.service", "macbox-portal.socket", enable="macbox-portal.socket")
    print(f"Browser view: https://{host}:{SERVE_PORT}/\n"
          "It opens after this command, which changes Tailscale on this computer. Ask the owner first:\n"
          f"  tailscale serve --bg --https={SERVE_PORT} http://127.0.0.1:{PORTAL_PORT}", flush=True)


def run(home, arguments):
    parser = argparse.ArgumentParser(prog="macbox setup", description=__doc__,
                                     epilog="Run it again after git pull to update. " + main.NOTICE)
    parser.add_argument("--check", action="store_true", help="only check this computer, change nothing")
    parser.add_argument("--licensed", action="store_true",
                        help="the owner confirmed they have the right to run macOS on this computer")
    parser.add_argument("--tailscale", action="store_true",
                        help="a private browser view for the owner's other devices")
    parser.add_argument("--autostart", action="store_true", help="start the Mac when this computer starts")
    options = parser.parse_args(arguments)
    if re.search(r"[\s%|'\"$`\\]", str(home)):
        raise ValueError("Choose a MACBOX_DESKTOP_HOME without spaces or special characters")
    conflict(home)
    current = home / "current"
    for name, folder in (("LD_LIBRARY_PATH", "lib"), ("PATH", "bin")):
        os.environ[name] = os.pathsep.join(filter(None, (str(home / folder), os.getenv(name))))
    env = main.environment(home)

    def ctl(*command, capture=False):
        return subprocess.run([current / "bin/reims-ctl", *command], env=env, text=True,
                              stdin=subprocess.DEVNULL, stdout=subprocess.PIPE if capture else None,
                              check=True).stdout

    def machine():
        return main.lookup(ctl) if (current / "bin/reims-ctl").is_file() else None

    vm = machine()
    passed = show(checks(home, vm))
    if options.check:
        sys.exit(0 if passed else 1)
    if not passed:
        raise ValueError("Fix the lines marked FIX, then run this again. Nothing was installed.")
    authorized = (home / "recovery.toml").exists()
    if not options.licensed and not authorized:
        raise ValueError(f"{main.NOTICE} Once the owner confirms they have that right, repeat with --licensed.")
    network = tailnet() if options.tailscale else None
    if "MACBOX_SETUP_SCOPE" not in os.environ:
        os.execvpe("systemd-run", [
            "systemd-run", "--user", "--scope", "--quiet", "--property=Before=macbox-recovery.service", "--",
            sys.executable, str(Path(main.__file__).resolve()), "setup", *arguments,
        ], {**os.environ, "MACBOX_SETUP_SCOPE": "1", "MACBOX_DESKTOP_HOME": str(home)})
    main.private_dir(home)
    with (home / ".lock").open("a") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise ValueError("Another install or start is still in progress") from None
        vm = machine()
        if vm and vm["state"] != "stopped":
            print(f"The Mac is {vm['state']}, so its software stays as it is. Stop it first to update.", flush=True)
        else:
            custom = current.exists() and not current.resolve().name.startswith("reims-vgpu-")
            private_libraries(home)
            tools = install.install(home, str(current) if custom else None)
            if not custom:
                relink(current, tools.name)
            report = verify(current.resolve(), env, main.MACOS)
            if not report["rootstock_integrated"] or not report["doctor_passed"]:
                raise ValueError("The Mac engine did not pass its checks on this computer:\n"
                                 + json.dumps(report, indent=2))
            publish(home)
        if vm is None:
            os.environ.setdefault("MACBOX_DESKTOP_DISK_GIB", "192")
            restore(ctl, home, main.engine(current.resolve(), required=True))
            new_login(home)
        if not authorized:
            save(home / "recovery.toml",
                 f'authorized = true\nvolume = "{mount_of(home)}"\nvideo = false\n')
        expose(home)
    if network:
        browser(home, *network)
    if options.autostart:
        service(home, "macbox-recovery.service", enable="macbox-recovery.service")
    print("Done. Next: macbox27 take, then macbox27 screenshot -o FILE. "
          "AGENTS.md covers the first start.", flush=True)

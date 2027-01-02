import fcntl
import json
from pathlib import Path
import subprocess
import sys

import main
import recovery


def power_on(ctl, home, env):
    if not (home / "recovery.toml").is_file():
        raise ValueError("Only a managed desktop supports on")
    recovery.kernel_ready()
    vm = main.lookup(ctl)
    if not vm or Path(vm["dir"]).resolve() != home / "data/vms" / main.VM:
        raise ValueError("Missing managed desktop. Only recovery can restore it.")
    if (home / "restore.started").exists():
        raise ValueError("Inspect the previous restore before continuing")
    if vm["state"] == "stopped":
        result = subprocess.run([
            "systemd-run", "--user", "--scope", "--quiet", "--property=Before=macbox-recovery.service",
            "--", sys.executable, str(Path(main.__file__).resolve()), "wake",
        ], stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, env=env)
        if result.returncode:
            raise ValueError(result.stdout.strip()[-500:] or "Managed start failed. Check the recovery stage.")
        vm = main.lookup(ctl)
    if not vm or vm["state"] != "running" or not main.check_path(home).is_socket():
        raise ValueError("Desktop unavailable. Inspect status. Suspended guests are preserved.")
    return "Mac is running. Take a screenshot to check the current screen."


def viewer(home):
    for path in home.glob("video-*/server.lock"):
        try:
            with path.open("rb") as lock:
                fcntl.flock(lock, fcntl.LOCK_SH | fcntl.LOCK_NB)
        except FileNotFoundError:
            continue
        except BlockingIOError:
            return True
    return False


def saved_password(home):
    data = subprocess.check_output([
        "systemd-creds", "--user", "decrypt", "--name=macbox-login", home / "macbox-login.cred", "-"
    ])
    password = json.loads(data)["password"]
    if not isinstance(password, str) or not password or not password.isascii() or not password.isprintable():
        raise ValueError("Expected one printable US keyboard password")
    return password


def show_password(home):
    if not sys.stdout.isatty():
        raise ValueError("Only the owner reads this, in their own terminal. Agents use type-password.")
    print(saved_password(home))


def type_password(home, binary, env):
    with (home / ".control").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        if viewer(home):
            raise ValueError("Close the video viewer before using the saved login")
        subprocess.run([binary, "type", main.VM], env=env, input=saved_password(home).encode(),
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=True)

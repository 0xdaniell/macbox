import fcntl
import json
from pathlib import Path
import signal
import subprocess
import sys

import main
import recovery


READ = {"list_vms", "vm_status", "screenshot", "wait", "find", "vm_logs", "record"}
WRITE = {"click", "move", "drag", "scroll", "press_keys", "type_text", "do", "send_files", "receive_files",
         "stop_vm"}
START = "Start the existing managed Mac if stopped. No restore or resume. Take a screenshot to check login."
RELEASE = dict(name="release_control", description="Yield keyboard and pointer control to the next agent.",
               inputSchema=dict(type="object", properties={}, additionalProperties=False))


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


def catalog(tools):
    result = []
    for tool in tools:
        name = tool["name"]
        if name == "start_vm":
            tool["description"] = START
            props = tool["inputSchema"]["properties"]
            tool["inputSchema"]["properties"] = {"vm": props["vm"]}
        elif name == "stop_vm":
            tool["inputSchema"]["properties"].pop("discard_unsaved", None)
        elif name not in READ | WRITE:
            continue
        result.append(tool)
    return [*result, RELEASE]


def message(text, error=False):
    return dict(isError=error, content=[dict(type="text", text=text)])


def reply(request, result):
    print(json.dumps(dict(jsonrpc="2.0", id=request["id"], result=result)), flush=True)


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


def type_password(home, binary, env):
    with (home / ".control").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        if viewer(home):
            raise ValueError("Close the video viewer before using the saved login")
        data = subprocess.check_output([
            "systemd-creds", "--user", "decrypt", "--name=macbox-login", home / "macbox-login.cred", "-"
        ])
        password = json.loads(data)["password"]
        if not isinstance(password, str) or not password or not password.isascii() or not password.isprintable():
            raise ValueError("Expected one printable US keyboard password")
        subprocess.run([binary, "type", main.VM], env=env, input=password.encode(),
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=True)


def dispatch(params, lock, wake):
    name = params.get("name")
    args = params.get("arguments", {})
    if name == "release_control":
        signal.alarm(0)
        fcntl.flock(lock, fcntl.LOCK_UN)
        return message("Control released")
    if name != "list_vms" and args.get("vm") != main.VM:
        return message("Select the managed desktop", True)
    if name == "start_vm":
        if set(args) != {"vm"}:
            return message("Managed startup takes only vm", True)
        return message(wake())
    if name in READ:
        return None
    if name not in WRITE:
        return message("Unavailable action on this shared desktop", True)
    if name == "stop_vm" and (set(args) - {"vm", "wait"} or viewer(Path(lock.name).parent)):
        return message("Cannot discard work or stop with a video viewer attached", True)
    signal.alarm(0)
    try:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        return message("Another agent has control. Wait for release or 45 s of inactivity.", True)
    return None


def forward(server, line, request):
    server.stdin.write(line)
    server.stdin.flush()
    if "id" not in request:
        return
    for data in server.stdout:
        response = json.loads(data)
        if request["method"] == "tools/list" and "result" in response:
            result = response["result"]
            result["tools"] = catalog(result["tools"])
            data = (json.dumps(response) + "\n").encode()
        sys.stdout.buffer.write(data)
        sys.stdout.buffer.flush()
        if "id" in response:
            return
    raise ValueError("Reims disconnected")


def serve(ctl, home, binary, env):
    def wake():
        return power_on(ctl, home, env)

    with (home / ".control").open("a") as lock, subprocess.Popen(
        [binary, "mcp-server", main.VM], env=env, stdin=subprocess.PIPE, stdout=subprocess.PIPE
    ) as server:
        previous = signal.signal(signal.SIGALRM, lambda *_: fcntl.flock(lock, fcntl.LOCK_UN))
        try:
            for line in sys.stdin.buffer:
                request = json.loads(line)
                if request.get("method") == "tools/call":
                    if "id" not in request:
                        continue
                    params = request.get("params", {})
                    try:
                        result = dispatch(params, lock, wake)
                    except (ValueError, OSError, subprocess.SubprocessError) as error:
                        result = message(str(error), True)
                    if result is not None:
                        reply(request, result)
                        continue
                    forward(server, line, request)
                    if params["name"] in WRITE:
                        signal.alarm(45)
                else:
                    forward(server, line, request)
        finally:
            signal.alarm(0)
            signal.signal(signal.SIGALRM, previous)

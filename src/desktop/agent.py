from contextlib import ExitStack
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
PICTURES = {"screenshot", "wait", "find", "click", "move", "drag", "scroll", "press_keys", "type_text", "do"}
PICTURE_WIDTH = 1600
START = "Start the existing managed Mac if stopped. No restore or resume. Take a screenshot to check login."
RELEASE = dict(name="release_control", description="Yield input and free cached pictures. Take a new screenshot before using coordinates again.",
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
        if name in PICTURES and (width := tool["inputSchema"]["properties"].get("max_width")) is not None:
            width["description"] = (f"Maximum picture width in pixels (default {PICTURE_WIDTH} for stills). "
                                    "Never enlarges. Use screenshot with area for small text.")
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
        return message("Control released. Old views expired.")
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
    if request["method"] == "tools/call":
        params = request["params"]
        args = params.get("arguments", {})
        if (params["name"] in PICTURES and args.get("picture", True) and not args.get("record")
                and "max_width" not in args and "max_height" not in args):
            args["max_width"] = PICTURE_WIDTH
            line = (json.dumps(request) + "\n").encode()
    server.stdin.write(line)
    server.stdin.flush()
    if "id" not in request:
        return
    while data := server.stdout.readline(65536):
        if request["method"] != "tools/list" and data.startswith(b'{"id":'):
            while data:
                sys.stdout.buffer.write(data)
                if data.endswith(b"\n"):
                    sys.stdout.buffer.flush()
                    return
                data = server.stdout.readline(65536)
            break
        if not data.endswith(b"\n"):
            data += server.stdout.readline()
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

    with (home / ".control").open("a") as lock, ExitStack() as stack:
        previous = signal.signal(signal.SIGALRM, lambda *_: fcntl.flock(lock, fcntl.LOCK_UN))
        stack.callback(signal.signal, signal.SIGALRM, previous)
        stack.callback(signal.alarm, 0)
        session = stack.enter_context(ExitStack())
        server = None
        init = None
        for line in sys.stdin.buffer:
            request = json.loads(line)
            method = request.get("method")
            if method == "tools/call":
                if "id" not in request:
                    continue
                params = request.get("params", {})
                try:
                    result = dispatch(params, lock, wake)
                except (ValueError, OSError, subprocess.SubprocessError) as error:
                    result = message(str(error), True)
                if result is not None:
                    if params.get("name") == "release_control":
                        session.close()
                        server = None
                    reply(request, result)
                    continue
            if server is None:
                server = session.enter_context(subprocess.Popen(
                    [binary, "mcp-server", main.VM], env=env, stdin=subprocess.PIPE, stdout=subprocess.PIPE
                ))
                if init and method != "initialize":
                    server.stdin.write(init)
                    server.stdin.flush()
                    for response in server.stdout:
                        if "id" in json.loads(response):
                            break
                    else:
                        raise ValueError("Reims did not reopen the session")
                    server.stdin.write(b'{"jsonrpc":"2.0","method":"notifications/initialized"}\n')
            if method == "initialize":
                init = line
            forward(server, line, request)
            if method == "tools/call" and params["name"] in WRITE:
                signal.alarm(45)

#!/usr/bin/python3 -I
"""supervise.py phone NAME | metro ID COMMAND... | offer SOCKET PORT: the one program macbox adds to a container.

It is why macbox needs no daemon: a container ends itself, and Docker then removes it with everything in it.
A phone ends when no command used it for MACBOX_IDLE seconds, or when the host runs short of memory and it is the
phone that was used longest ago. Metro ends a minute after the last phone that loads from it.

/net is one folder of the host, shared by all of them:
  NAME/use      touched by every macbox command     NAME/alive   touched here every second
  NAME/ready    the phone answers                   NAME/ended   why it ended (kept for the next command to say)
  NAME/PORT     a link to a socket in /net: the phone's localhost:PORT
  metro-ID.sock, metro-ID.log
"""
import asyncio
import ctypes
import glob
import json
import os
import shutil
import subprocess
import sys
import time

NET = "/net"
FLOOR_MB, LAST_MB = 4096, 2048      # MemAvailable: the least recently used phone ends below the first, any below the second
STALLED = 15    # or when every task on the host waited for memory this % of the last 10 s: MemAvailable still says 7 GB then
METRO_IDLE, LOG_MAX = 60, 8 << 20


def age(path, now=None):
    try:
        return (now or time.time()) - os.stat(path).st_mtime
    except OSError:
        return float("inf")


def available_mb():
    with open("/proc/meminfo") as f:
        return int(f.read().split("MemAvailable:")[1].split()[0]) >> 10


def stalled():
    """% of the last 10 s in which nothing on the host could run for lack of memory (0 where the kernel doesn't tell)"""
    try:
        with open("/proc/pressure/memory") as f:
            return float(f.read().split("full avg10=")[1].split()[0])
    except (OSError, IndexError):
        return 0.0


def why_end(name, idle, net=NET, mem=None, now=None, stall=0.0):
    """Why this phone should end now, or None"""
    now = now or time.time()
    unused = age(f"{net}/{name}/use", now)
    if unused > idle:
        return f"no command for {idle // 60} minutes"
    mem = available_mb() if mem is None else mem
    if mem >= FLOOR_MB and stall < STALLED:
        return None
    # Only one ends at a time: whoever was used longest ago among those still alive. The rest look again a second later.
    peers = [os.path.dirname(p) for p in glob.glob(f"{net}/*/alive") if age(p, now) < 5]
    oldest = max(peers, key=lambda d: (age(f"{d}/use", now), d), default=None)
    if mem < LAST_MB or oldest == f"{net}/{name}":
        return f"the host ran short of memory ({mem} MB left, {stall:.0f}% of the time stalled)"
    return None


def last_exit():
    latest = 0
    for path in glob.glob(f"{NET}/*/ended"):
        try:
            latest = max(latest, os.stat(path).st_mtime)
        except FileNotFoundError:     # down raced with the scan
            pass
    return latest


def using_metro(sock):
    for link in glob.glob(f"{NET}/*/8081"):
        try:
            if os.path.basename(os.readlink(link)) == os.path.basename(sock) and age(os.path.dirname(link) + "/alive") < 10:
                return True
        except FileNotFoundError:
            pass
    return False


async def pump(reader, writer):
    try:
        while data := await reader.read(1 << 18):
            writer.write(data)
            await writer.drain()
    except OSError:
        pass
    finally:
        writer.close()


def carry(connect):
    async def serve(reader, writer):
        try:
            far = await connect()
        except OSError:
            return writer.close()
        await asyncio.gather(pump(reader, far[1]), pump(far[0], writer))
    return serve


async def offer(port, path):
    """The container's localhost:PORT, as a socket in /net"""
    if os.path.lexists(path):
        os.unlink(path)
    await asyncio.start_unix_server(carry(lambda: asyncio.open_connection("localhost", port)), path)       # Metro takes ::1 or 127.0.0.1, whichever comes first
    os.chmod(path, 0o666)       # the host's user and the other containers have other ids


async def offered(sock, rest):
    await offer(int(rest[0]), f"{NET}/{sock}")
    await asyncio.Event().wait()


def touch(path, text=""):
    with open(path, "w") as f:
        f.write(text)


def boot(name):
    angels = os.environ.get("ANGELS")
    if angels:      # the one folder of Apple's runtime a boot writes to: its own copy, in memory
        for f in glob.glob("/macbox/angels/*.plist"):
            shutil.copy(f, angels)
    if os.environ.get("MACBOX_SLIM"):
        f = "/work/data/var/device-a64-phone/launcher.json"
        settings = json.load(open(f)) if os.path.exists(f) else {}
        touch(f, json.dumps({**settings, "jobs": "slim"}))
    t = time.time()
    r = subprocess.run(["x86sim", "start", "phone"], capture_output=True, text=True)
    # Ready is when an agent can see the home screen's icons and touch them. (`x86sim wait home` looks at the picture
    # and never finds a home screen in dark mode.)
    while r.returncode == 0 and time.time() - t < 240:
        r = subprocess.run(["x86sim", "--phone", "phone", "snapshot"], capture_output=True, text=True)
        if "home screen:" in r.stdout and " icon " in r.stdout:
            break
        r.returncode = 0
        time.sleep(0.2)
    else:
        return f"it did not boot: {(r.stdout + r.stderr).strip()[-600:]}"
    touch(f"{NET}/{name}/ready", f"{time.time() - t:.1f}")


async def phone(name):
    idle, me, carried = int(os.environ.get("MACBOX_IDLE", 1800)), f"{NET}/{name}", {}
    booting = asyncio.create_task(asyncio.to_thread(boot, name))
    low, why, calm = 0, None, time.time() + 15
    while not why:
        touch(f"{me}/alive")
        for link in glob.glob(f"{me}/[1-9]*"):
            port = os.path.basename(link)
            if port.isdigit() and port not in carried:
                carried[port] = await asyncio.start_server(carry(lambda p=link: asyncio.open_unix_connection(p)), "127.0.0.1", int(port))
        # The average falls slowly after a phone has ended: the next one is judged on it only 15 s later
        pressure = stalled()
        if pressure >= STALLED and time.time() < max(calm, last_exit() + 15):
            pressure = 0.0
        found = why_end(name, idle, stall=pressure)
        low = low + 1 if found else 0
        why = found if low >= 2 else booting.result() if booting.done() else None
        await asyncio.sleep(1)
    touch(f"{me}/ended", why)
    for f in ("alive", "ready"):
        if os.path.exists(f"{me}/{f}"):
            os.unlink(f"{me}/{f}")


async def metro(ident, command):
    sock, log = f"{NET}/metro-{ident}.sock", f"{NET}/metro-{ident}.log"
    with open(log, "wb") as f:
        child = subprocess.Popen(command, stdin=subprocess.DEVNULL, stdout=f, stderr=f)
    await offer(8081, sock)
    alone = 0
    while child.poll() is None and alone < METRO_IDLE:
        alone = 0 if using_metro(sock) else alone + 1
        if os.path.getsize(log) > LOG_MAX:
            os.truncate(log, 0)
        await asyncio.sleep(1)
    os.unlink(sock)


if __name__ == "__main__":
    ctypes.CDLL(None).mlockall(3)       # a guard against a memory shortage must not wait for its own pages
    what, who, *rest = sys.argv[1:]
    asyncio.run({"phone": lambda: phone(who), "metro": lambda: metro(who, rest), "offer": lambda: offered(who, rest)}[what]())
    os._exit(0)

"""Check ARM code and record native macOS reference timings on an Apple Silicon runner."""
import hashlib
import json
import os
from pathlib import Path
import platform
import subprocess
import tempfile
import time
import urllib.request

HERE = Path(__file__).resolve().parent
LUA = "4f18ddae154e793e46eeab727c59ef1c0c0c2b744e7b94219710d76f530629ae"
LOOP = """for r=1,6 do local a=os.clock();local s=0 for i=1,20000000 do s=s+i end
assert(s==200000010000000);print("LUA",os.clock()-a) end"""
SQL = """CREATE TABLE items(n INT, g INT);
WITH RECURSIVE t(n) AS (VALUES(1) UNION ALL SELECT n+1 FROM t WHERE n<100000)
INSERT INTO items SELECT n,n%113 FROM t;
CREATE INDEX ix ON items(g); SELECT sum(n) FROM items WHERE g=45; PRAGMA integrity_check;"""
ANSWERS = dict(integer=15853525328616800380, branch=15997726148508, fp64=36000001,
               neon=2747752232, load16k=2123, load8m=862298)


def measurements(text):
    if "KERNELS 192 f97c9ac9" not in text:
        raise ValueError("ARM instruction bytes changed")
    samples = {name: [] for name in ANSWERS}
    for line in text.splitlines():
        if line.startswith("MEASURE "):
            _, name, iteration, ns, answer = line.split()
            if int(answer) != ANSWERS[name] or int(iteration) != len(samples[name]) or int(ns) <= 0:
                raise ValueError(line)
            samples[name].append(int(ns))
    if any(len(times) != 8 for times in samples.values()):
        raise ValueError("incomplete CPU measurements")
    return samples


def run(work, *args):
    return subprocess.check_output(args, cwd=work, text=True, timeout=90).strip()


def cpu(work):
    run(work, "cc", "-O2", str(HERE / "probe.c"), str(HERE / "kernels.S"), "-o", "probe")
    result = measurements(run(work, "./probe"))
    print("CPU_NS", json.dumps(result), flush=True)


def jobs(work, workers):
    with urllib.request.urlopen("https://www.lua.org/ftp/lua-5.4.8.tar.gz", timeout=30) as response:
        tar = response.read()
    if hashlib.sha256(tar).hexdigest() != LUA:
        raise ValueError("Lua source mismatch")
    (work / "source.tar.gz").write_bytes(tar)
    print("SQLITE", run(work, "sqlite3", "--version").split()[0])
    print("COMPILER", run(work, "cc", "--version").splitlines()[0])
    for trial in range(3):
        dest = work / str(trial)
        dest.mkdir()
        run(dest, "tar", "-xf", str(work / "source.tar.gz"))
        src = dest / "lua-5.4.8/src"
        results = dict(workers=workers, trial=trial)
        for stage in ("build", "edit"):
            start = time.perf_counter_ns()
            if stage == "edit":
                code = src / "lua.c"
                code.write_text(code.read_text().replace("LUA_COPYRIGHT", '"MacBox rebuilt"'))
            output = run(src, "make", f"-j{workers}", "CC=cc", "CFLAGS=-O1", "lua")
            version = run(src, "./lua", "-v")
            results[stage + "_ms"] = (time.perf_counter_ns() - start) / 1e6
            if stage == "edit" and (output.count("cc ") != 2 or "MacBox rebuilt" not in version):
                raise ValueError(f"unexpected incremental build {output[-300:]} {version}")
            if stage == "build" and "Lua 5.4.8" not in version:
                raise ValueError(version)
        times = run(src, "./lua", "-e", LOOP)
        results["lua_cpu_ms"] = [1000 * float(line.split()[1]) for line in times.splitlines()]
        start = time.perf_counter_ns()
        answer = run(src, "sqlite3", "-batch", "-list", ":memory:", SQL)
        results["sql_ms"] = (time.perf_counter_ns() - start) / 1e6
        if answer != "44242035\nok" or len(results["lua_cpu_ms"]) != 6:
            raise ValueError("invalid workload result")
        print("JOBS", json.dumps(results), flush=True)


if __name__ == "__main__":
    if platform.machine() != "arm64" or platform.system() != "Darwin":
        raise SystemExit("Run on native Apple Silicon")
    with tempfile.TemporaryDirectory() as tmp:
        work = Path(tmp)
        print("APPLE", platform.mac_ver()[0], run(work, "sysctl", "-n", "machdep.cpu.brand_string"),
              platform.machine(), os.cpu_count(), flush=True)
        cpu(work)
        jobs(work, 3)

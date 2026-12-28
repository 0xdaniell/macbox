"""Compare two versions of macbox on the same SwiftUI app and two live phones.

python3 bench/commands.py BASE/macbox > commands.jsonl
BASE must speak this version's phone protocol (see bench/README.md).
"""
import argparse
import json
from pathlib import Path
import subprocess
import tempfile
import time

CLI = Path(__file__).resolve().parents[1] / 'macbox'


def timed(cli, cwd, command):
    start = time.monotonic()
    result = subprocess.run([cli, *command], cwd=cwd, text=True, capture_output=True, timeout=120)
    elapsed = time.monotonic() - start
    if result.returncode:
        raise RuntimeError(result.stderr[-1200:])
    if command[0] == "ls":
        phones = json.loads(result.stdout)["phones"]
        if len(phones) != 2 or any("?" in (p["cpu"], p["memory"]) for p in phones):
            raise RuntimeError("expected two phones with CPU and memory readings")
    elif "addsOne" not in result.stdout or "TEST SUCCEEDED" not in result.stdout:
        raise RuntimeError("missing test result")
    print(json.dumps(dict(cli="now" if cli == CLI else "base", cmd=command[0],
                          seconds=round(elapsed, 3), build="building " in result.stderr)), flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("baseline", type=Path)
    base = parser.parse_args().baseline.resolve(strict=True)
    if json.loads(subprocess.check_output([CLI, "ls", "--json"]))["phones"]:
        parser.error("wait for the other phones to finish to measure exactly two")
    with tempfile.TemporaryDirectory() as tmp:
        subprocess.run([CLI, "new", "Probe"], cwd=tmp, check=True, stdout=subprocess.DEVNULL)
        app = Path(tmp) / "Probe"
        try:
            for extra in ([], ["-p", "twin"]):
                subprocess.run([CLI, *extra, "up"], cwd=app, check=True, stdout=subprocess.DEVNULL)
            for cli in (base, CLI):
                timed(cli, app, ["test"])  # warm up
            for cli in (base, CLI, CLI, base, CLI, base, base, CLI):
                timed(cli, app, ["ls", "--json"])
            for cli in (CLI, base, base, CLI):
                timed(cli, app, ["test"])
        finally:
            for extra in ([], ["-p", "twin"]):
                subprocess.run([CLI, *extra, "down"], cwd=app)


if __name__ == "__main__":
    main()

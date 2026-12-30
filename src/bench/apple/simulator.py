"""Exercise the package's XCTest suite on an installed iPhone simulator."""
import json
from pathlib import Path
import re
import shutil
import subprocess
import tempfile
import time


def destination(listing):
    available = listing.split("Ineligible destinations", 1)[0]
    for line in available.splitlines():
        if "error:" in line or "unavailable" in line.lower():
            continue
        if not re.search(r"platform:\s*iOS Simulator\s*,", line) or not re.search(r"name:\s*iPhone", line):
            continue
        device = re.search(r"\bid:\s*([0-9a-fA-F-]{36})\s*,", line)
        if device:
            return device[1]
    raise ValueError("No eligible iPhone simulator. Check the selected Xcode and installed iOS runtimes.")


def verify(summary):
    if summary.get("result") != "Passed" or summary.get("failedTests") != 0 or summary.get("passedTests", 0) < 2:
        raise ValueError(f"Expected both DocumentIndex tests to pass: {summary}")


def main():
    start = time.monotonic()
    source = Path(__file__).resolve().parent
    with tempfile.TemporaryDirectory(prefix="macbox-ios-") as directory:
        work = Path(directory)
        shutil.copyfile(source / "Package.swift", work / "Package.swift")
        for name in ("Sources", "Tests"):
            shutil.copytree(source / name, work / name)
        build = ["xcodebuild", "-scheme", "MacBoxProbe-Package", "-derivedDataPath", str(work / "derived")]
        listing = subprocess.check_output([*build, "-showdestinations"], cwd=work, text=True, timeout=120)
        device = destination(listing)
        bundle = work / "Tests.xcresult"
        begin = time.monotonic()
        subprocess.run([*build, "-destination", f"platform=iOS Simulator,id={device}",
                        "-parallel-testing-enabled", "NO", "-resultBundlePath", str(bundle), "test"],
                       cwd=work, check=True, timeout=600)
        finish = time.monotonic()
        result = json.loads(subprocess.check_output(
            ["xcrun", "xcresulttool", "get", "test-results", "summary", "--path", str(bundle)],
            cwd=work, timeout=60))
        verify(result)
        print(json.dumps(dict(ios_tests=result["passedTests"], discovery_s=round(begin - start, 3),
                              build_and_test_s=round(finish - begin, 3), total_s=round(time.monotonic() - start, 3))))


if __name__ == "__main__":
    main()

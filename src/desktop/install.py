"""User-local desktop tools. Never touch a Tahoe build or the system package manager."""
import os
from pathlib import Path
import platform

RELEASE = "2026-12-28.5b25cbd"
NIGHTLY = "nightly-2026-12-30.383581f"
NIGHTLY_SHA = "f7e832142df28f3d3a616e125fd6779829e0aa14c8cd3c24f6e4cebc3f44fc5e"
ROOTSTOCK = ("https://github.com/steelbrain/rootstock/releases/download/v0.1.0-beta.7/rootstock-0.1.0-beta.7-x86_64.tar.gz",
             "9369a987f7b4985a7fe230709f3ace4109da30d3cb661b32ba4cd7336417782e")
ARCHIVES = {
    "x86_64": ("x86_64", "c917bf02ce8db43d7d21810cb10cce05b852cc08ed064948f3cf41ca499f0e22"),
    "aarch64": ("arm64", "38354169f357881fde5e450232b91318268b46e7a33da952dd492220416add2c"),
}
NOVNC = ("https://registry.npmjs.org/@novnc/novnc/-/novnc-1.7.0.tgz",
         "32689f18d6abe96bc6530828a6bd0b9ae33bda07c083a6575ed255b5a8f2e903")
WEBSOCKETS = ("https://files.pythonhosted.org/packages/eb/27/9db924cb0dbf22eade78d98fbae77790f9bf6bc729e6ab29aef9d68e4156/websockets-17.4-py3-none-any.whl",
              "c6bd2c9781915592b209160d0f017d4c7c82ad53075e6b0c24d2a89299e7f9e9")


def archive(weekly=False):
    arch, digest = ARCHIVES[platform.machine()]
    tag = RELEASE
    if arch == "x86_64" and not weekly:
        tag, digest = NIGHTLY, NIGHTLY_SHA
    name = f"reims-vgpu-{tag.removeprefix('nightly-')}-linux-{arch}"
    return (f"https://github.com/steelbrain/reims-vgpu/releases/download/{tag}/{name}.tar.gz",
            digest), name


def fetch(source, dest):
    import hashlib
    from urllib.request import urlopen

    url, digest = source
    print(f"Fetching {url.rsplit('/', 1)[-1]}", flush=True)
    checksum = hashlib.sha256()
    with urlopen(url, timeout=60) as response, dest.open("xb") as out:
        while chunk := response.read(1024 * 1024):
            checksum.update(chunk)
            out.write(chunk)
    if checksum.hexdigest() != digest:
        raise ValueError(f"Checksum mismatch for {url}")


def validate(target, *, web_only=False):
    paths = ["novnc/core/rfb.js", "websockets.whl"]
    if not web_only:
        paths.extend(["bin/reims-ctl", "qemu/bin/qemu-system-aarch64"])
    for path in paths:
        if not (target / path).is_file():
            raise ValueError(f"Incomplete installation in {target}, missing {path}")


def tools_dir(home, external):
    bundled = home / archive()[1]
    previous = home / archive(weekly=True)[1]
    if previous.exists() and not bundled.exists():
        return previous
    if not external or bundled.exists():
        return bundled
    return home / f"web-{NOVNC[1][:12]}-{WEBSOCKETS[1][:12]}"


def monitor(work, share):
    import tarfile

    package = work / "rootstock.tar.gz"
    fetch(ROOTSTOCK, package)
    with tarfile.open(package) as tar:
        tar.extractall(work, filter="data")
    extracted = work / "rootstock-0.1.0-beta.7-x86_64"
    (extracted / "monitor/monitor.bin").replace(share / "rootstock.bin")
    metadata = share / "rootstock"
    if metadata.exists():
        metadata.rename(work / "original-rootstock")
    metadata.mkdir()
    for name in ("LICENSE", "LICENSES", "README.txt", "THIRD-PARTY.txt", "VERSION", "spec", "third-party"):
        (extracted / name).rename(metadata / name)


def compact(release):
    """Only on a freshly extracted private distribution, before publication."""
    import shutil
    import subprocess

    if strip := shutil.which("strip"):
        # Keep symbol tables for diagnostics. Do not strip firmware or libraries.
        for directory, pattern in (("bin", "reims-*"), ("qemu/bin", "qemu-system-*")):
            for binary in (release / directory).glob(pattern):
                if binary.is_file() and not binary.is_symlink():
                    subprocess.run([strip, "--strip-debug", binary], check=True)
    if fallocate := shutil.which("fallocate"):
        # The firmware includes large zero-filled regions. Preserve the exact
        # contents and logical length, even on filesystems without hole punching.
        for firmware in (release / "qemu/share/qemu").glob("*.fd"):
            if firmware.is_file() and not firmware.is_symlink():
                subprocess.run([fallocate, "--dig-holes", firmware], stderr=subprocess.DEVNULL)


def install(home, external=False):
    import tarfile
    import tempfile
    from urllib.error import HTTPError

    source, name = archive()
    target = tools_dir(home, external)
    web_only = target.name.startswith("web-")
    if target.exists():
        validate(target, web_only=web_only)
        return target
    # Rename the complete set at once. An interrupted install cannot replace working tools.
    with tempfile.TemporaryDirectory(dir=home) as tmp:
        work = Path(tmp)
        archives = [(NOVNC, "client.tgz")]
        if not web_only:
            archives.insert(0, (source, "reims.tar.gz"))
        for artifact, filename in archives:
            try:
                fetch(artifact, work / filename)
            except HTTPError as error:
                if error.code != 404 or artifact[1] != NIGHTLY_SHA:
                    raise
                error.close()
                print("Pinned nightly expired. Using the December 28 weekly with TCG.", flush=True)
                source, name = archive(weekly=True)
                target = home / name
                fetch(source, work / filename)
            with tarfile.open(work / filename) as tar:
                tar.extractall(work, filter="data")
            (work / filename).unlink()
        release = work / target.name
        if web_only:
            release.mkdir(mode=0o700)
        elif source[1] == NIGHTLY_SHA:
            monitor(work, release / "qemu/share/qemu")
        (work / "package").rename(release / "novnc")
        fetch(WEBSOCKETS, release / "websockets.whl")
        validate(release, web_only=web_only)
        if not web_only:
            compact(release)
        os.rename(release, target)
    return target

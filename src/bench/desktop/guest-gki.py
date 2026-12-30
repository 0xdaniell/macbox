#!/usr/bin/env python3
"""Build a second guest.py image set with Google's 39-bit ARM64 Linux kernel."""
import argparse
import base64
import gzip
import hashlib
import io
from pathlib import Path
import shutil
import stat
import tempfile
from urllib.request import urlopen


URL = ("https://android.googlesource.com/kernel/prebuilts/6.12/arm64/+/"
       "2f9157ee30383c0296faadbc601121d4f8e53222/kernel-6.12-gz?format=TEXT")
COMPRESSED = "6ed5960524bf51889ad923e9fe5aad7f69be76c5bdcd5fb8b89ef963f45462c8"
IMAGE = "d837db4f294002539fc20796d58a089803b28207d802d3ffc65651a38a69001d"


def kernel(target, local):
    if local:
        data = local.read_bytes()
    else:
        with urlopen(URL, timeout=120) as response:
            data = base64.b64decode(response.read(24 << 20).strip(), validate=True)
    if hashlib.sha256(data).hexdigest() != COMPRESSED:
        raise ValueError("Unexpected GKI archive digest")
    with gzip.GzipFile(fileobj=io.BytesIO(data), mode="rb") as stream, target.open("xb") as out:
        shutil.copyfileobj(stream, out)
    with target.open("rb") as stream:
        if hashlib.file_digest(stream, "sha256").hexdigest() != IMAGE:
            raise ValueError("Unexpected GKI kernel digest")


def overlay():
    # GKI lacks devtmpfs. Encode character devices in the guest's newc archive
    # directly so the host never needs device nodes or elevated privileges.
    archive = bytearray()

    def entry(path, mode, payload=b"", major=0, minor=0):
        name = path.encode() + b"\0"
        fields = (len(archive) + 1, mode, 0, 0, 1, 0, len(payload), 0, 0,
                  major, minor, len(name), 0)
        archive.extend(b"070701" + b"".join(b"%08x" % n for n in fields) + name)
        archive.extend(b"\0" * (-len(archive) % 4))
        archive.extend(payload)
        archive.extend(b"\0" * (-len(archive) % 4))

    for name, major, minor in (("console", 5, 1), ("ttyAMA0", 204, 64), ("tty", 5, 0),
                               ("null", 1, 3), ("zero", 1, 5), ("full", 1, 7),
                               ("random", 1, 8), ("urandom", 1, 9)):
        entry("dev/" + name, stat.S_IFCHR | 0o666, major=major, minor=minor)
    # GKI adds console=ttynull to its command line. Bind the shell to PL011.
    entry("gki-init", stat.S_IFREG | 0o755, b"""#!/bin/sh
export PATH=/usr/bin:/bin:/usr/sbin:/sbin
exec /bin/sh -i </dev/ttyAMA0 >/dev/ttyAMA0 2>&1
""")
    entry("TRAILER!!!", 0)
    archive.extend(b"\0" * (-len(archive) % 512))
    return gzip.compress(archive, mtime=0)


def prepare(base, output, local):
    if output.exists() or output.is_symlink():
        raise FileExistsError(f"Choose a new directory for the GKI images: {output}")
    if not (base / "vmlinuz-rpi").is_file():
        raise ValueError("Expected the Alpine image directory from guest-images.sh")
    with tempfile.TemporaryDirectory(dir=output.parent) as tmp:
        stage = Path(tmp)
        for name in ("vmlinuz-virt", "x86_64.img"):
            (stage / name).symlink_to((base / name).resolve(strict=True))
        kernel(stage / "vmlinuz-gki", local)
        ramdisk = stage / "aarch64.img"
        shutil.copyfile(base / "aarch64.img", ramdisk)
        with ramdisk.open("ab") as stream:
            stream.write(overlay())
        stage.rename(output)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("base", type=Path, help="images from guest-images.sh")
    parser.add_argument("output", type=Path, help="new directory under an existing parent")
    parser.add_argument("--kernel-gz", type=Path, help="use the pinned gzip file offline")
    args = parser.parse_args()
    prepare(args.base, args.output, args.kernel_gz)

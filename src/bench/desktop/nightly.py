#!/usr/bin/env python3
"""Inspect or stage a digest-pinned official Reims nightly. Never switch a VM."""
import argparse
import json
import os
from pathlib import Path
import re
import sys
import tarfile
import tempfile
from urllib.error import HTTPError
from urllib.request import Request, urlopen
from xml.etree import ElementTree

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "desktop"))
import install

REPO = "steelbrain/reims-vgpu"
RELEASES = f"https://github.com/{REPO}/releases"
NIGHTLY = re.compile(r"nightly-\d{4}-\d{2}-\d{2}\.[a-f0-9]{7,40}")


def archive(tag):
    name = f"reims-vgpu-{tag.removeprefix('nightly-')}-linux-x86_64"
    return name, f"{RELEASES}/download/{tag}/{name}.tar.gz"


def candidate(releases):
    for item in releases:
        tag = item["tag_name"]
        if item["draft"] or not NIGHTLY.fullmatch(tag):
            continue
        name, url = archive(tag)
        for asset in item["assets"]:
            if asset["browser_download_url"] == url and asset["state"] == "uploaded":
                digest = asset.get("digest") or ""
                if not re.fullmatch("sha256:[a-f0-9]{64}", digest):
                    raise ValueError("No valid SHA-256 for " + tag)
                return dict(tag=tag, name=name, url=url, size=asset["size"], sha256=digest[7:])
        raise ValueError(f"{tag} has no complete Linux x86-64 asset yet")
    raise ValueError("No published nightly found")


def published(requested):
    with urlopen(f"{RELEASES}.atom", timeout=30) as response:
        feed = ElementTree.parse(response)
    prefix = f"{RELEASES}/tag/"
    for link in feed.iterfind("atom:entry/atom:link", {"atom": "http://www.w3.org/2005/Atom"}):
        href = link.get("href", "")
        tag = href.removeprefix(prefix)
        if href.startswith(prefix) and NIGHTLY.fullmatch(tag) and requested in (None, tag):
            break
    else:
        raise ValueError("No matching nightly in the release feed")
    name, url = archive(tag)
    with urlopen(f"{RELEASES}/download/{tag}/SHA256SUMS", timeout=30) as response:
        rows = [line.split() for line in response.read().decode().splitlines()]
    digests = [row[0] for row in rows if row[1:] == [name + ".tar.gz"]]
    if len(digests) != 1 or not re.fullmatch("[0-9a-f]{64}", digests[0]):
        raise ValueError("Expected one SHA-256 for " + name)
    with urlopen(Request(url, headers={"Range": "bytes=0-0"}), timeout=30) as response:
        size = re.fullmatch(r"bytes 0-0/([1-9]\d*)", response.headers.get("Content-Range", ""))
        if response.status != 206 or not size or len(response.read(1)) != 1:
            raise ValueError("Cannot verify archive length for " + name)
    return dict(tag=tag, name=name, url=url, size=int(size[1]), sha256=digests[0])


def inspect(requested=None):
    try:
        with urlopen(f"https://api.github.com/repos/{REPO}/releases?per_page=30", timeout=30) as response:
            releases = json.load(response)
    except HTTPError as error:
        if error.code not in (403, 429) or error.headers.get("X-RateLimit-Remaining") != "0":
            raise
        error.close()
        print("GitHub API quota exhausted. Checking the release feed and SHA256SUMS.", file=sys.stderr)
        return published(requested)
    return candidate(r for r in releases if requested in (None, r["tag_name"]))


def stage(info, directory, digest):
    if digest != info["sha256"]:
        raise ValueError("Digest differs from requested pin")
    target = directory / info["name"]
    if target.exists() or target.is_symlink():
        raise ValueError(f"Refusing to replace {target}")
    with tempfile.TemporaryDirectory(dir=directory) as work:
        archive = Path(work, "release.tgz")
        install.fetch((info["url"], digest), archive)
        if archive.stat().st_size != info["size"]:
            raise ValueError("Archive length mismatch")
        with tarfile.open(archive) as tar:
            tar.extractall(work, filter="data")
        release = Path(work, info["name"])
        if release.is_symlink() or not release.is_dir():
            raise ValueError("Unexpected release directory")
        for name in ("VERSION", "bin/reims-ctl", "qemu/bin/qemu-system-aarch64"):
            path = release / name
            if not path.is_file() or not path.resolve().is_relative_to(release.resolve()):
                raise ValueError("Unexpected release layout at " + name)
        if info["tag"].removeprefix("nightly-") not in (release / "VERSION").read_text():
            raise ValueError("Wrong release in VERSION")
        install.compact(release)
        release.rename(target)
    return target


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--tag", help="inspect a specific nightly instead of the latest")
    parser.add_argument("--stage", type=Path, help="existing private directory")
    parser.add_argument("--sha256", help="required to stage the inspected artifact")
    args = parser.parse_args()
    if bool(args.stage) != bool(args.sha256):
        parser.error("--stage and --sha256 must be used together")
    try:
        os.umask(0o077)
        info = inspect(args.tag)
        print(json.dumps(info), flush=True)
        if args.stage:
            print(stage(info, args.stage, args.sha256))
    except (ValueError, OSError, tarfile.TarError, ElementTree.ParseError) as error:
        sys.exit(str(error))

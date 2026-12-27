"""Assemble the project IM extensions on a disposable copy of internal/im."""
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]
IM = ROOT / "extensions/weknora/im"
ROOT_GROUPS = ("common", "attendance", "tests")


def source_digest(directory):
    h = hashlib.sha256()
    for path in sorted(directory.rglob("*")):
        if path.is_symlink():
            raise ValueError("Unexpected link in IM source")
        if path.is_file():
            h.update(path.relative_to(directory).as_posix().encode() + b"\0")
            h.update(hashlib.sha256(path.read_bytes()).digest())
    return h.hexdigest()


def app_digest(root=ROOT):
    docker = root / "docker/weknora"
    h = hashlib.sha256()
    for path in (docker / "compile.sh", docker / "with_session.py",
                 docker / "attendance.go.inc", docker / "app.Dockerfile",
                 root / "scripts/im_overlay.py"):
        h.update(hashlib.sha256(path.read_bytes()).digest())
    h.update(source_digest(root / "extensions/weknora/im").encode())
    return h.hexdigest()[:12]


def discover_channels(source, extension, required):
    """Match project directories to the adapter packages in the pinned source."""
    available = {factory.parent.name for factory in source.glob("*/factory.go") if factory.is_file()}
    channels = []
    for folder in sorted(extension.iterdir()):
        if not folder.is_dir() or folder.name in (*ROOT_GROUPS, "patches"):
            continue
        if not any(folder.rglob("*.go")):
            continue
        if folder.name not in available:
            raise ValueError(f"Unknown IM channel {folder.name!r}. Expected one of: {', '.join(sorted(available))}")
        channels.append(folder.name)
    missing = set(required) - set(channels)
    if missing:
        raise ValueError(f"Missing required IM extensions: {', '.join(sorted(missing))}")
    return channels


def assemble(source, target, revision, extension=IM):
    if extension.is_symlink() or any(path.is_symlink() for path in extension.rglob("*")):
        raise ValueError("Unexpected link in IM extensions")
    pin = json.loads((extension / "upstream.json").read_text())
    if not source.is_dir() or source.is_symlink() or revision != pin["revision"]:
        raise ValueError("Review IM extension against the locked WeKnora revision")
    if source_digest(source) != pin["im_sha256"]:
        raise ValueError("IM source differs from the reviewed official tree")
    if target.exists() or target.is_symlink() or target.resolve().is_relative_to(source.resolve()):
        raise ValueError("IM overlay requires a fresh, separate build directory")
    channels = discover_channels(source, extension, pin["required_channels"])
    shutil.copytree(source, target)
    # Do not discover a parent Git repository or write its index.
    env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
    env["GIT_CEILING_DIRECTORIES"] = str(target.resolve().parent)
    patches = sorted((extension / "patches").glob("*.patch"))
    if [p.name for p in patches] != pin["patches"]:
        raise ValueError("Review changed IM patch list against upstream.json")
    subprocess.run(["git", "apply", "--no-index", "--whitespace=nowarn", *[str(p.resolve()) for p in patches]],
                   check=True, cwd=target, env=env)
    for group in (*ROOT_GROUPS, *channels):
        subdir = "." if group in ROOT_GROUPS else group
        files = sorted((extension / group).rglob("*.go"))
        if not files:
            raise ValueError(f"Missing IM extension: {group}")
        for f in files:
            dest = target / subdir / f.relative_to(extension / group)
            if f.is_symlink() or dest.exists() or not dest.parent.is_dir() or not dest.resolve().is_relative_to(target.resolve()):
                raise ValueError(f"Check upstream file collision: {dest.relative_to(target)}")
            shutil.copyfile(f, dest)
    return channels


if __name__ == "__main__":
    if len(sys.argv) != 4:
        sys.exit("usage: im_overlay.py <upstream internal/im> <new temporary directory> <revision>")
    channels = assemble(Path(sys.argv[1]), Path(sys.argv[2]), sys.argv[3])
    print("IM channel extensions:", ", ".join(channels), flush=True)

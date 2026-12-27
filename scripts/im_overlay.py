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


def assemble(source, target, revision, extension=IM):
    pin = json.loads((extension / "upstream.json").read_text())
    if not source.is_dir() or source.is_symlink() or revision != pin["revision"]:
        raise ValueError("Review IM extension against the locked WeKnora revision")
    if source_digest(source) != pin["im_sha256"]:
        raise ValueError("IM source differs from the reviewed official tree")
    if target.exists() or target.is_symlink() or target.resolve().is_relative_to(source.resolve()):
        raise ValueError("IM overlay requires a fresh, separate build directory")
    shutil.copytree(source, target)
    # Do not discover a parent Git repository or write its index.
    env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
    env["GIT_CEILING_DIRECTORIES"] = str(target.resolve().parent)
    patches = sorted((extension / "patches").glob("*.patch"))
    if [p.name for p in patches] != pin["patches"]:
        raise ValueError("Review changed IM patch list against upstream.json")
    subprocess.run(["git", "apply", "--no-index", "--whitespace=nowarn", *[str(p.resolve()) for p in patches]],
                   check=True, cwd=target, env=env)
    for group, subdir in [("common", "."), ("attendance", "."), ("dingtalk", "dingtalk"), ("tests", ".")]:
        files = sorted((extension / group).rglob("*.go"))
        if not files:
            raise ValueError(f"Missing IM extension: {group}")
        for f in files:
            dest = target / subdir / f.relative_to(extension / group)
            if f.is_symlink() or dest.exists() or not dest.parent.is_dir() or not dest.resolve().is_relative_to(target.resolve()):
                raise ValueError(f"Check upstream file collision: {dest.name}")
            shutil.copyfile(f, dest)


if __name__ == "__main__":
    if len(sys.argv) != 4:
        sys.exit("usage: im_overlay.py <upstream internal/im> <new temporary directory> <revision>")
    assemble(Path(sys.argv[1]), Path(sys.argv[2]), sys.argv[3])

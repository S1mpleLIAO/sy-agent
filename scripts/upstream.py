"""Restore pinned upstream snapshots. Never replace an edited checkout."""
import hashlib
import json
import os
from pathlib import Path, PurePosixPath
import shutil
import subprocess
import tarfile
import tempfile

def locks(root):
    return json.loads((root/'frameworks/versions.json').read_text())

def digest(file):
    with file.open('rb') as f:
        return hashlib.file_digest(f,'sha256').hexdigest()

def verify(name, archive, root, dest):
    entry = locks(root)[name]
    if digest(archive) != entry['sha256']:
        raise ValueError(f'{name} 归档校验失败')
    files = set()
    with tarfile.open(archive,'r:gz') as tg:
        for member in tg:
            path = PurePosixPath(member.name)
            if path.is_absolute() or '..' in path.parts or not (member.isdir() or member.isfile()):
                raise ValueError('上游包包含特殊路径或文件')
            if member.isdir():
                continue
            rel = Path(*path.parts[1:])
            file = dest/rel
            files.add(rel)
            if (not file.is_file() or file.is_symlink() or
                    bool(file.stat().st_mode & 0o111) != bool(member.mode & 0o111) or
                    digest(file) != hashlib.file_digest(tg.extractfile(member),'sha256').hexdigest()):
                raise ValueError(f'{name} 文件和锁定版本不一致 {rel}')
    if dest.is_symlink() or any(p.is_symlink() or (not p.is_dir() and p.relative_to(dest) not in files) for p in dest.rglob('*')):
        raise ValueError(f'{name} 源码目录含额外文件或链接，请先检查')
    return len(files)

def checkout(name, archive, dest, root):
    source = root/'frameworks'/name
    verify(name,archive,root,source)
    shutil.copytree(source,dest)

def source(root,name):
    lock = locks(root)[name]
    base = root/'frameworks'
    dest = base/name
    archive = root/'runtime'/name/(name+'.tar.gz')
    archive.parent.mkdir(mode=0o700,parents=True,exist_ok=True)
    with tempfile.TemporaryDirectory(dir=archive.parent) as tmp:
        if not archive.exists():
            url = f"https://codeload.github.com/{lock['repo']}/tar.gz/{lock['revision']}"
            download = Path(tmp)/'snapshot.tar.gz'
            subprocess.run(['curl','--fail','--silent','--show-error','--location','--proto','=https',
                            '--retry','2','--max-time','300',url,'-o',download],check=True)
            if digest(download)!=lock['sha256']:
                raise ValueError(f'{name} 归档校验失败')
            download.rename(archive)
        if not dest.exists():
            if digest(archive)!=lock['sha256']:
                raise ValueError('请检查本地源码归档')
            extracted = Path(tmp)/'tree'
            with tarfile.open(archive) as tg:
                tg.extractall(extracted, filter='data')
            directory, = extracted.iterdir()
            verify(name,archive,root,directory)
            directory.rename(dest)
    count = verify(name,archive,root,dest)
    print(name,lock['version'],count,'个文件校验通过', flush=True)

def build_frappe(root):
    import yaml
    from topology import image
    source(root, 'frappe')
    # A clean installation builds the image before the live compose file exists.
    from images import dependency
    base = dependency('backend')
    live = root/'runtime/frappe/compose.yaml'
    if '@sha256:' not in base or (live.is_file() and
            yaml.safe_load(live.read_text())['services']['backend']['image']!=image()):
        raise ValueError('请先核对镜像版本和基础镜像摘要')
    subprocess.run(['docker','build','--network','none','--pull=false','--build-arg','FRAPPE_BASE='+base,
                    '--build-arg','FRAPPE_REV='+locks(root)['frappe']['revision'],'-t',image(),
                    '-f',root/'docker/frappe/Dockerfile',root/'frameworks/frappe'], check=True)

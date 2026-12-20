"""Build code from verified checkouts. No private runtime directory is a Docker context."""
import hashlib
import json
import os
from pathlib import Path
import subprocess
import shutil
import tempfile

import yaml

from upstream import locks, source

ROOT = Path(__file__).resolve().parents[1]
HOME = ROOT / 'runtime'
DEPS = json.loads((ROOT/'docker/dependencies.json').read_text())
TEMPLATE = yaml.safe_load((ROOT/'docker/frappe/compose.yaml.in').read_text())['services']


def run(*cmd, **kwargs):
    return subprocess.run([str(x) for x in cmd], check=True, stdin=subprocess.DEVNULL, **kwargs)


def inspect(tag):
    res = subprocess.run(['docker','image','inspect','--format','{{json .RepoDigests}}',tag],
                         capture_output=True, text=True)
    return None if res.returncode else json.loads(res.stdout) or []


def dependency(key):
    """Use the named reference only when the recorded digest matches."""
    if key in TEMPLATE and key in ('backend','db','redis-queue'):
        ref = TEMPLATE[key]['image']
        if inspect(ref) is None:
            run('docker','pull',ref)
        return ref
    tag, digest = DEPS[key]['tag'], DEPS[key]['digest']
    ref = tag.rsplit(':',1)[0]+'@'+digest
    if ref not in (inspect(tag) or []):
        if inspect(ref) is None:
            run('docker','pull',ref)
        if inspect(tag) is not None:
            raise ValueError(f'{key} 本地标签对应的镜像和依赖锁不一致，请先核对版本')
        run('docker','tag',ref,tag)
    return tag


def workbench_tool():
    import tarfile
    from instance import save
    path=HOME/'tools/node_modules/.bin/esbuild'
    expected='e1698a3d5c6c0798fee4fd3b5cc816651f460c63d390a7a26ea4beb0b1884100'
    if path.exists() and hashlib.sha256(path.read_bytes()).hexdigest()==expected:return
    with tempfile.TemporaryDirectory(dir=HOME) as td:
        file=Path(td)/'tool.tgz'
        run('curl','--proto','=https','-fsSL','--max-time','120','--retry','3',
            'https://registry.npmjs.org/@esbuild/linux-x64/-/linux-x64-0.28.2.tgz','-o',file)
        with tarfile.open(file) as tar:
            binary=tar.extractfile('package/bin/esbuild').read()
        if hashlib.sha256(binary).hexdigest()!=expected:raise ValueError('工作台构建工具校验失败')
        save(path,binary,0o755)

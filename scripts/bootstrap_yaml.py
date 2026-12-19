"""Make the pure Python PyYAML module available if the host has no python3-yaml."""
import hashlib
import os
from pathlib import Path, PurePosixPath
import subprocess
import tarfile
import tempfile
from dotenv_sy import parse

URL='https://files.pythonhosted.org/packages/05/8e/961c0007c59b8dd7729d542c61a4d537767a59645b82a0b521206e1e25c2/pyyaml-6.0.3.tar.gz'
SHA='d76623373421df22fb4cf8817020cbb7ef15c725b9d5e45f17e189bfc384190f'

def bootstrap(root):
    home=root/'runtime'
    target=home/'python'
    home.mkdir(mode=0o700,exist_ok=True)
    env=os.environ.copy()
    if (root/'.env').is_file():
        proxy=parse(root/'.env')['SY_PROXY']
        if proxy:env['https_proxy']=proxy
    with tempfile.TemporaryDirectory(dir=home) as tmp:
        archive=Path(tmp)/'yaml.tar.gz'
        subprocess.run(['curl','-fsSL','--proto','=https','--max-time','120',URL,'-o',archive],check=True,env=env)
        if hashlib.sha256(archive.read_bytes()).hexdigest()!=SHA: raise ValueError('PyYAML 校验失败')
        module=Path(tmp)/'python/yaml'
        module.mkdir(parents=True)
        with tarfile.open(archive) as tg:
            for entry in tg:
                path=PurePosixPath(entry.name)
                if path.parent==PurePosixPath('pyyaml-6.0.3/lib/yaml') and path.suffix=='.py' and entry.isfile():
                    (module/path.name).write_bytes(tg.extractfile(entry).read())
        if not (module/'__init__.py').is_file():raise ValueError('PyYAML 文件不完整')
        (module/'LICENSE').write_bytes(tg_license(archive))
        if not target.exists():
            module.parent.rename(target)


def tg_license(archive):
    with tarfile.open(archive) as tg:
        return tg.extractfile('pyyaml-6.0.3/LICENSE').read()


if __name__=='__main__':
    bootstrap(Path(__file__).resolve().parents[1])

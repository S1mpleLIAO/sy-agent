"""Stable per-installation identity. No secrets in the project manifest."""
import json
from pathlib import Path
import re

ROOT=Path(__file__).resolve().parents[1]
HOME=ROOT/'runtime'
META=HOME/'instance.json'

def info():
    return json.loads(META.read_text()) if META.exists() else {}

def project():
    name=info().get('project','sy-agent')
    if not re.fullmatch('[a-z][a-z0-9-]{1,25}',name):
        raise ValueError('项目名不合法')
    return name

def names():
    prefix='sy' if project()=='sy-agent' else project()
    return prefix+'-frappe_default',prefix+'-login',prefix+'-knowwork'

def command():
    return ['docker','compose','-p',project(),'-f',str(ROOT/'compose.yaml')]

def save(file,data,mode=0o600,owner=None):
    import os,tempfile
    path=Path(file)
    path.parent.mkdir(parents=True,exist_ok=True)
    if not isinstance(data,(str,bytes)):
        data=json.dumps(data,ensure_ascii=False,indent=2)+'\n'
    if isinstance(data,str):
        data=data.encode()
    if path.is_symlink():
        raise ValueError('拒绝覆盖配置链接')
    if path.is_file() and path.read_bytes()==data:
        return
    with tempfile.NamedTemporaryFile(dir=path.parent,delete=False) as f:
        f.write(data)
        if owner is not None:os.fchown(f.fileno(),owner,0)
        os.fchmod(f.fileno(),mode)
    os.replace(f.name,path)

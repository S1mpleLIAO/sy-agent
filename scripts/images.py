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
KW = HOME / 'knowwork'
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


def digest_tree(root):
    sha=hashlib.sha256()
    for p in sorted(root.rglob('*')):
        if p.is_symlink():
            raise ValueError('镜像上下文不接受链接 '+str(p.relative_to(root)))
        if p.is_file():
            sha.update(str(p.relative_to(root)).encode()+b'\0')
            sha.update(hashlib.sha256(p.read_bytes()).digest())
    return sha.hexdigest()


def build(role, context, base, repo):
    file=ROOT/'docker/knowwork'/(role+'.Dockerfile')
    rev=locks(ROOT)['knowwork']['revision']
    fingerprint=hashlib.sha256(file.read_bytes()+rev.encode()+digest_tree(context).encode()+
                               DEPS[base]['digest'].encode()).hexdigest()
    tag='sy-agent/knowwork-'+repo+':src-'+fingerprint[:16]
    if inspect(tag) is None:
        run('docker','build','--network','none','--pull=false','-f',file,'--build-arg',
            'BASE='+dependency(base),'--label','org.opencontainers.image.revision='+rev,
            '--label','io.senyuan.source='+fingerprint,'-t',tag,context)
    return tag


def server_images(assembly):
    """The wheel entry point belongs to the API. The socket guard gets no member extension."""
    with tempfile.TemporaryDirectory(dir=assembly) as t:
        root=Path(t)
        src=assembly/'knowwork/src'
        backend=root/'backend'
        shutil.copytree(src/'server/src/knowwork_server',backend/'python/knowwork_server')
        ext=backend/'extension'
        shutil.copytree(assembly/'knowwork/extension/sy_kw',ext/'sy_kw')
        import tomllib
        meta=tomllib.loads((assembly/'knowwork/extension/pyproject.toml').read_text())['project']
        info=ext/('sy_kw-'+meta['version']+'.dist-info')
        info.mkdir()
        (info/'METADATA').write_text('Metadata-Version: 2.1\nName: sy-kw\nVersion: '+meta['version']+'\n')
        entry=meta['entry-points']['knowwork.extensions']
        (info/'entry_points.txt').write_text('[knowwork.extensions]\n'+''.join(f'{k} = {v}\n' for k,v in entry.items()))
        server=build('server',backend,'server','server')
        run('docker','run','--rm','--network','none','--pull','never','-e','PYTHONPATH=/opt/sy-ext',
            '--entrypoint','python',server,'-c',
            'import knowwork_server,sy_kw;from importlib.metadata import entry_points;'
            'assert any(p.name=="sy-procurement" and p.load() for p in entry_points(group="knowwork.extensions"))')
        host=root/'host'
        for directory in ('profile','plugins'):
            shutil.copytree(src/'runtime-host'/directory,host/'app'/directory)
        shutil.copyfile(src/'runtime-host/package.json',host/'app/package.json')
        shutil.copyfile(src/'deploy/runtime-host/deploy.patch.yml',host/'app/deploy.patch.yml')
        shutil.copyfile(src/'deploy/runtime-host/entrypoint.sh',host/'entrypoint.sh')
        (host/'entrypoint.sh').chmod(0o755)
        runtime=build('host',host,'runtime-host','host')
        return {'server':server,'host':runtime}


def web_image(assembly):
    dist=assembly/'knowwork/src/web/dist'
    with tempfile.TemporaryDirectory(dir=assembly) as t:
        web=Path(t)
        shutil.copytree(dist,web/'dist')
        return build('web',web,'gateway','web')


def cache_node(env):
    base=dependency('node')
    cache=KW/'cache'
    package=ROOT/'frameworks/knowwork/web'
    if (cache/'node_modules/.bin/esbuild').exists() and (cache/'package-lock.json').read_bytes()==(package/'package-lock.json').read_bytes():
        return
    with tempfile.TemporaryDirectory(dir=KW) as scratch:
        dep=Path(scratch)
        for name in ('package.json','package-lock.json'):
            shutil.copyfile(package/name,dep/name)
        run('docker','run','--rm','--pull','never','-e','https_proxy','-e','http_proxy',
            '-v',str(dep)+':/build','-w','/build',base,'npm','ci','--ignore-scripts',
            '--no-audit','--no-fund','--fetch-retries=2',env=env)
        cache.mkdir(exist_ok=True)
        prev=cache/'node_modules'
        if prev.exists():
            prev.rename(dep/'previous')
        (dep/'node_modules').rename(prev)
        shutil.copyfile(dep/'package-lock.json',cache/'package-lock.json')


def warm(root):
    for key in ('db','redis-queue','backend','postgres','rustfs','redis','sandbox'):
        dependency(key)
    for key in ('frappe','knowwork'):
        source(root,key)
    from topology import image
    if not (root/"runtime/frappe/compose.yaml").exists() or inspect(image()) is None:
        from upstream import build_frappe
        build_frappe(root)
    cache_node(os.environ.copy())

def web_assets(assembly):
    """Compile in the pinned Node toolchain, without credentials or public network."""
    web=assembly/'knowwork/src/web'
    cache=KW/'cache'
    if (web/'package-lock.json').read_bytes()!=(cache/'package-lock.json').read_bytes():
        raise ValueError('依赖缓存与前端锁不一致')
    run('cp','-a','--reflink=auto',cache/'node_modules',web/'node_modules')
    run('docker','run','--rm','--network','none','--pull','never','--cpus=3','-m','5g',
        '-v',str(assembly)+':/out','-v',str(ROOT/'scripts')+':/scripts:ro',
        dependency('node'),'bash','/scripts/build-web.sh','/out')
    return web/'dist'


def build_suite(assembly):
    images=server_images(assembly)
    web_assets(assembly)
    images['web']=web_image(assembly)
    images['revision']=locks(ROOT)['knowwork']['revision']
    return images


def overlay(images):
    from instance import names
    _,login,kw=names()
    worker={'image':images['server'],'environment':{
        'PYTHONPATH':'/opt/sy-ext','KNOWWORK_PLUGIN_HOST_IMAGE':images['host'],
        'KNOWWORK_PLUGIN_HOST_NETWORK':kw+'_host-link'}}
    services={s:{'image':images['server']} for s in ('bootstrap','model-gateway','sy-engine')}
    services['sy-engine']['environment']={'KNOWWORK_PLUGIN_HOST_IMAGE':images['host'],
                                        'KNOWWORK_PLUGIN_HOST_NETWORK':kw+'_host-link'}
    services.update(api=worker,worker=worker)
    services['runtime-host']={'image':images['host']}
    services['gateway']={'image':images['web']}
    text=yaml.safe_dump({'services':services},sort_keys=False)
    # Persist the web build inside the image. Keep runtime-specific TLS and routing binds.
    text+='    volumes: !override\n      - ../../../sso/auth.crt:/etc/nginx/sy-auth.crt:ro\n'
    text+='      - ./sy-default.conf:/etc/nginx/conf.d/default.conf:ro\n'
    text+='      - ./sy-embed.conf:/etc/nginx/conf.d/sy-embed.conf:ro\n'
    text+='networks:\n'
    for k in ('edge','backend','egress','host-link','sy-login'):
        name=login if k=='sy-login' else kw+'_'+k
        text+=f'  {k}: !override {{external: true, name: {name}}}\n'
    text+='volumes:\n'
    for k in ('db-secrets','dsh-data','host-secrets','pg-data','redis-data','rustfs-data','secrets'):
        text+=f'  {k}: !override {{external: true, name: {kw}_{k}}}\n'
    return text

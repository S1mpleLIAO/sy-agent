"""离线重建与现有目录同构的源码树。只允许写入全新的输出目录。"""
import argparse
import hashlib
import ipaddress
import json
import os
from pathlib import Path
import re
import shutil
import subprocess

ROOT = Path(__file__).resolve().parents[1]
KW = ROOT / 'extensions/knowwork'
LOCK = json.loads((KW / 'upstream.lock.json').read_text())
EXAMPLE = json.loads((ROOT / 'config/project.example.json').read_text())


def require(ok, explanation):
    if not ok:
        raise SystemExit(explanation)


def digest(path):
    with path.open('rb') as f:
        return hashlib.file_digest(f, 'sha256').hexdigest()


def verify_base(src, candidate=False):
    changes = []
    for path, expected in LOCK['base_files'].items():
        if not (src / path).is_file() or digest(src / path) != expected:
            changes.append(path)
    if changes:
        print('上游发生变化的定制点', *changes, sep='\n  ')
    require(candidate or not changes, '基础文件不匹配，请核对锁文件')
    for name in ['server', 'web']:
        apply(src, name, check=True)
    print('两组补丁均可应用。仍需检查行为、类型和接口兼容性。')
    return changes


def apply(src, name, check=False):
    env = {k:v for k,v in os.environ.items() if not k.startswith('GIT_')}
    env.update(GIT_CEILING_DIRECTORIES=str(src.parent), GIT_CONFIG_NOSYSTEM='1', GIT_CONFIG_GLOBAL=os.devnull)
    cmd = ['git', 'apply', '--whitespace=nowarn']
    if check:
        cmd.append('--check')
    subprocess.run(cmd + [str(KW / 'patches' / (name + '.patch'))], cwd=src, env=env, check=True)


def config(path):
    from integration import read
    from urllib.parse import urlsplit
    cfg = read(path or ROOT/'config/project.example.json')
    require(set(cfg)==set(EXAMPLE), '配置字段与样例不一致')
    require(cfg['versions']==EXAMPLE['versions'] and LOCK['version']==cfg['versions']['knowwork'], '请先核对版本锁和部署镜像')
    f, k = (urlsplit(cfg[n]) for n in ('frappe','knowwork'))
    require(f.scheme==k.scheme=='http' and f.hostname==k.hostname and f.port and k.port and f.port!=k.port,
            '本模板用于单机内网，两个入口需使用相同主机和不同 HTTP 端口')
    ipaddress.IPv4Address(f.hostname)
    return cfg


def assemble(archive,output,cfg,source_config):
    from urllib.parse import urlsplit
    from integration import render
    import yaml
    from app_registry import check_app, read_apps, render as render_compose, validate_services
    apps=read_apps(ROOT/'apps')
    require(not output.exists() and (not output.is_relative_to(ROOT) or output.is_relative_to(ROOT/'runtime/knowwork') and output.relative_to(ROOT/'runtime/knowwork').parts[0].startswith('.build-')), '输出需在仓库外的全新目录')
    output.mkdir(parents=True, mode=0o700)
    src=output/'knowwork/src'
    from upstream import checkout, locks
    require(locks(ROOT)["knowwork"]["sha256"] == LOCK["archive_sha256"], "KnowWork 上游锁文件不一致")
    checkout('knowwork', archive, src, ROOT)
    verify_base(src)
    for part in ['server','web']:
        apply(src,part)
    ignore=shutil.ignore_patterns('__pycache__','*.pyc','.pytest_cache','node_modules','*.local','*.env','*.pem','*.key','*.crt','*.log','*.db','*.dump','.git','sites','private','secrets','state','*.xlsx','*.xls')
    for folder, name in apps.items():
        source=ROOT/'apps'/folder
        check_app(source,name)
        target=output/'frappe'/folder
        # Use the same tracked and non-ignored file list as the release check.
        candidates=subprocess.check_output(['git','-C',str(ROOT),'ls-files','-z','--cached',
            '--others','--exclude-standard','--',f'apps/{folder}/']).decode().split('\0')
        for rel in set(filter(None,candidates)):
            file=ROOT/rel
            require(file.is_file() and not file.is_symlink() and file.resolve().is_relative_to(source.resolve()),
                    f'应用源码文件异常 {rel}')
            dest=output/'frappe'/Path(rel).relative_to('apps')
            dest.parent.mkdir(parents=True,exist_ok=True)
            shutil.copyfile(file,dest)
        check_app(target,name)
    for path,dst in [(ROOT/'docker/frappe',output/'frappe'),
                     (ROOT/'docker/knowwork',src/'deploy'),
                     (KW/'server',output/'knowwork/extension'),
                     (KW/'web/src',src/'web/sy/src')]:
        shutil.copytree(path,dst,dirs_exist_ok=True,ignore=ignore)
    shutil.copyfile(ROOT/'apps/apps.json',output/'frappe/apps.json')
    template=output/'frappe/compose.yaml.in'
    spec=render_compose(template.read_text(),apps)
    validate_services(spec,apps)
    (output/'frappe/compose.yaml').write_text(spec)
    template.unlink()
    for name in ['sy.html','tsconfig.sy.json','vite.sy.config.ts']:
        shutil.copyfile(KW/'web'/name,src/'web'/name)
    for dest,source in LOCK['shared'].items():
        shutil.copyfile(ROOT/source,src/dest)
    target=output/'knowwork/config'
    render(source_config or ROOT/'config/project.example.json',target)
    # Only deployment templates are rendered. No substitutions in application source.
    newserver=urlsplit(cfg['frappe']).hostname
    replacements={
        '192.0.2.10:18384':urlsplit(cfg['frappe']).netloc,
        '192.0.2.10:18385':urlsplit(cfg['knowwork']).netloc,
        '192.0.2.10':newserver,'192.0.2.20':cfg['client_ip'],
        EXAMPLE['sso_provider']:cfg['sso_provider'],EXAMPLE['client']:cfg['client'],
    }
    pattern=re.compile('|'.join(map(re.escape,sorted(replacements,key=len,reverse=True))))
    for p in (output/'frappe/compose.yaml',output/'frappe/access.conf',src/'deploy/sy-embed.conf',src/'deploy/sy-proxy.yml'):
        p.write_text(pattern.sub(lambda m:replacements[m[0]],p.read_text()))
    # A connection to a loopback-published port comes from the Docker bridge.
    # Never add these addresses for a LAN installation or an offline example.
    if ipaddress.IPv4Address(newserver).is_loopback and (ROOT/'runtime/instance.json').is_file():
        from instance import names
        net,_,prefix=names()
        for target,bridge in ((output/'frappe/access.conf',net),(src/'deploy/sy-embed.conf',prefix+'_edge')):
            raw=subprocess.check_output(['docker','network','inspect',bridge],text=True)
            gateway=ipaddress.IPv4Address(json.loads(raw)[0]['IPAM']['Config'][0]['Gateway'])
            target.write_text(target.read_text().replace('allow 127.0.0.1;',f'allow {gateway};\nallow 127.0.0.1;'))
    p=src/'deploy/sy-proxy.yml'
    spec=yaml.safe_load(p.read_text())
    for name in ('api','worker','sy-engine'):
        env=spec['services'][name]['environment']
        env.update(KNOWWORK_SANDBOX_DOCKER_ENABLED=str(cfg['sandbox']).lower(), KNOWWORK_PLUGIN_TRIAL=cfg['plugin_trial'])
    spec['services']['sy-engine']['environment']['SY_WORKSPACE']=cfg['workspace']
    p.write_text(yaml.safe_dump(spec,sort_keys=False))
    default=(src/'deploy/gateway/nginx.conf').read_text()
    start=default.index('    location ^~ /embed/ {')
    end=default.index('\n    }',start)
    block=default[start:end]
    require(block.count('try_files /index.html =404;')==1 and 'auth_request' in block and 'frame-ancestors' in block,'请复核上游嵌入网关')
    internal='map $arg_sy $sy_html { default /index.html; "1" /sy.html; }\n'+default[:start]+block.replace('try_files /index.html =404;', 'try_files $sy_html =404;')+default[end:]
    (src/'deploy/sy-default.conf').write_text(internal)
    print('已准备离线源码',output)
    print('尚未创建站点、写入业务数据库、构建镜像或启动服务。')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--archive', type=Path, help='锁定版本的 KnowWork 原始 tar.gz')
    parser.add_argument('--out', type=Path, help='尚不存在的新目录')
    parser.add_argument('--config', type=Path, help='本地配置，仅包含地址和标识')
    parser.add_argument('--check-base',type=Path,help='只检查指定的干净上游源码目录')
    args = parser.parse_args()
    if args.check_base:
        changed = verify_base(args.check_base.resolve(),candidate=True)
        raise SystemExit(2 if changed else 0)
    require(args.archive and args.out,'需同时指定 --archive 和 --out')
    assemble(args.archive,args.out.resolve(),config(args.config),args.config)


"""First-boot orchestration. Never infer a blank install from a stopped container."""
import fcntl
import ipaddress
import json
import os
from pathlib import Path
import re
import secrets
import subprocess
import tempfile
from urllib.parse import urlsplit


from app_registry import read_apps, live_spec, SITE, BENCH
from instance import ROOT, HOME, META, names, project, info, command, save
from images import dependency, run

import wk_stack as wk

F=HOME/'frappe'
SITES=F/'state/sites'
SITE_DIR=SITES/SITE
PRIVATE=SITE_DIR/'private'
CONFIG=HOME/'config/development.json'
RESOURCE='io.senyuan.instance'


def settings(path):
    from dotenv_sy import parse
    d=parse(path)
    for name in ('SY_SERVER_IP','SY_CLIENT_IP'):
        ip=ipaddress.IPv4Address(d[name])
        if ip.is_unspecified or ip.is_multicast or not ip.is_private:
            raise ValueError(name+' 必须为明确的内网或回环 IPv4 地址')
    if d['SY_SERVER_IP']=='127.0.0.1':
        raise ValueError('回环测试请使用 127.0.0.2，127.0.0.1 保留给宿主机管理入口')
    for k in ('SY_FRAPPE_PORT','SY_WEKNORA_PORT'):
        if not d[k].isdigit() or not 1024<=int(d[k])<=65535: raise ValueError(k+' 端口无效')
    if int(d['SY_FRAPPE_PORT'])==int(d['SY_WEKNORA_PORT']):
        raise ValueError('端口不能相同')
    if not re.fullmatch('[a-z][a-z0-9-]{1,25}',d['SY_PROJECT']):raise ValueError('项目名不合法')
    if not re.fullmatch(r'[\w.+-]+@[\w.-]+\.\w+',d['WEKNORA_ADMIN_EMAIL']):
        raise ValueError('请配置 WEKNORA_ADMIN_EMAIL')
    for k in ('FRAPPE_ADMIN_PASSWORD','WEKNORA_ADMIN_PASSWORD'):
        if d[k] and not 14<=len(d[k])<=96:raise ValueError(k+' 建议使用 14 至 96 位强口令，或留空自动生成')
    if d['SY_PROXY']:
        u=urlsplit(d['SY_PROXY'])
        if u.scheme not in ('http','https') or not u.hostname or u.username or u.password or u.query or u.fragment or u.path not in ('','/'):
            raise ValueError('SY_PROXY 仅支持无认证的 HTTP(S) 代理地址')
    pw=d['WEKNORA_ADMIN_PASSWORD']
    if pw and (len(pw.encode())>32 or not all(re.search(r,pw) for r in ('[A-Z]','[a-z]','[0-9]','[^a-zA-Z0-9]'))):
        raise ValueError('助手口令需含大小写、数字和特殊字符，最多 32 字节，建议留空自动生成')
    if not all(d[k] for k in ('DEEPSEEK_API_KEY','SILICONFLOW_API_KEY','SY_MODEL')):
        raise ValueError('请配置对话模型及两个服务的密钥')
    return d

def configure(d):
    if d.get('SY_PROXY'):
        os.environ.update(https_proxy=d['SY_PROXY'],http_proxy=d['SY_PROXY'],SY_HTTPS_PROXY=d['SY_PROXY'])


def only_new(path,content,mode=0o600,uid=None):
    if not path.exists():
        save(path,content,mode,uid)


def resources(meta):
    net=names()[0]
    for kind,nameset in [('network',[net])]:
        for name in nameset:
            check=subprocess.run(['docker',kind,'inspect',name],capture_output=True)
            if check.returncode==0:
                labels=json.loads(check.stdout)[0].get('Labels') or {}
                if labels.get(RESOURCE)!=meta['id']:
                    raise ValueError(f'{name} 已存在且不属于本实例，拒绝接管')
                continue
            opts=['--label',RESOURCE+'='+meta['id']]
            run('docker',kind,'create',*opts,name,stdout=subprocess.DEVNULL)


def readable_sources():
    # The image runs as uid 1000, gid 0. Handle root checkouts made with umask 077.
    paths={ROOT/'docker/group.py',ROOT/'docker/frappe/redis.sh'}
    for app in read_apps(ROOT/'apps'):
        folder=ROOT/'apps'/app
        files=subprocess.check_output(['git','-C',ROOT,'ls-files','-z','--cached','--others',
            '--exclude-standard','--',folder.relative_to(ROOT)])
        for rel in files.split(b'\0'):
            if not rel:continue
            path=ROOT/os.fsdecode(rel)
            while path!=folder.parent:
                paths.add(path)
                path=path.parent
    for path in sorted(paths):
        if path.is_symlink() or not path.resolve().is_relative_to(ROOT):
            raise ValueError('请移除源码链接 '+str(path))
        st=path.stat()
        mask=5 if path.is_dir() else 4
        shift=6 if st.st_uid==1000 else 3 if st.st_gid==0 else 0
        if (st.st_mode>>shift)&mask==mask:continue
        if st.st_uid==st.st_gid==0 and 'system.posix_acl_access' not in os.listxattr(path) and (path.is_dir() or st.st_nlink==1):
            path.chmod((st.st_mode&0o777)|(mask<<3))
        else:
            raise ValueError('请为容器用户 1000 提供读取权限 '+str(path))

def private_files(d,meta):
    import shlex
    for sub in ('config','frappe/secrets','weknora/admin'):
        (HOME/sub).mkdir(parents=True,exist_ok=True,mode=0o700)
    for path,uid,mode in [(F/'state/db',999,0o750),(F/'state/queue',999,0o750),
                         (F/'state/logs',1000,0o775),(SITES,1000,0o775)]:
        if not path.exists():
            path.mkdir(parents=True)
            path.chmod(mode)
            os.chown(path,uid,0)
    only_new(F/'secrets/administrator',d['FRAPPE_ADMIN_PASSWORD'] or secrets.token_urlsafe(28))
    only_new(F/'secrets/db_root',secrets.token_urlsafe(36),0o400,999)
    only_new(wk.WK/'admin/login.txt',d['WEKNORA_ADMIN_EMAIL']+'\n'+(d['WEKNORA_ADMIN_PASSWORD'] or 'Sw9!'+secrets.token_urlsafe(20))+'\n')
    only_new(HOME/'config/backup.json',(ROOT/'docker/continuity/backup.example.json').read_bytes())
    only_new(HOME/'proxy.sh',''.join('export '+k+'='+shlex.quote(d['SY_PROXY'])+'\n' for k in ['https_proxy','http_proxy']) if d['SY_PROXY'] else '# 未配置代理\n')
    if d['DEEPSEEK_API_KEY']:
        only_new(HOME/'config/deepseek.key',d['DEEPSEEK_API_KEY'])
        only_new(SITES/'.sy-query-provider',d['DEEPSEEK_API_KEY'],0o600,1000)
    template=(ROOT/'docker/frappe/routing/frappe.conf.template').read_text()
    web,marker,_=template.partition('# No published port.')
    if not marker or 'listen 8443' in web:raise ValueError('请复核网关模板')
    save(F/'routing/frappe.conf.template',web,0o644)
    if not (SITES/'assets').is_symlink():
        (SITES/'assets').symlink_to(BENCH+'/assets')
    common=dict(chromium_path='/usr/lib/chromium/chromium-headless-shell',db_host='db',db_port=3306,default_site=SITE,
                redis_cache='redis://redis-cache:6380',redis_queue='redis://redis-queue:6379',redis_socketio='redis://redis-queue:6379',
                serve_default_site=True,socketio_port=9000,webserver_host='backend',webserver_port=8000)
    only_new(SITES/'common_site_config.json',common,0o644,1000)
    only_new(SITES/'apps.txt','\n'.join(['frappe',*read_apps(ROOT/'apps').values()])+'\n',0o644,1000)
    cfg={k:meta[k] for k in ('frappe','weknora','client_ip')}
    cfg.update(upload_mb=10,assistant=False)
    only_new(CONFIG,cfg)
    save(F/'access.conf',''.join(f'allow {ip};\n' for ip in sorted({d['SY_CLIENT_IP'],d['SY_SERVER_IP'],'127.0.0.1'}))+'deny all;\n',0o644)
    save(F/'compose.yaml',live_spec(ROOT,read_apps(ROOT/'apps')))

def compose(*args,**kwargs):
    return run(*command(),'--progress','quiet',*args,**kwargs)


def up(*roles,force=False):
    compose('up','-d','--wait','--wait-timeout','300','--pull','never','--no-build',
            *(['--force-recreate','--no-deps'] if force else []),*roles)


def site(op,**values):
    args=['exec','-T'] if op!='install' else ['run','--rm','--no-deps','-T']
    # Pass secrets via stdin. A failed new-site is never retried with --force.
    cmd=[*command(),'--progress','quiet',*args,'-w',BENCH+'/sites','backend',BENCH+'/env/bin/python','-B','-c',
         (ROOT/'scripts/site_setup.py').read_text()]
    res=subprocess.run(cmd,input=json.dumps(dict(op=op,**values)),text=True,capture_output=True)
    if res.returncode:
        save(HOME/'site-error.log',res.stderr[-7000:].replace(values.get('password') or '---','***').replace(values.get('root') or '---','***'))
        raise ValueError('站点初始化失败 '+op+'，请检查 runtime/site-error.log')
    return next((json.loads(l[10:]) for l in res.stdout.splitlines() if l.startswith('SY_RESULT ')),{})


def create_site():
    print('初始化 Frappe 站点和业务应用',flush=True)
    up('db','redis-queue')
    if not (SITE_DIR/'site_config.json').exists():
        site('install',root=(F/'secrets/db_root').read_text().strip(),password=(F/'secrets/administrator').read_text().strip())
    up('backend')
    apps=read_apps(ROOT/'apps')
    def bench(*args):
        return compose('exec','-T','backend','bench','--site',SITE,*args,stdout=subprocess.PIPE).stdout
    registered=json.loads(bench('list-apps','--format','json'))[SITE]
    for name in apps.values():
        if name not in registered:
            bench('install-app',name)
    bench('set-config','host_name',info()['frappe'])
    bench('set-config','developer_mode','0','--parse')
    site('localize')
    bench('clear-cache')
    site('verify',apps=list(apps.values()))


def ensure(root):
    if info().get('ready'):
        return
    if not META.exists() and ((SITE_DIR/'site_config.json').exists() or wk.WK.joinpath('.env').exists() or (F/'state/db').exists()):
        raise ValueError('发现已有站点或数据，禁止按空站初始化')
    from agent_snapshot import read as read_profile
    read_profile()
    if os.geteuid()!=0:raise ValueError('首次安装需要在 Linux 主机使用 root 设置容器目录权限')
    path=ROOT/'.env'
    if not path.is_file() or path.is_symlink():raise ValueError('请先按 .env.example 配置项目根目录的 .env')
    import platform
    import socket
    import shutil
    if platform.machine()!='x86_64' or not Path('/run/systemd/system').is_dir():
        raise ValueError('首次部署需要 x86_64 Linux 和 systemd')
    for name in ('docker','curl','git','systemctl'):
        if not shutil.which(name):raise ValueError('缺少命令 '+name)
    from wk_api import API
    path.chmod(0o600)
    d=settings(path)
    configure(d)
    HOME.mkdir(exist_ok=True,mode=0o700)
    with (HOME/'.install.lock').open('a') as guard:
        fcntl.flock(guard,fcntl.LOCK_NB|fcntl.LOCK_EX)
        if info().get('ready'):return
        ip=d['SY_SERVER_IP']
        public={'project':d['SY_PROJECT'],'frappe':'http://'+ip+':'+d['SY_FRAPPE_PORT'],
                'weknora':'http://'+ip+':'+d['SY_WEKNORA_PORT'],'client_ip':d['SY_CLIENT_IP']}
        if not META.exists():
            for key in ('SY_FRAPPE_PORT','SY_WEKNORA_PORT'):
                with socket.socket() as sock:sock.bind((ip,int(d[key])))
            prefix='sy' if d['SY_PROJECT']=='sy-agent' else d['SY_PROJECT']
            for name in (d['SY_PROJECT'],prefix+'-weknora'):
                for cmd in (['ps','-aq'],['volume','ls','-q'],['network','ls','-q']):
                    if subprocess.check_output(['docker',*cmd,'--filter','label=com.docker.compose.project='+name]).strip():
                        raise ValueError('该 Docker 项目已有资源，拒绝接管')
            save(META,dict(public,id=secrets.token_hex(16),ready=False))
        meta=info()
        if any(meta.get(k)!=v for k,v in public.items()):
            raise ValueError('已有初始化记录，请保持项目名和站点地址不变')
        if (SITE_DIR/'site_config.json').exists() and not (F/'state/db/ibdata1').exists():
            raise ValueError('缺少站点数据库，请恢复原挂载')
        if (wk.WK/'admin/owner-created').exists():
            wk.require_volumes()
        print('核对依赖与上游源码',flush=True)
        from upstream import build_frappe
        from topology import image
        from images import inspect, workbench_tool
        from manage import workbench
        readable_sources()
        dependency('node')
        workbench_tool()
        with tempfile.TemporaryDirectory(dir=HOME) as tmp:
            save(ROOT/'apps/procurement/senyuan/public/workbench.js',workbench(Path(tmp)).read_bytes(),0o644)
        wk.build()
        if inspect(image()) is None:build_frappe(ROOT)
        else:
            from upstream import source
            source(ROOT,'frappe')
        for key in ('db','redis-queue'):dependency(key)
        save(HOME/'images.json',dict(frappe=image(),weknora=wk.tags()))
        private_files(d,meta)
        resources(meta)
        create_site()
        from provision import provision
        provision(d)
        site('verify',apps=list(read_apps(ROOT/'apps').values()))
        save(META,dict(meta,ready=True))
        print('首装完成。站点和工作区已绑定。',flush=True)

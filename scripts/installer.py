"""First-boot orchestration. Never infer a blank install from a stopped container."""
import fcntl
import ipaddress
import json
import os
from pathlib import Path
import re
import secrets
import shutil
import subprocess
import tempfile
from urllib.parse import urlsplit

import yaml

from app_registry import read_apps, live_spec, SITE, BENCH
from instance import ROOT, HOME, META, names, project, info, command, save
from images import KW, warm, overlay, build_suite, inspect, run

F=HOME/'frappe'
D=KW/'src/deploy'
SITES=F/'state/sites'
SITE_DIR=SITES/SITE
PRIVATE=SITE_DIR/'private'
CONFIG=HOME/'config/development.json'
IMAGES=HOME/'images.json'
SSO=HOME/'sso'
EXAMPLE=json.loads((ROOT/'config/project.example.json').read_text())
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
    for k in ('SY_FRAPPE_PORT','SY_KNOWWORK_PORT'):
        if not d[k].isdigit() or not 1024<=int(d[k])<=65535: raise ValueError(k+' 端口无效')
    if int(d['SY_FRAPPE_PORT'])==int(d['SY_KNOWWORK_PORT']):
        raise ValueError('端口不能相同')
    if not re.fullmatch('[a-z][a-z0-9-]{1,25}',d['SY_PROJECT']):raise ValueError('项目名不合法')
    if not re.fullmatch(r'[\w.+-]+@[\w.-]+\.\w+',d['KNOWWORK_ADMIN_EMAIL']):
        raise ValueError('请配置 KNOWWORK_ADMIN_EMAIL')
    for k in ('FRAPPE_ADMIN_PASSWORD','KNOWWORK_ADMIN_PASSWORD'):
        if d[k] and not 14<=len(d[k])<=96:raise ValueError(k+' 建议使用 14 至 96 位强口令，或留空自动生成')
    if d['SY_PROXY']:
        u=urlsplit(d['SY_PROXY'])
        if u.scheme not in ('http','https') or not u.hostname or u.username or u.password or u.query or u.fragment or u.path not in ('','/'):
            raise ValueError('SY_PROXY 仅支持无认证的 HTTP(S) 代理地址')
    if d['SY_HOST_SUBNET']:
        n=ipaddress.ip_network(d['SY_HOST_SUBNET'])
        if n.version!=4 or n.prefixlen!=24 or not n.is_private or n.is_loopback:
            raise ValueError('SY_HOST_SUBNET 需要未使用的私有 IPv4 /24')
    return d


def configure(d):
    if d.get('SY_PROXY'):
        os.environ.update(https_proxy=d['SY_PROXY'],http_proxy=d['SY_PROXY'],SY_HTTPS_PROXY=d['SY_PROXY'])


def read(path):
    return json.loads(path.read_text())


def only_new(path,content,mode=0o600,uid=None):
    if not path.exists():
        save(path,content,mode,uid)


def allocate(d):
    """Reserve a distinct subnet for the restricted host link."""
    ids=subprocess.check_output(['docker','network','ls','-q'],text=True).split()
    used=[]
    if ids:
        nets=json.loads(subprocess.check_output(['docker','network','inspect',*ids]))
        used=[ipaddress.ip_network(addr['Subnet'],strict=False) for v in nets
              for addr in v.get('IPAM',{}).get('Config') or [] if addr.get('Subnet') and ':' not in addr['Subnet']]
    if shutil.which('ip'):
        routes=json.loads(subprocess.check_output(['ip','-j','-4','route','show']))
        used.extend(ipaddress.ip_network(r['dst'],strict=False) for r in routes if r.get('dst') not in ('default',None))
    opts=[d['SY_HOST_SUBNET']] if d['SY_HOST_SUBNET'] else [f'172.30.{n}.0/24' for n in range(240,20,-1)]
    for v in opts:
        if not any(ipaddress.ip_network(v).overlaps(m) for m in used):
            return v
    raise ValueError('请用 SY_HOST_SUBNET 选择未占用的网段')


def resources(meta):
    net,login,prefix=names()
    for kind,nameset in [('network',[net,login,*[prefix+'_'+k for k in ('backend','edge','egress','host-link')]]),
                         ('volume',[prefix+'_'+k for k in ('db-secrets','dsh-data','host-secrets','pg-data','redis-data','rustfs-data','secrets')])]:
        for name in nameset:
            check=subprocess.run(['docker',kind,'inspect',name],capture_output=True)
            if check.returncode==0:
                labels=json.loads(check.stdout)[0].get('Labels') or {}
                if labels.get(RESOURCE)!=meta['id']:
                    raise ValueError(f'{name} 已存在且不属于本实例，拒绝接管')
                continue
            opts=['--label',RESOURCE+'='+meta['id']]
            if name in (login,prefix+'_backend',prefix+'_host-link'):
                opts+=['--internal']
            if name==prefix+'_host-link':opts+=['--subnet',meta['subnet']]
            run('docker',kind,'create',*opts,name,stdout=subprocess.DEVNULL)


def private_files(d,meta):
    import shlex
    for sub in ('config','frappe/secrets','frappe/bootstrap','sso','knowwork/config','knowwork/var','knowwork/src'):
        (HOME/sub).mkdir(parents=True,exist_ok=True,mode=0o700)
    for path,uid,mode in [(F/'state/db',999,0o750),(F/'state/queue',999,0o750),
                         (F/'state/logs',1000,0o775),(SITES,1000,0o775),(KW/'var/engine',10001,0o700)]:
        if not path.exists():
            path.mkdir(parents=True)
            path.chmod(mode)
            os.chown(path,uid,0 if uid!=10001 else 10001)
    only_new(F/'secrets/administrator',d['FRAPPE_ADMIN_PASSWORD'] or secrets.token_urlsafe(28))
    only_new(F/'secrets/db_root',secrets.token_urlsafe(36),0o400,999)
    only_new(KW/'admin.json',dict(email=d['KNOWWORK_ADMIN_EMAIL'],password=d['KNOWWORK_ADMIN_PASSWORD'] or secrets.token_urlsafe(30),name='森远管理员'))
    only_new(HOME/'config/backup.json',(ROOT/'docker/continuity/backup.example.json').read_bytes())
    only_new(HOME/'proxy.sh',''.join('export '+k+'='+shlex.quote(d['SY_PROXY'])+'\n' for k in ['https_proxy','http_proxy']) if d['SY_PROXY'] else '# 未配置代理\n')
    if d['DEEPSEEK_API_KEY']:
        only_new(HOME/'config/deepseek.key',d['DEEPSEEK_API_KEY'])
        only_new(SITES/'.sy-query-provider',d['DEEPSEEK_API_KEY'],0o600,1000)
    if not (SSO/'auth.crt').exists():
        run('openssl','req','-x509','-newkey','rsa:3072','-nodes','-days','825','-subj','/CN=sy-frappe-auth',
            '-addext','subjectAltName=DNS:sy-frappe-auth','-keyout',SSO/'auth.key','-out',SSO/'auth.crt',stderr=subprocess.DEVNULL)
    os.chown(SSO/'auth.key',1000,0)
    (SSO/'auth.key').chmod(0o600)
    (SSO/'auth.crt').chmod(0o644)
    import ssl
    ca=Path(ssl.get_default_verify_paths().cafile or '/etc/ssl/certs/ca-certificates.crt')
    only_new(SSO/'trusted.pem',ca.read_bytes()+b'\n'+(SSO/'auth.crt').read_bytes(),0o644)
    if not (SITES/'assets').is_symlink():
        (SITES/'assets').symlink_to(BENCH+'/assets')
    common=dict(chromium_path='/usr/lib/chromium/chromium-headless-shell',db_host='db',db_port=3306,default_site=SITE,
                redis_cache='redis://redis-cache:6380',redis_queue='redis://redis-queue:6379',redis_socketio='redis://redis-queue:6379',
                serve_default_site=True,socketio_port=9000,webserver_host='backend',webserver_port=8000)
    only_new(SITES/'common_site_config.json',common,0o644,1000)
    only_new(SITES/'apps.txt','\n'.join(['frappe',*read_apps(ROOT/'apps').values()])+'\n',0o644,1000)
    cfg={**EXAMPLE,'frappe':meta['frappe'],'knowwork':meta['knowwork'],'client_ip':meta['client_ip'],
         'oauth_callback':meta['knowwork']+'/api/auth/sso/'+EXAMPLE['sso_provider']+'/callback'}
    only_new(CONFIG,cfg)
    D.mkdir(parents=True,exist_ok=True)
    if not (D/'.env').exists():
        env=(ROOT/'frameworks/knowwork/deploy/.env.example').read_text()
        values=dict(COMPOSE_FILE='docker-compose.yml:sy-proxy.yml',KNOWWORK_BIND_ADDRESS='127.0.0.1',
                    KNOWWORK_PORT=str(urlsplit(meta['knowwork']).port),KNOWWORK_PUBLIC_BASE_URL=meta['knowwork'],
                    KNOWWORK_HOST_LINK_SUBNET=meta['subnet'],KNOWWORK_API_HOST_LINK_IP=str(ipaddress.ip_network(meta['subnet'])[10]),
                    KNOWWORK_RUSTFS_ACCESS_KEY=secrets.token_hex(12),KNOWWORK_RUSTFS_SECRET_KEY=secrets.token_hex(20),
                    KNOWWORK_VOLUME_PREFIX=names()[2],COMPOSE_PROJECT_NAME=meta['project'])
        for key,value in values.items():
            env,count=re.subn('^'+key+'=.*$',lambda m:key+'='+value,env,flags=re.M)
            if not count: env+='\n'+key+'='+value+'\n'
        save(D/'.env',env)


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


def assembly(path):
    import assemble
    assemble.assemble(KW/'knowwork.tar.gz',path,assemble.config(CONFIG),CONFIG)


def render(a,images,initial=False):
    from live_config import configs
    fr,kw=configs(a,images['server'],ROOT)
    if initial:
        src=a/'knowwork/src/deploy'
        for name in ['backup.sh','restore.sh','docker-compose.yml']:
            only_new(D/name,(src/name).read_bytes(),0o755 if name.endswith('.sh') else 0o644)
        if not (D/'postgres').exists():shutil.copytree(src/'postgres',D/'postgres')
        for name in ['sy-default.conf','sy-embed.conf']:
            save(D/name,(src/name).read_bytes(),0o644)
        save(F/'access.conf',(a/'frappe/access.conf').read_bytes(),0o644)
        save(KW/'config/targets.json',(a/'knowwork/config/targets.json').read_bytes(),0o644)
        if PRIVATE.exists():
            save(PRIVATE/'sy-settings.json',(a/'knowwork/config/sy-settings.json').read_bytes(),0o600,1000)
    save(F/'compose.yaml',fr)
    save(D/'sy-proxy.yml',kw)
    save(D/'sy-images.yml',overlay(images))
    save(IMAGES,images)
    compose('config','-q')


def packages(a):
    if IMAGES.exists():
        saved=read(IMAGES)
        if all(inspect(saved[key]) is not None for key in ('host','server','web')):
            return saved
    result=build_suite(a)
    # Install the bundle just compiled from this checkout, also on the first boot.
    app=Path('procurement/senyuan/public/workbench.js')
    save(ROOT/'apps'/app, (a/'frappe'/app).read_bytes(), 0o644)
    save(IMAGES,result)
    return result


def check_site():
    """Never let an existing installation create an empty replacement database."""
    required=(F/'state/db/ibdata1',SITE_DIR/'site_config.json',SITES/'apps.txt',
              PRIVATE/'sy-settings.json',PRIVATE/'sy-assistant.json',
              CONFIG, IMAGES, D/'.env', D/'sy-images.yml', SSO/'auth.key', SSO/'auth.crt')
    for path in required:
        if not path.is_file() or not path.stat().st_size:
            raise ValueError(f'原站文件缺失 {path.relative_to(HOME)}，请核对挂载或恢复备份')
    meta,config=info(),read(CONFIG)
    if any(meta[k]!=config[k] for k in ('frappe','knowwork','client_ip')):
        raise ValueError('当前站点入口与初始化记录不一致，请复核配置')


def ensure(root):
    if info().get('ready'):
        check_site()
        return
    if not META.exists() and ((SITE_DIR/'site_config.json').exists() or (D/'.env').exists() or (F/'state/db').exists()):
        raise ValueError('发现已有站点或数据，禁止按空站初始化')
    if os.geteuid()!=0:raise ValueError('首次安装需要在 Linux 主机使用 root 设置容器目录权限')
    path=ROOT/'.env'
    if not path.is_file() or path.is_symlink():raise ValueError('请先按 .env.example 配置项目根目录的 .env')
    path.chmod(0o600)
    d=settings(path)
    configure(d)
    HOME.mkdir(exist_ok=True,mode=0o700)
    with (HOME/'.install.lock').open('a') as guard:
        fcntl.flock(guard,fcntl.LOCK_NB|fcntl.LOCK_EX)
        if info().get('ready'):return check_site()
        ip=d['SY_SERVER_IP']
        public={'project':d['SY_PROJECT'],'frappe':'http://'+ip+':'+d['SY_FRAPPE_PORT'],
                'knowwork':'http://'+ip+':'+d['SY_KNOWWORK_PORT'],'client_ip':d['SY_CLIENT_IP']}
        if not META.exists():
            if subprocess.check_output(['docker','ps','-aq','--filter','label=com.docker.compose.project='+d['SY_PROJECT']]).strip():
                raise ValueError('该 Docker 项目已有容器，拒绝接管')
            save(META,dict(public,subnet=allocate(d),id=secrets.token_hex(16),ready=False))
        meta=info()
        if any(meta[k]!=v for k,v in public.items()):
            raise ValueError('已有初始化记录，请保持项目名和站点地址不变')
        print('核对依赖与上游源码',flush=True)
        warm(ROOT)
        private_files(d,meta)
        resources(meta)
        with tempfile.TemporaryDirectory(dir=KW,prefix='.build-') as temp:
            a=Path(temp)/'assembly'
            assembly(a)
            images=packages(a)
            render(a,images,initial=True)
        create_site()
        up('frontend','api','gateway')
        from provision import provision
        provision(d)
        with tempfile.TemporaryDirectory(dir=KW,prefix='.build-') as temp:
            a=Path(temp)/'assembly'
            assembly(a)
            render(a,images,initial=True)
        for group in [('sy-engine',),('api',),('gateway',)]:
            up(*group,force=True)
        up()
        site('verify',apps=list(read_apps(ROOT/'apps').values()))
        save(META,dict(meta,ready=True))
        print('首装完成。站点和工作区已绑定。',flush=True)

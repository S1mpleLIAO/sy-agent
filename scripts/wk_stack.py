"""Use the original compose namespaces so attaching the stack never changes the volumes."""
from pathlib import Path
import os, json, subprocess, re
import im_plugins
from urllib.parse import urlsplit
from instance import ROOT, HOME, save, project, names
from upstream import source, locks

WK=HOME/'weknora'
EXT=ROOT/'extensions/weknora'
BUILD=ROOT/'docker/weknora'
SERVICES=('app','docreader','frontend')
WK_GROUP=(*SERVICES,'redis','postgres','wk-procure','wk-skill-gate')
def command():return ['docker','compose','--project-name',names()[2],'--project-directory',str(WK),
     '--env-file',str(WK/'.env'),'-f',str(WK/'compose.yaml')]

def run(*args,**kw):
    subprocess.run(args,check=True,stdin=subprocess.DEVNULL,**kw)

def tags():
    rev=locks(ROOT)['weknora']['revision'][:12]
    from im_overlay import app_digest
    overlay=app_digest(ROOT)
    return {k:f"{project()}/weknora-{k}:source-"+(f"sy{overlay}-" if k=='app' else '')+rev for k in SERVICES}

def build(force=False):
    spec=locks(ROOT)['weknora']
    env=dict(os.environ,WK_BUILDER=project()+"/wk-builder:go126",VERSION=spec['version'],REVISION=spec['revision'])
    src=ROOT/'frameworks/weknora'
    env['WK_SOURCE']=str(src)
    if (HOME/'attendance/keys/token').is_file():
        attendance_image=project()+'/attendance:1'
        if force or subprocess.run(['docker','image','inspect',attendance_image],capture_output=True).returncode:
            run('docker','build','--network=host','--build-arg','https_proxy','--build-arg','http_proxy',
                '-t',attendance_image,ROOT/'extensions/attendance',env=env)
    todo=[]
    expected=tags()
    for key,image in expected.items():
        label=subprocess.run(['docker','image','inspect','--format','{{index .Config.Labels "org.opencontainers.image.revision"}}',image],capture_output=True,text=True)
        if force or label.returncode or label.stdout.strip()!=spec['revision']:
            todo.append(key)
    if todo or not src.is_dir():
        source(ROOT,'weknora')
    link=WK/'upstream'
    if not link.exists() and not link.is_symlink():
        link.symlink_to('../../frameworks/weknora',target_is_directory=True)
    if link.resolve()!=src.resolve():
        raise ValueError('工作区源码链接与项目不一致')
    def dockerfile(key,tag,context):
        run('docker','build','--network=host','--build-arg','https_proxy','--build-arg','http_proxy',
            '--build-arg','REVISION','-f',BUILD/(key+'.Dockerfile'),'-t',tag,context,env=env)
    if 'app' in todo:
        dockerfile('toolchain',env["WK_BUILDER"],BUILD)
        run('bash',BUILD/'compile.sh',env=env)
    for key in todo:
        ctx={'app':WK/'build/out','frontend':src/'frontend','docreader':src}[key]
        if expected != tags():
            raise ValueError('构建期间扩展文件发生变化，请重新构建')
        dockerfile(key,expected[key],ctx)
    return im_plugins.prepare()

def origin(url):
    u=urlsplit(url)
    if u.scheme not in ('http','https') or not u.hostname or u.username or u.password or not re.fullmatch(r'[a-zA-Z0-9.-]+(:[0-9]+)?',u.netloc) or u.path not in ('','/') or u.query or u.fragment:
        raise ValueError('请核对服务地址')
    return u.scheme+'://'+u.netloc

def reconcile():
    import yaml
    site=HOME/'frappe/state/sites/procurement.localhost'
    web=origin(json.loads((site/'private/sy-settings.json').read_text())['frappe'])
    wk=origin(json.loads((site/'site_config.json').read_text())['sy_weknora_origin'])
    p=WK/'procurement'
    for folder in (p,p/'guard',p/'frame'):
        folder.mkdir(exist_ok=True,parents=True)
        folder.chmod(0o755)
    import hashlib
    owner=(WK/'admin/login.txt').read_text().splitlines()[0].strip().lower()
    save(p/'owner.sha',hashlib.sha256(owner.encode()).hexdigest(),0o644)
    for rel in ('server.py','portal.py','bid_reader.py','frame/bid-reader.js','frame/bid-import.js','procurement_tools.py','guard/gate.py','frame/layout.css','frame/attendance.html',
                'frame/start.js','frame/portal.js','frame/console.html','frame/review.js','proxy.template','ops/members.py','ops/member_api.py','roles/procurement/role.json'):
        body=(EXT/rel).read_text().replace('__FRAPPE_ORIGIN__',web)
        if rel=='frame/bid-import.js':
            binding=HOME/'bid-jobs/settings.json'
            bid_kb=json.loads(binding.read_text())['kb'] if binding.is_file() else ''
            if bid_kb and not re.fullmatch('[a-f0-9-]{36}',bid_kb):raise ValueError('历史投标库标识无效')
            body=body.replace('__BID_KB__',bid_kb)
        if rel=='frame/portal.js':
            agent=HOME/'attendance/agent'
            aid=agent.read_text().strip() if agent.is_file() else ''
            if aid and not re.fullmatch('[a-f0-9-]{36}', aid):
                raise ValueError('考勤智能体标识无效')
            body=body.replace('__SY_KQ_AGENT__',aid)
        if rel=='ops/member_api.py':
            body=body.replace('http://127.0.0.1:18386',wk)
        if rel=='ops/members.py':
            body=body.replace('sy-agent-backend-1',project()+'-backend-1').replace('/run/sy-wk-members.token','/run/'+project()+'-wk-members.token')
        save(p/rel,body,0o644 if not rel.startswith(('ops/','roles/')) else 0o600)
    cfg=WK/'compose.yaml'
    data=yaml.safe_load(cfg.read_text())
    if data.get('name')!=names()[2] or set(data['services'])-{'wk-attendance','neo4j','wk-bid',im_plugins.SERVICE}!=set(WK_GROUP):
        raise ValueError('WeKnora 运行配置与当前版本不匹配')
    # Only export approved, immutable files. The original archive is never mounted.
    export_root=HOME/'bid-exports'
    export_root.mkdir(mode=0o750,exist_ok=True)
    mount='../bid-exports:/srv/bid-exports:ro'
    mounts=data['services']['wk-procure']['volumes']
    if mount not in mounts:
        mounts.append(mount)
    # The proxy template is a file bind mount; replacing the source alone leaves
    # the old inode in a running container. Recreate just these services on changes.
    for service,inputs in {
        'frontend':('proxy.template',),
        'wk-procure':('server.py','portal.py','procurement_tools.py','bid_reader.py')
    }.items():
        stamp=hashlib.sha256(b''.join((p/rel).read_bytes() for rel in inputs)).hexdigest()
        data['services'][service].setdefault('labels',{})['io.senyuan.config-version']=stamp
    for key,tag in tags().items():
        data['services'][key]['image']=tag
    from attendance_stack import attach
    attach(data,wk)
    import wk_graph
    wk_graph.attach(data)
    import bid_stack
    bid_stack.attach(data,tags()['docreader'])
    im_plugins.attach(data)
    save(cfg,yaml.safe_dump(data,sort_keys=False,width=420))
    run(*command(),'config','--quiet')

def require_volumes():
    import wk_graph
    for key in ('postgres-data','data-files') + (('neo4j-data',) if wk_graph.enabled() else ()):
        name=names()[2]+'_'+key
        res=subprocess.run(['docker','volume','inspect',name],capture_output=True)
        if res.returncode or (json.loads(res.stdout)[0].get('Labels') or {}).get('com.docker.compose.project')!=names()[2]:
            raise ValueError('缺少本站数据卷或归属不符，请恢复 '+name)

def check_instance():
    for p in [WK/'compose.yaml',WK/'.env',WK/'admin/proc.env',WK/'procurement/frame/settings.json',
              HOME/'frappe/compose.yaml',HOME/'frappe/state/sites/procurement.localhost/site_config.json']:
        if not p.is_file():
            raise ValueError('缺少站点私有文件，请先恢复站点配置、数据库和文件卷。缺少 '+str(p.relative_to(ROOT)))

def up(force=False):
    from installer import site
    check_instance()
    site('portal')
    version = build()
    reconcile()
    optional=['wk-attendance'] if (HOME/'attendance/keys/token').is_file() else []
    import bid_stack
    if bid_stack.enabled():optional.append('wk-bid')
    args=['--force-recreate'] if force else []
    run(*command(),'up','-d','--no-build','--pull','never','--wait','--wait-timeout','250',*args,
        *(['--no-deps','frontend','app','wk-procure','wk-skill-gate','docreader',im_plugins.SERVICE,*optional] if force else []))
    im_plugins.after_up(version)
    run('python3','-B','ops/members.py',cwd=WK/'procurement')

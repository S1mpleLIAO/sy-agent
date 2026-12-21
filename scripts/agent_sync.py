"""Backend-authoritative agent settings. No Git actions, re-provisioning or DB writes."""
from datetime import datetime, timezone
import fcntl
import json
from pathlib import Path
import re
import subprocess
import time
from urllib.parse import urlsplit

from instance import ROOT, HOME, info, project, save
from agent_snapshot import (PROFILE, STATE, changes, digest, keep, parse, publish, read, require)


def register(commands):
    for name, text in {
        'agent-sync':'从 WeKnora 同步采购助手配置到项目',
        'agent-export':'导出后台配置，显式处理本地冲突',
        'agent-check':'核对后台配置、技能就绪状态和项目快照',
        'agent-diff':'显示项目与后台的差异文件和摘要',
        'agent-import':'预览或显式恢复版本到后台',
        'agent-status':'查看最近同步时间及定时器状态',
        'agent-history':'列出本机保留的历史快照',
        'agent-enable':'安装并开启五分钟同步定时器',
        'agent-disable':'暂停自动同步，保留配置和快照',
    }.items():
        p=commands.add_parser(name,help=text)
        p.set_defaults(agent_command=True)
        if name=='agent-sync':
            p.add_argument('--timer',action='store_true',help='定时运行，不打印配置内容')
        if name=='agent-export':
            p.add_argument('--accept-live',action='store_true',help='保存本地版本并采用后台版本')
        if name=='agent-import':
            p.add_argument('--apply',action='store_true',help='按预览结果执行恢复')
            p.add_argument('--expect',help='预览返回的版本校验码')
            p.add_argument('--from-history',help='本机历史版本号，至少 12 位')


def unit():
    return project()+'-sync'


def enable_timer():
    require(re.fullmatch(r'/[a-zA-Z0-9_./-]+',str(ROOT)),'安装路径不适合 systemd')
    folder=Path('/etc/systemd/system')
    tag=f'# Managed by sy-agent agent-sync {ROOT}\n'
    units={
        'service':f"""[Unit]
Description=Export WeKnora procurement configuration to the project
After=docker.service
[Service]
Type=oneshot
WorkingDirectory={ROOT}
UMask=0077
ExecStart=/usr/bin/python3 -B scripts/manage.py agent-sync --timer
Environment=PYTHONPATH={HOME}/python
NoNewPrivileges=true
PrivateTmp=true
ProtectHome=true
ProtectSystem=strict
ReadWritePaths={PROFILE.parent} {STATE} /run/{unit()}
RuntimeDirectory={unit()}
RuntimeDirectoryMode=0700
RuntimeDirectoryPreserve=yes
TimeoutStartSec=210
""",
        'timer':"""[Unit]
Description=Sync purchasing agent settings every five minutes
[Timer]
OnActiveSec=20s
OnUnitInactiveSec=5min
AccuracySec=5s
[Install]
WantedBy=timers.target
"""}
    STATE.mkdir(mode=0o700,parents=True,exist_ok=True)
    PROFILE.parent.mkdir(mode=0o700,exist_ok=True)
    reload_needed=False
    for suffix, body in units.items():
        f=folder/(unit()+'.'+suffix)
        require(not f.is_symlink() and (not f.exists() or f.read_text().startswith(tag)),
                '发现不属于本站点的同名服务')
        if not f.exists() or f.read_text()!=tag+body:
            reload_needed |= f.exists()
            save(f,tag+body,0o644)
    if reload_needed:
        subprocess.run(['systemctl','daemon-reload'],check=True)
    subprocess.run(['systemctl','enable','--no-reload','--now',unit()+'.timer'],check=True)
    save(STATE/'timer-mode','on')


def on_start():
    if not (STATE/'timer-mode').exists() or (STATE/'timer-mode').read_text()!='off':
        enable_timer()


def api_client():
    from wk_api import API
    from wk_stack import origin
    path=HOME/'frappe/state/sites/procurement.localhost/site_config.json'
    url=origin(json.loads(path.read_text())['sy_weknora_origin'])
    registered=info()
    # Legacy sites predate the dedicated WeKnora origin in the instance manifest.
    if registered.get('weknora'):
        require(registered['weknora']==url,'助手地址与站点登记不一致')
    else:
        require(registered.get('existing') and urlsplit(origin(registered['frappe'])).hostname==urlsplit(url).hostname,
                '旧站点的助手地址必须与登记主机一致')
    api=API(url)
    folder=Path('/run')/unit()
    folder.mkdir(mode=0o700,exist_ok=True)
    require(not folder.is_symlink() and folder.stat().st_uid==0 and not folder.stat().st_mode&0o077,
            '同步运行目录权限异常')
    cache=folder/'session'
    if cache.exists() and 0<=time.time()-cache.stat().st_mtime<1800:
        api.token=cache.read_text()
        try:
            api.request('auth/me')
            return api
        except ValueError as error:
            if not str(error).endswith('401'):
                raise
            api=API(url)
    api.owner()
    save(cache,api.token)
    return api


def report(ok, reason, **extra):
    save(STATE/'status.json',dict(time=datetime.now(timezone.utc).astimezone().isoformat(timespec='seconds'),
                                  ok=ok,detail=reason,**extra))


def last_id(state):
    f=state/'last'
    return f.read_text().strip() if f.exists() else None


def synchronize(live, accept=False, folder=PROFILE, state=STATE):
    local=read(folder) if folder.exists() else {}
    current=digest(live)
    last=last_id(state)
    if local!=live:
        if local:
            require(accept or digest(local)==last,
                    '项目配置有独立改动，未覆盖。先运行 agent-diff，再选 agent-export --accept-live 或 agent-import')
            keep(local,state)
        keep(live,state)
        require((read(folder) if folder.exists() else {})==local,'同步期间项目文件发生变化，请重试')
        publish(folder,live)
    elif not (state/'history'/current).exists():
        keep(live,state)
    save(state/'last',current)
    return changes(local,live)


def historical(prefix):
    require(re.fullmatch('[a-f0-9]{12,64}',prefix),'历史编号不合法')
    versions=list((STATE/'history').glob(prefix+'*'))
    require(len(versions)==1,'找不到唯一历史版本')
    files=read(versions[0])
    require(digest(files)==versions[0].name,'历史版本校验失败')
    return files


def run(args):
    from agent_remote import capture, bindings, restore
    action=args.action
    api=api_client()
    refs=bindings()
    live=capture(api,refs)
    live_id=digest(live)
    if action in ('agent-sync','agent-export'):
        delta=synchronize(live,getattr(args,'accept_live',False))
        report(True,'已同步',version=live_id,changed=len(delta))
        print('后台 → 项目',live_id[:12],'变更文件',len(delta))
        return
    local=read()
    desired=historical(args.from_history) if getattr(args,'from_history',None) else local
    target=digest(desired)
    delta=changes(desired,live)
    print('后台版本',live_id[:12],'目标版本',target[:12],'差异文件',len(delta))
    for rel in delta:
        print(' ',rel)
    if action=='agent-diff':
        return
    if action=='agent-check':
        agent,mcp,rules=parse(live)
        print('已安装技能',len(agent['installed']),'已选',len(agent['skills']),'工具',len(rules),
              '审批',sum(r['require_approval'] for r in rules.values()))
        require(not delta,'后台与项目不一致')
        require(mcp['enabled'] and agent['settings']['mcp_selection_mode']=='selected'
                and all(r['enabled'] for r in rules.values())
                and all(agent['installed'][k] for k in agent['skills']), '采购工具或选定技能已停用')
        return
    require(action=='agent-import','无效操作')
    guard=live_id[:16]+'-'+target[:16]
    if not delta:
        print('内容一致，未写入后台')
        if local!=live or (STATE/'restore-pending').exists():
            print('确认采用后台配置后执行 agent-export --accept-live')
        return
    if not args.apply:
        print('只预览，未写入。恢复时追加 --apply --expect',guard)
        return
    require(args.expect==guard,'后台或目标版本已变化，请重新预览')
    keep(local)
    keep(live)
    keep(desired)
    # On partial failure, leave the known-good local snapshot intact.
    save(STATE/'restore-pending',live_id)
    restore(api,refs,desired,live)
    require(capture(api,refs)==desired,'恢复后校验不一致')
    require(read()==local,'恢复期间项目文件发生变化，后台已更新，请先核对')
    synchronize(desired,True)
    (STATE/'restore-pending').unlink()
    report(True,'已恢复',version=target,changed=len(delta))
    print('已恢复并核验',target[:12],'原版本',live_id[:12])


def execute(args):
    action=args.action
    STATE.mkdir(mode=0o700,parents=True,exist_ok=True)
    if action=='agent-status':
        f=STATE/'status.json'
        subprocess.run(['systemctl','is-active',unit()+'.timer'])
        print(f.read_text() if f.exists() else '尚未同步')
        if (STATE/'restore-pending').exists():
            print('上次恢复未完成，自动同步已暂停')
        return
    if action=='agent-history':
        for f in sorted((STATE/'history').glob('*'),key=lambda p:p.stat().st_mtime,reverse=True):
            if re.fullmatch('[0-9a-f]{64}',f.name):
                print(datetime.fromtimestamp(f.stat().st_mtime).astimezone().isoformat(timespec='seconds'),f.name[:16])
        return
    if action=='agent-disable':
        save(STATE/'timer-mode','off')
        subprocess.run(['systemctl','disable','--no-reload','--now',unit()+'.timer'],check=True)
        return
    require(info().get('ready'),'站点未完成初始化')
    if action=='agent-enable':
        return enable_timer()
    timer=getattr(args,'timer',False)
    try:
        with (HOME/'.deploy.lock').open('rb' if timer else 'a') as lock:
            fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
            pending=STATE/'restore-pending'
            if pending.exists() and action in ('agent-sync','agent-export'):
                require(getattr(args,'accept_live',False),'上次恢复未完成，先在后台核对并运行 agent-diff')
            run(args)
            if action=='agent-export' and getattr(args,'accept_live',False):
                pending.unlink(missing_ok=True)
    except BlockingIOError:
        if timer:
            print('部署或同步中，等待下次检查')
            return
        raise
    except Exception as exc:
        from requests import RequestException
        reason=(str(exc) if type(exc) is ValueError and not isinstance(exc,RequestException)
                else type(exc).__name__+'，请检查站点和工作区配置')
        if action in ('agent-sync','agent-export','agent-import'):
            report(False,reason)
        raise SystemExit('同步未完成，'+reason) from None

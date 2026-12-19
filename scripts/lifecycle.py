"""One Compose project for the existing site. Keep its networks and volumes external."""
import fcntl
import json
import subprocess

FRAPPE = ('db','redis-queue','backend','frontend')
KNOWWORK = ('postgres','redis','rustfs','model-gateway','runtime-host','sy-engine','api','gateway')
GROUPS = {'frappe':FRAPPE,'knowwork':KNOWWORK,'all':()}

def register(commands):
    for name, help_text in [('up','启动整个项目并等待健康检查'), ('stop','停止项目，保留数据和网络'),
                            ('restart','重启全部或一组服务'),('logs','查看最近的服务日志'),
                            ('sources','补全并验证锁定的框架源码'),('build-frappe','离线重建 Frappe 框架镜像')]:
        parser=commands.add_parser(name, help=help_text)
        parser.set_defaults(lifecycle=True)
        if name in ('logs','restart'):
            parser.add_argument('group',choices=list(GROUPS),nargs='?',default='all')
        if name=='logs':
            parser.add_argument('-f','--follow',action='store_true')

def execute(args, root, cmd):
    from upstream import source, build_frappe, locks
    from topology import image
    action=args.action
    def run(*options):
        progress = ["--progress", "quiet"] if options[0] in ("stop","up") else []
        subprocess.run([*cmd,*progress,*options],check=True,stdin=subprocess.DEVNULL)
    if action=='logs':
        run('logs','--tail','100',*(['--follow'] if args.follow else []),*GROUPS[args.group])
        return
    if action=='sources':
        for name in locks(root):
            source(root,name)
        return
    home=root/'runtime'
    if action=='up':
        from installer import ensure
        from instance import command
        ensure(root)
        cmd=command()
    if not (home/'knowwork/src/deploy/.env').is_file():
        raise ValueError('需先配置已有站点的私有运行目录')
    with (home/'knowwork/.deploy.lock').open('a') as lock:
        fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        if action=='build-frappe':
            return build_frappe(root)
        if action=='stop':
            run('stop')
            print('项目已停止。数据卷和网络已保留。')
            return
        spec=json.loads(subprocess.check_output([*cmd,'config','--format','json']))
        if set(spec['services']) != {*FRAPPE,*KNOWWORK,'bootstrap'}:
            raise ValueError('服务清单已变更，请复核分组和依赖')
        for service in spec['services'].values():
            for mount in service.get('volumes',[]):
                if mount['type']=='bind' and not (root/mount['source']).exists():
                    raise ValueError('挂载源缺失，已阻止空目录启动 '+mount['target'])
        from app_registry import live_spec, read_apps
        if live_spec(root, read_apps(root/'apps')) != (home/'frappe/compose.yaml').read_text():
            raise ValueError('Frappe 应用挂载与运行配置不一致，请先复核')
        common=json.loads((home/'frappe/state/sites/common_site_config.json').read_text())
        if not common['redis_cache'].endswith('redis-cache:6380'):
            raise ValueError('Frappe 缓存端口应为 6380')
        if subprocess.run(['docker','image','inspect',image()],stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL).returncode:
            build_frappe(root)
        group = GROUPS[getattr(args,'group','all')]
        if action=='restart':
            run('stop',*group)
        run('up','-d','--no-build','--pull','never','--wait','--wait-timeout','260',*group)
        print('启动检查通过。')
        summary(cmd)

def summary(cmd):
    out = subprocess.check_output([*cmd, 'ps', '--all','--format',
        '{{.Service}}|{{.State}}|{{.Health}}|{{.ExitCode}}'],text=True)
    states = {}
    for row in out.splitlines():
        name, state, health, code = row.split('|')
        states[name]=(state, health, code)
    for title, group in [('Frappe 采购系统',FRAPPE),('KnowWork 智能助手',KNOWWORK)]:
        good = 0
        issues = []
        for name in group:
            state,health,_=states.get(name,('未创建','',''))
            if state=='running' and health=='healthy':
                good += 1
            else:
                issues.append(name+' '+(health if state=='running' and health else state))
        print(f'{title}  {good}/{len(group)} 健康', '、'.join(issues))
    if 'bootstrap' in states:
        state,_,code=states['bootstrap']
        print('KnowWork 初始化', '已完成' if (state,code)==('exited','0') else state+' '+code)

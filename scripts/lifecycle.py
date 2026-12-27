"""Start Frappe and WeKnora together without renaming live volumes."""
import fcntl
import subprocess
from instance import HOME
import wk_stack as wk
import im_plugins

FRAPPE=('db','redis-queue','backend','frontend')
GROUPS=('all','frappe','weknora')

def register(commands):
    im_plugins.register(commands)
    for name, text in [('up','启动采购与智能助手'),('stop','停止服务并保留数据'),('restart','重启一组或全部服务'),
                       ('logs','查看服务日志'),('sources','校验框架源码'),('build-frappe','编译 Frappe'),
                       ('build-weknora','编译 WeKnora')]:
        parser=commands.add_parser(name,help=text)
        parser.set_defaults(lifecycle=True)
        if name in ('logs','restart'):
            parser.add_argument('group',choices=GROUPS,nargs='?',default='all')
        if name=='logs':
            parser.add_argument('-f','--follow',action='store_true')

def summary(cmd):
    for title,group,command in [('Frappe',FRAPPE,cmd),('WeKnora',wk.WK_GROUP,wk.command())]:
        data=subprocess.check_output([*command,'ps','-a','--format','{{.Service}}|{{.State}}|{{.Health}}'],text=True)
        states={k:(v,h) for k,v,h in (x.split('|') for x in data.splitlines())}
        if title=='WeKnora' and (HOME/'attendance/keys/token').is_file():
            group=(*group,'wk-attendance')
        if title=='WeKnora':
            if im_plugins.SERVICE in states or (im_plugins.RELEASES/'desired').is_file():
                group = (*group, im_plugins.SERVICE)
            from wk_graph import enabled
            if enabled():group=(*group,'neo4j')
            import bid_stack
            if bid_stack.enabled():group=(*group,'wk-bid')
        bad=[k for k in group if states.get(k) not in [('running',''),('running','healthy')]]
        print(title,len(group)-len(bad),'/',len(group),'运行正常','异常服务 '+','.join(bad) if bad else '',flush=True)

def execute(args,root,cmd):
    from upstream import source,build_frappe
    from topology import image
    from app_registry import live_spec,read_apps
    action=args.action
    group=getattr(args,'group','all')
    if action=='logs':
        processes=[subprocess.Popen([*c,'logs','--tail','100',*(['--follow'] if args.follow else [])])
                   for name,c in [('frappe',cmd),('weknora',wk.command())] if group in ('all',name)]
        try:
            for p in processes:p.wait()
        finally:
            for p in processes:
                if p.poll() is None:p.terminate()
        return
    HOME.mkdir(mode=0o700,exist_ok=True)
    with (HOME/'.deploy.lock').open('a') as lock:
        fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        if action=='plugin':
            return im_plugins.execute(args)
        if action=='sources':
            for name in ('frappe','weknora'):source(root,name)
            return
        if action=='build-frappe':return build_frappe(root)
        if action=='build-weknora':return wk.build(True)
        if action=="up":
            from instance import info,command
            if not info().get("ready"):
                from installer import ensure
                ensure(root)
                from agent_sync import on_start
                on_start()
                return summary(command())
        wk.check_instance()
        if action=='stop':
            wk.run(*wk.command(),'stop')
            wk.run(*cmd,'stop')
            return
        wk.require_volumes()
        if not (HOME/'frappe/state/db/ibdata1').is_file():
            raise ValueError('原站数据库缺失，请恢复原挂载')
        if group!='weknora':
            if live_spec(root,read_apps(root/'apps'))!=(HOME/'frappe/compose.yaml').read_text():
                raise ValueError('应用挂载配置与源码不一致')
            if subprocess.run(['docker','image','inspect',image()],capture_output=True).returncode:
                build_frappe(root)
            if action=='restart':wk.run(*cmd,'stop')
            wk.run(*cmd,'up','-d','--no-build','--pull','never','--wait','--wait-timeout','260')
        if group!='frappe':
            if action=='restart':wk.run(*wk.command(),'stop')
            wk.up()
            if action=='up':
                from agent_sync import on_start
                on_start()
        summary(cmd)

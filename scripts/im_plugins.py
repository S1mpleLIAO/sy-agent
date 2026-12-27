"""Install a versioned IM worker. Only the supervisor can change live connections."""
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import tempfile
import time

from im_overlay import plugin_digest
from instance import ROOT, HOME, save, project
from upstream import locks, source

SERVICE = 'wk-im-plugins'
RUNTIME = HOME / 'weknora/im-plugins'
CHANNEL = 'dingtalk'
RELEASES = RUNTIME / 'plugins' / CHANNEL
BUILD = ROOT / 'docker/weknora'
MANAGER = ROOT / 'extensions/weknora/im-runtime/manager.py'
# Match the native app's libc, C++ runtime, CA certificates and Python version.
BASE = (BUILD / 'app.Dockerfile').read_text().splitlines()[0].split()[1]


def register(commands):
    cmd = commands.add_parser('plugin', help='查看、独立发布或回滚 IM 渠道插件')
    actions = cmd.add_subparsers(dest='operation', required=True)
    for action in ('status', 'reload', 'rollback'):
        parser = actions.add_parser(action)
        if action == 'status':
            parser.add_argument('channel', choices=[CHANNEL], nargs='?', default=CHANNEL)
        else:
            parser.add_argument('channel', choices=[CHANNEL])
    cmd.set_defaults(lifecycle=True)


def install_readonly(path, content):
    # Also repair the mode and group when save() skipped unchanged content.
    save(path, content, 0o440)
    os.chown(path, 0, 1000)
    path.chmod(0o440)


def record(folder, version, rolled_back_from=None):
    install_readonly(folder/'desired', version+'\n')
    if rolled_back_from:
        save(folder/'hold', rolled_back_from+'\n')
    else:
        (folder/'hold').unlink(missing_ok=True)


def needs_release(folder, active, version):
    hold = folder/'hold'
    return active != version and not (hold.is_file() and hold.read_text().strip() == version)


def attach(data, path=RUNTIME):
    """No DB, model credentials, Docker API, inbound ports or application data."""
    for d in (path, path/'plugins', path/'sockets', path/'state'):
        if d.is_symlink():
            raise ValueError('拒绝链接形式的插件目录')
        d.mkdir(mode=0o700, exist_ok=True, parents=True)
        if d != path/'plugins':
            d.chmod(0o700)
    # The upstream entrypoint drops from root to uid 1000 before starting Go.
    for folder in (path/'sockets', path/'state'):
        os.chown(folder,1000,1000)
    os.chown(path/'plugins',0,1000)
    (path/'plugins').chmod(0o750)
    install_readonly(path/'manager.py', MANAGER.read_bytes())
    services = data['services']
    shared = './im-plugins/sockets:/run/sy-im'
    mounts = services['app'].setdefault('volumes', [])
    if shared not in mounts:
        mounts.append(shared)
    data.setdefault('networks', {})['im-egress'] = {'driver': 'bridge'}
    services[SERVICE] = {
        'image': BASE, 'entrypoint': ['python3', '-B', '/manager.py'], 'command': ['serve'],
        'labels': {'io.senyuan.manager': hashlib.sha256(MANAGER.read_bytes()).hexdigest()},
        'restart': 'unless-stopped', 'init': True, 'user':'1000:1000', 'working_dir':'/',
        'volumes': [shared, './im-plugins/plugins:/plugins:ro',
                    './im-plugins/state:/state', './im-plugins/manager.py:/manager.py:ro'],
        'networks': ['im-egress'], 'read_only': True, 'cap_drop': ['ALL'],
        'security_opt': ['no-new-privileges:true'], 'tmpfs': ['/tmp:rw,noexec,nosuid,nodev,size=32m'],
        'environment': ['TZ=Asia/Shanghai','GIN_MODE=release','LOG_LEVEL=WARNING',
                        'HTTPS_PROXY=${HTTPS_PROXY:-}', 'NO_PROXY=${NO_PROXY:-}',
                        'SSRF_WHITELIST=${SSRF_WHITELIST:-}',
                        'SSRF_DNS_WHITELIST_ONLY=${SSRF_DNS_WHITELIST_ONLY:-}'],
        'stop_grace_period': '35s', 'cpus': 2, 'mem_limit': '1g', 'pids_limit': 200,
        'healthcheck': {'test':['CMD','python3','-B','/manager.py','health'],
                        'interval':'10s','timeout':'5s','start_period':'15s','retries':6},
        'logging': {'driver':'json-file','options':{'max-size':'10m','max-file':'3'}},
    }


def prepare():
    """Build away from live executables, verify the candidate, then publish it atomically."""
    version = plugin_digest()
    for path in (RUNTIME, RUNTIME/'plugins', RELEASES):
        if path.is_symlink():
            raise ValueError('请移除插件目录链接')
        path.mkdir(parents=True, mode=0o700, exist_ok=True)
    for folder in (RUNTIME/'plugins', RELEASES):
        os.chown(folder,0,1000)
        folder.chmod(0o750)
    target = RELEASES/version
    if target.is_symlink():
        raise ValueError('请移除插件版本链接')
    if subprocess.run(['docker','image','inspect',BASE],capture_output=True).returncode:
        subprocess.run(['docker','pull',BASE],check=True)
    if not target.exists():
        source(ROOT,'weknora')
        lock = locks(ROOT)['weknora']
        builder = project()+'/wk-builder:go126'
        if subprocess.run(['docker','image','inspect',builder],capture_output=True).returncode:
            subprocess.run(['docker','build','--network=host','--build-arg','https_proxy',
                            '--build-arg','http_proxy','-t',builder,'-f',BUILD/'toolchain.Dockerfile',BUILD],check=True)
        with tempfile.TemporaryDirectory(dir=RUNTIME, prefix='.candidate-') as tmp:
            env = dict(os.environ, WK_SOURCE=str(ROOT/'frameworks/weknora'), WK_BUILDER=builder,
                       REVISION=lock['revision'], VERSION=lock['version'], IM_OUTPUT=tmp)
            print('构建钉钉独立进程',version,flush=True)
            subprocess.run(['bash', BUILD/'compile.sh', '--plugin'], env=env, check=True)
            if version != plugin_digest():
                raise ValueError('编译期间插件源文件已变化，请重新发布')
            binary = Path(tmp)/CHANNEL
            os.chown(binary,0,1000)
            binary.chmod(0o550)
            subprocess.run(['docker','run','--rm','--network','none','--read-only','--cap-drop','ALL',
                            '--user','1000:1000','-v', str(binary)+':/candidate:ro','--entrypoint','/candidate',
                            BASE,'--check'],check=True,timeout=30)
            binary.replace(target)
    if not (RELEASES/'desired').is_file():
        record(RELEASES, version)
    return version


def control(operation, *args):
    from wk_stack import command
    res = subprocess.run([*command(), 'exec','-T',SERVICE,'python3','-B','/manager.py',
                          operation, CHANNEL,*args], stdin=subprocess.DEVNULL, text=True,stdout=subprocess.PIPE, timeout=170)
    if not res.stdout.strip():
        raise ValueError('无法联系插件管理服务，请检查 ./manage status')
    state = json.loads(res.stdout)
    if res.returncode or 'error' in state:
        raise ValueError('钉钉插件操作失败，'+state.get('error','请检查插件管理服务'))
    if not re.fullmatch('[a-f0-9]{16}',state['active']):
        raise ValueError('插件版本格式异常')
    return state


def release(version, automatic=False):
    state = control('status')
    if version != state['active']:
        if automatic and not needs_release(RELEASES, state['active'], version):
            print('保留手动回滚版本。要重新发布当前源码，请执行 ./manage plugin reload dingtalk')
            return state
        state = control('reload', version)
    record(RELEASES, state['active'])
    return state


def enabled_count():
    # Check the actual count, not just the app's initially empty in-memory
    # registry while waiting for the Redis leader lease. No credentials leave PG.
    from wk_stack import command
    query = "SELECT count(*) FROM im_channels WHERE enabled AND platform='dingtalk' AND deleted_at IS NULL;"
    return int(subprocess.check_output(
        [*command(), 'exec', '-T', 'postgres', 'sh', '-ec',
         'psql -XqAt -v ON_ERROR_STOP=1 -U "$POSTGRES_USER" -d "$POSTGRES_DB"'],
        input=query, text=True, timeout=12))


def after_up(version):
    # The app may be waiting for the previous leader lease to expire.
    expected = enabled_count()
    limit = time.monotonic()+55
    while True:
        state = control('status')
        if state['synced'] and state['expected']==state['ready']==expected:
            break
        if time.monotonic() >= limit:
            raise ValueError('插件未完成配置同步或握手，请检查 ./manage plugin status')
        time.sleep(1)
    print(json.dumps(release(version, automatic=True), ensure_ascii=False), flush=True)


def execute(args):
    if args.operation == 'status':
        state = control('status')
    elif args.operation == 'rollback':
        state = control('rollback')
        record(RELEASES, state['active'], rolled_back_from=state['previous'])
    else:
        from wk_stack import command, tags
        # A wire/proxy change needs a coordinated deployment first.
        current = subprocess.check_output([*command(), 'ps','-q','app'], text=True).strip()
        if not current or subprocess.check_output(['docker','inspect','-f','{{.Config.Image}}',current],
                                                 text=True).strip() != tags()['app']:
            raise ValueError('后端或共享协议已变化，请先执行 ./manage up')
        version = prepare()
        if control('status')['expected'] != enabled_count():
            raise ValueError('等待 WeKnora 完成全部钉钉注册后重试')
        state = release(version)
    print(json.dumps(state, ensure_ascii=False))

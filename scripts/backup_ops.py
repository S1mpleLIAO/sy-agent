"""Opt-in site backups. No daemon is installed or started by this module."""
import fcntl
from instance import project
import gzip
import json
import os
import shutil
import subprocess
import sys
import tarfile
import tempfile
from datetime import datetime
from pathlib import Path

from backup_store import TYPES, TZ, Store, check, due, mirror, private, regular_files

ROOT = Path(__file__).resolve().parents[1]
HOME = ROOT / "runtime"
KW = HOME / "knowwork"
DEPLOY = KW / "src/deploy"
SITES = HOME / "frappe/state/sites"
SITE = SITES / "procurement.localhost"
CONFIG = HOME / "config/backup.json"
VAULT = HOME / "backups"
STORE = Store(VAULT / "snapshots")


def run(*command, **kw):
    return subprocess.run(command, check=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                          **kw).stdout


def settings():
    path = CONFIG if CONFIG.exists() else ROOT / "docker/continuity/backup.example.json"
    cfg = json.loads(path.read_text())
    check(isinstance(cfg.get("schedule_enabled"), bool) and cfg["remote"]["enabled"] is False,
          "异机传输仅预留配置，须保持关闭")
    return cfg


def site_backup(path, full):
    with tempfile.TemporaryDirectory(prefix=".sy-backup-", dir=SITES) as tmp:
        stage = Path(tmp)
        os.chown(stage, 1000, 1000)
        run("docker", "compose", "-p", project(), "-f", ROOT / "compose.yaml",
            "exec", "-T", "-u", "1000", "backend", "env/bin/python", "-B", "-", SITE.name,
            "sites/" + stage.name, "full" if full else "db",
            input=(ROOT / "scripts/backup_site_snapshot.py").read_bytes())
        for f in regular_files(stage):
            dest = path / f.name
            shutil.copyfile(f, dest)
            dest.chmod(0o600)


def weknora(path):
    from wk_stack import command as wk_command
    for name,service,command in [
        ("database.dump","postgres",["pg_dump","-U","postgres","-Fc","WeKnora"]),
        ("files.tar","app",["tar","cf","-","-C","/data/files","."]),
    ]:
        with (path/name).open("wb") as out:
            subprocess.run([*wk_command(),"exec","-T",service,*command],stdin=subprocess.DEVNULL,
                           stdout=out,check=True,timeout=3600)


def configuration_paths():
    parents = ["config", "frappe/secrets", "frappe/access.conf", "frappe/compose.yaml",
               "frappe/state/sites/common_site_config.json", "frappe/state/sites/apps.txt",
               "weknora/.env", "weknora/compose.yaml","weknora/procurement","weknora/weknora.tar.gz",
               "instance.json", "images.json", "frappe/frappe.tar.gz"]
    parents.extend("weknora/admin/"+f for f in ["agent","service","clients.json","proc.env","login.txt",
                  "managed-viewers.json","sandbox-id"])
    if (HOME/'weknora/admin/generated.json').exists():
        parents.append('frappe/routing')
        parents.extend('weknora/admin/'+f for f in ('generated.json','owner-created','KnowledgeQA','Embedding'))
    else:
        parents.extend(['sso','frappe/bootstrap','weknora/admin/endpoint.json'])
    paths = [HOME / p for p in parents] + [SITE / "site_config.json"]

    if (HOME / "proxy.sh").is_file():
        paths.append(HOME / "proxy.sh")
    paths.extend((SITE / "private").glob("*.json"))
    if (SITES / ".sy-query-provider").is_file():
        paths.append(SITES / ".sy-query-provider")
    source = run("git", "-C", ROOT, "ls-files", "-z", "--cached", "--others", "--exclude-standard")
    paths.extend(ROOT / os.fsdecode(f) for f in source.split(b"\0") if f)
    return paths


def preflight(kind):
    """No database reads, no snapshots and no changes to either application."""
    if kind not in ("files", "db"):
        for path in configuration_paths():
            check(path.exists() and not path.is_symlink(), "恢复配置缺失 " + path.name)
    if kind in ("files", "all", "frappe"):
        for scope in ("public", "private"):
            folder = SITE / scope / "files"
            check(folder.is_dir() and not folder.is_symlink(), "附件目录异常")
    if kind in ("all", "frappe", "db"):
        run("docker", "compose", "-p", project(), "-f", ROOT / "compose.yaml",
            "exec", "-T", "-u", "1000", "backend", "test", "-f",
            "sites/" + SITE.name + "/site_config.json", stdin=subprocess.DEVNULL)
    if kind in ("all", "weknora"):
        from wk_stack import command as wk_command
        running=run(*wk_command(),"ps","--status","running","--services").decode().splitlines()
        check({"app","postgres","wk-procure"}<=set(running),"WeKnora 不完整")
    print(kind, "采集前置检查通过")


def configuration(base):
    paths = configuration_paths()
    with tarfile.open(base / "system.tar", "w") as archive:
        for root in paths:
            for path in regular_files(root) if root.is_dir() else [root]:
                if path.suffix in (".log", ".pyc"):
                    continue
                check(not path.is_symlink() and path.is_file(), "配置文件缺失或为链接")
                archive.add(path, arcname=str(path.relative_to(ROOT)), recursive=False)


def collect(kind, base):
    if kind == "files":
        old = next((r for r in STORE.records() if r["kind"] == kind), None)
        for scope in ("public", "private"):
            prior = STORE.root / old["id"] / "payload" / scope if old else None
            mirror(SITE / scope / "files", base / scope, prior)
        (base / "scopes.json").write_text('["public","private"]\n')
        return
    if kind in ("frappe", "db", "all"):
        site_backup(private(base / "frappe"), kind != "db")
    if kind in ("weknora", "all"):
        weknora(private(base / "weknora"))
    if kind != "db":
        configuration(base)


def one(folder, pattern):
    files = list(folder.glob(pattern))
    check(len(files) == 1, "备份文件不完整或重复 " + pattern)
    return files[0]


def check_tar(path):
    with tarfile.open(path, "r|*") as stream:
        for member in stream:
            check(not member.name.startswith("/") and ".." not in Path(member.name).parts,
                  "归档路径异常")
            if member.isfile():
                reader = stream.extractfile(member)
                while reader.read(1024 * 1024):
                    pass


def validate(kind, data):
    if kind == "files":
        check(json.loads((data / "scopes.json").read_text()) == ["public", "private"]
              and all((data / s).is_dir() for s in ("public", "private")), "附件目录异常")
        return
    if kind in ("frappe", "all", "db"):
        f = data / "frappe"
        with gzip.open(one(f, "*-database.sql.gz")) as sql:
            check(sql.read(1), "数据库为空")
            while sql.read(1024 * 1024):
                pass
        check(json.loads(one(f, "*-site_config_backup.json").read_text()), "站点配置为空")
        if kind != "db":
            check(len(list(f.glob("*-files.tgz"))) == 2, "附件包不完整")
            one(f, "*-private-files.tgz")
    if kind == "weknora" or (kind == "all" and (data/"weknora").is_dir()):
        w=data/"weknora"
        with (w/"database.dump").open("rb") as f:
            check(f.read(5)==b"PGDMP","WeKnora 数据库格式异常")
        check((w/"files.tar").stat().st_size>0,"缺少 WeKnora 附件包")
    elif kind in ("knowwork", "all"):
        k = one(data / "knowwork", "knowwork-*")
        for name in ("database.dump", "database-counts.tsv", "database-meta.tsv", "env", "files.tar", "secrets.tar", "host-data.tar",
                     "manifest.txt", "SHA256SUMS"):
            check((k / name).is_file() and (k / name).stat().st_size, "KnowWork 缺少 " + name)
        with (k / "database.dump").open("rb") as dump:
            check(dump.read(5) == b"PGDMP", "数据库格式异常")
        for line in (k / "SHA256SUMS").read_text().splitlines():
            filename = line[66:]
            check(filename and Path(filename).name == filename and not (k / filename).is_symlink(),
                  "KnowWork 校验路径异常")
        run("sha256sum", "--check", "--strict", "SHA256SUMS", cwd=k)
    if kind != "db":
        check((data / "system.tar").is_file(), "缺少系统配置")
    for path in regular_files(data):
        if path.suffix in (".tgz", ".tar"):
            check_tar(path)


def register(commands):
    def add(name, text):
        sub = commands.add_parser(name, help=text, description=text)
        sub.set_defaults(backup_command=True)
        return sub
    p = add("backup", "手动创建私有备份，正式执行前可加 --dry-run")
    p.add_argument("scope", nargs="?", choices=[k for k in TYPES if k!="knowwork"], default="all")
    p.add_argument("--upgrade", action="store_true", help="标记为升级前留存")
    p.add_argument("--dry-run", action="store_true")
    p = add("backup-run-due", "执行到期任务，默认关闭")
    p.add_argument("--dry-run", action="store_true")
    add("backup-list", "列出本工具管理的备份")
    add("backup-status", "查看定时开关与各类最近一次成功时间")
    for name, text in [("backup-verify", "验证清单、文件内容与归档结构"),
                       ("restore-test", "还原至临时目录并复验，结束后清理"),
                       ("restore-to", "恢复备份包至全新目录，禁止覆盖现有站点")]:
        sub = add(name, text)
        sub.add_argument("id")
        if name == "restore-test":
            sub.add_argument("--database", action="store_true", help="使用无网络临时数据库试恢复")
        if name == "restore-to":
            sub.add_argument("destination", type=Path)


def alert(cfg, kind, exc):
    note = f"{datetime.now(TZ).isoformat()} {kind} 失败 {type(exc).__name__}"
    print(note, file=sys.stderr)
    try:
        path = private(VAULT) / "failures.log"
        with path.open("a") as out:
            out.write(note + "\n")
        hook = cfg.get("failure_hook")
        if hook:
            exe = Path(hook)
            check(exe.is_absolute() and not exe.is_symlink() and exe.stat().st_uid == 0
                  and not exe.stat().st_mode & 0o022, "告警程序权限异常")
            run(exe, note, timeout=20, stdin=subprocess.DEVNULL)
    except Exception:
        print("告警记录或通知失败，请检查定时服务日志", file=sys.stderr)


def operate(args, cfg):
    action = args.action
    now = datetime.now(TZ)
    scheduled = action == "backup-run-due"
    if action == "backup-status":
        print("定时开关", "开" if cfg["schedule_enabled"] else "关", "｜异机传输未启用")
        if shutil.which("systemctl"):
            active = subprocess.run(["systemctl", "is-active", "--quiet", "sy-agent-backup.timer"],
                                    stderr=subprocess.DEVNULL).returncode == 0
            print("系统定时器", "运行中" if active else "未运行")
        if (VAULT / "failures.log").is_file():
            print("存在历史失败记录，详见备份目录中的 failures.log")
        print("北京时间，每 15 分钟附件、每小时数据库、每日 01 时 Frappe、02 时 WeKnora")
        records = STORE.records()
        for kind in TYPES:
            print(kind, next((r["time"] for r in records if r["kind"] == kind), "暂无"))
        return
    if action == "backup-list":
        for item in STORE.records():
            print(item["id"], item["time"], item["mode"], sum(v[0] for v in item["files"].values()))
        return
    if scheduled and not cfg["schedule_enabled"] and not args.dry_run:
        print("定时开关已关闭，未执行")
        return
    if action in ("backup", "backup-run-due") and args.dry_run:
        kinds = list(due(now, STORE.records())) if scheduled else [args.scope]
        print("仅预演，无写入", kinds)
        for kind in kinds:
            preflight(kind)
        return
    with (HOME / ".deploy.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        if action == "backup-verify":
            item = STORE.verify(args.id)
            validate(item["kind"], STORE.root / args.id / "payload")
            print("校验通过", args.id)
            return
        if action in ("restore-test", "restore-to"):
            if action == "restore-test":
                with tempfile.TemporaryDirectory(dir=VAULT) as folder:
                    dest = Path(folder) / "restore"
                    item = STORE.restore_to(args.id, dest, validate)
                    if args.database:
                        from backup_drill import drill
                        drill(item["kind"], dest / "payload", DEPLOY)
            else:
                STORE.restore_to(args.id, args.destination, validate)
            print("备份包恢复与校验通过，未覆盖在线数据库", args.id)
            return
        private(VAULT)
        mode = "scheduled" if scheduled else "upgrade" if args.upgrade else "manual"
        failures = []
        for kind in list(due(now, STORE.records())) if scheduled else [args.scope]:
            try:
                item = STORE.publish(kind, mode, now, collect, validate)
                print("已完成", item["id"], flush=True)
                if scheduled:
                    STORE.expire(item)
            except Exception as exc:
                alert(cfg, kind, exc)
                failures.append(kind)
        if failures:
            raise SystemExit("备份或保留清理失败 " + ", ".join(failures))


def execute(args):
    prior = os.umask(0o077)
    cfg = {}
    try:
        cfg = settings()
        operate(args, cfg)
    except Exception as exc:
        if args.action in ("backup", "backup-run-due") and not args.dry_run:
            alert(cfg, args.action, exc)
        reason = str(exc) if isinstance(exc, ValueError) else type(exc).__name__
        raise SystemExit("操作未完成 " + reason) from None
    finally:
        os.umask(prior)

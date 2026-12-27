"""Single entry point for installation, maintenance and source releases."""

import argparse
import fcntl
import os
from pathlib import Path
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
HOME = ROOT / "runtime"
F = HOME / "frappe"
APP = ROOT / "apps/procurement/senyuan"
CACHE = HOME / "tools"
NODE = os.environ.get("SY_NODE_IMAGE", "m.daocloud.io/docker.io/library/node:24-bookworm")
from instance import command, project
FC = command()


def run(*command, capture=False, env=None):
    return subprocess.run(
        command,
        check=True,
        stdin=subprocess.DEVNULL,
        cwd=ROOT,
        text=True,
        stdout=subprocess.PIPE if capture else None,
        env=env,
    ).stdout


def check():
    run(sys.executable, "-B", "scripts/check.py")
    run(sys.executable, "-B", "-m", "unittest", "discover", "-s", "tests")


def replace(path, data, mode=0o644):
    if path.exists() and path.read_bytes() == data:
        return
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as f:
        f.write(data)
        os.fchmod(f.fileno(), mode)
    os.replace(f.name, path)


def workbench(tmp):
    run(
        "docker",
        "run",
        "--rm",
        "--pull",
        "never",
        "--network",
        "none",
        "--cpus=2",
        "-m",
        "1500m",
        "-v",
        f"{CACHE}/node_modules:/deps:ro",
        "-v",
        f"{APP}/frontend:/app/frontend:ro",
        "-v",
        f"{tmp}:/out",
        "-w",
        "/app",
        NODE,
        "/deps/.bin/esbuild",
        "frontend/main.js",
        "--bundle",
        "--charset=utf8",
        "--format=iife",
        "--target=es2022",
        "--outfile=/out/workbench.js",
    )
    return tmp / "workbench.js"


def reload_frappe(asset):
    from new_app import Deployment

    deployment = Deployment(ROOT, FC)
    deployment.verify(deployment.apps)
    if not set(deployment.apps.values()) <= set(deployment.installed()):
        raise SystemExit("有应用未完成安装，请使用 ./manage new-app 应用名 --resume。")
    replace(APP / "public/workbench.js", asset.read_bytes())
    run(*FC, "restart", "backend", "frontend")
    run(*FC, "up", "--no-recreate", "--no-deps", "-d", "--wait", "--wait-timeout", "90", "backend")
    run(
        *FC,
        "exec",
        "-T",
        "-u",
        "1000",
        "backend",
        "bench",
        "--site",
        "procurement.localhost",
        "clear-cache",
    )


def main():
    parser = argparse.ArgumentParser(prog="./manage", description="森远项目安装、应用管理与部署命令")
    commands = parser.add_subparsers(dest="action", required=True)
    commands.add_parser("status").add_argument("--detail",action="store_true",help="展开容器详情")
    for action in ("check", "test-im", "build", "frappe", "weknora", "all"):
        commands.add_parser(action)
    commands.add_parser("deploy", help="核验并发布当前源码版本")
    commands.add_parser("dev-on", help="启用后台标准 DocType 源码生成")
    commands.add_parser("dev-off", help="关闭开发模式并恢复只读挂载")
    create = commands.add_parser("new-app", help="生成 Frappe 应用并部署到现有站点")
    create.add_argument("name", help="应用包名，如 sy_quality")
    create.add_argument("--title", help="可选的中文显示名，如 质量管理")
    mode = create.add_mutually_exclusive_group()
    mode.add_argument("--dry-run", action="store_true", help="试生成并检查挂载，完成后丢弃预览")
    mode.add_argument("--resume", action="store_true", help="使用已登记的代码继续安装")
    import backup_ops
    import lifecycle
    import agent_sync
    agent_sync.register(commands)
    lifecycle.register(commands)
    backup_ops.register(commands)
    args = parser.parse_args()
    action = "all" if args.action == "deploy" else args.action
    if getattr(args, "agent_command", False):
        return agent_sync.execute(args)
    if getattr(args, "lifecycle", False):
        return lifecycle.execute(args, ROOT, FC)
    if getattr(args, "backup_command", False):
        return backup_ops.execute(args)
    if action in ("new-app", "dev-on", "dev-off"):
        from new_app import Deployment

        if action == "new-app" and args.resume and args.title is not None:
            create.error("恢复安装不能重新指定标题。")
        if not (ROOT / "compose.yaml").is_file() or not (F / "compose.yaml").is_file():
            raise SystemExit("当前目录没有对应的 Frappe 开发站。")
        with (HOME / ".deploy.lock").open("a") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            with tempfile.TemporaryDirectory(dir=HOME, prefix=".frappe-change-") as td:
                deployment = Deployment(ROOT, FC)
                if action == "new-app":
                    deployment.create(args.name, args.title, Path(td), check, args.dry_run, args.resume)
                else:
                    from dev_mode import switch

                    switch(deployment, action == "dev-on", Path(td))
        return
    if action == "check":
        return check()
    import wk_stack as wk
    if action == "test-im":
        lockdata = wk.locks(ROOT)["weknora"]
        env = dict(os.environ, WK_BUILDER=project() + "/wk-builder:go126",
                   VERSION=lockdata["version"], REVISION=lockdata["revision"])
        with (HOME / ".deploy.lock").open("a") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            run("bash", wk.BUILD / "compile.sh", "--test-im", env=env)
        return
    wk.check_instance()
    if action == "status":
        from dev_mode import enabled
        print("Frappe 开发模式配置", "已开启" if enabled(ROOT) else "已关闭", flush=True)
        lifecycle.summary(FC)
        if args.detail:
            for c in (FC,wk.command()):run(*c, "ps", "--all")
        return
    with (HOME / ".deploy.lock").open("a") as lock, tempfile.TemporaryDirectory(dir=HOME) as td:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        check()
        if action in ("frappe","all","build"):asset=workbench(Path(td))
        if action in ("weknora","all","build"):wk.build(True)
        if action in ("frappe","all"):reload_frappe(asset)
        if action in ("weknora","all"):wk.up(True)


if __name__ == "__main__":
    try:
        main()
    except BlockingIOError:
        raise SystemExit("已有部署任务运行中，请稍后重试。") from None
    except (OSError, ValueError, subprocess.CalledProcessError) as error:
        raise SystemExit(f"操作未完成，{error}") from None

"""Single entry point for installation, maintenance and source releases."""

import argparse
import fcntl
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
HOME = ROOT / "runtime"
KW = HOME / "knowwork"
F = HOME / "frappe"
DEPLOY = KW / "src/deploy"
APP = ROOT / "apps/procurement/senyuan"
CACHE = KW / "cache"
CONFIG = HOME / "config/development.json"
NODE = os.environ.get("SY_NODE_IMAGE", "m.daocloud.io/docker.io/library/node:24-bookworm")
from instance import command, project
FC = KC = command()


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


def assemble_web(tmp):
    from installer import assembly
    from images import web_assets
    staged = tmp / "assembly"
    assembly(staged)
    web_assets(staged)
    return staged


def same_config(source):
    # Do not change addresses, credentials, service versions or site settings during code deployment.
    import yaml
    from live_config import configs

    image = yaml.safe_load((DEPLOY / "sy-proxy.yml").read_text())["services"]["api"]["image"]
    fr, kw = configs(source, image, ROOT)
    checks = [(fr, F / "compose.yaml"), (kw, DEPLOY / "sy-proxy.yml")]
    for data, file in checks:
        if yaml.safe_load(data) != yaml.safe_load(file.read_text()):
            raise SystemExit("部署模板或环境参数有变化，请先核对 " + file.name)
    for path, file in [
        ("knowwork/config/targets.json", KW / "config/targets.json"),
        (
            "knowwork/config/sy-settings.json",
            F / "state/sites/procurement.localhost/private/sy-settings.json",
        ),
        ("knowwork/src/deploy/sy-default.conf", DEPLOY / "sy-default.conf"),
        ("knowwork/src/deploy/sy-embed.conf", DEPLOY / "sy-embed.conf"),
        ("knowwork/src/deploy/docker-compose.yml", DEPLOY / "docker-compose.yml"),
        ("frappe/access.conf", F / "access.conf"),
    ]:
        a, b = (source / path).read_bytes(), file.read_bytes()
        if not (a == b or (file.suffix == ".json" and json.loads(a) == json.loads(b))):
            raise SystemExit("配置需单独核对 " + file.name)
    return image


def quiet():
    running = run(
        "docker",
        "exec",
        project()+"-postgres-1",
        "psql",
        "-X",
        "-U",
        "postgres",
        "-d",
        "knowwork",
        "-qAtc",
        "select count(*) from run_summary where ended_at is null and status not in ('completed','failed','cancelled')",
        capture=True,
    ).strip()
    if running != "0":
        raise SystemExit("仍有智能助手任务正在执行，稍后再切换。")


def publish_kw(source, built):
    from instance import save
    from installer import IMAGES, up
    from images import overlay
    from live_config import configs
    quiet()
    spec = DEPLOY / "sy-proxy.yml"
    override = DEPLOY / "sy-images.yml"
    previous = {p:p.read_bytes() for p in (spec, override, IMAGES)}
    try:
        save(spec,configs(source, built["server"], ROOT)[1])
        save(override,overlay(built))
        save(IMAGES,built)
        up()
    except BaseException:
        for path, raw in previous.items():
            save(path,raw)
        up()
        raise
    print("KnowWork 源码镜像已就绪", built["server"],built["web"])


def main():
    parser = argparse.ArgumentParser(prog="./manage", description="森远项目安装、应用管理与部署命令")
    commands = parser.add_subparsers(dest="action", required=True)
    commands.add_parser("status").add_argument("--detail",action="store_true",help="展开容器详情")
    for action in ("check", "build", "frappe", "knowwork", "all"):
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
    lifecycle.register(commands)
    backup_ops.register(commands)
    args = parser.parse_args()
    action = "all" if args.action == "deploy" else args.action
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
        with (KW / ".deploy.lock").open("a") as lock:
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
    if (
        not (ROOT / "compose.yaml").is_file()
        or not (DEPLOY / "sy-proxy.yml").is_file()
        or not (F / "compose.yaml").is_file()
    ):
        raise SystemExit("当前目录没有对应的开发站。")
    if action == "status":
        from dev_mode import enabled

        print("Frappe 开发模式配置", "已开启" if enabled(ROOT) else "已关闭", flush=True)
        lifecycle.summary(FC)
        if args.detail:
            run(*FC, "ps", "--all")
        return
    with (
        (KW / ".deploy.lock").open("a") as lock,
        tempfile.TemporaryDirectory(dir=KW, prefix=".build-") as td,
    ):
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        tmp = Path(td)
        check()
        if action in ("build","all","knowwork"):
            from images import warm
            from dotenv_sy import parse
            from installer import configure
            if (ROOT/".env").is_file():
                configure(parse(ROOT/".env"))
            warm(ROOT)
        if action in ("frappe", "all", "build"):
            asset = workbench(tmp)
        if action in ("knowwork", "all", "build"):
            # The site already owns the private proxy value. It is never compiled into browser code.
            site = F / "state/sites/procurement.localhost/private/sy-settings.json"
            os.environ["SY_HTTPS_PROXY"] = json.loads(site.read_text()).get("https_proxy", "")
            source = assemble_web(tmp)
            same_config(source)
            from images import server_images, web_image
            from upstream import locks
            built = server_images(source)
            built.update(web=web_image(source), revision=locks(ROOT)["knowwork"]["revision"])
            if action == "build":
                print("源码构建通过，未切换运行版本。")
                return
            publish_kw(source, built)
        if action in ("frappe", "all"):
            reload_frappe(asset)
            print("已重新加载 Frappe 应用和采购工作台。")


if __name__ == "__main__":
    try:
        main()
    except BlockingIOError:
        raise SystemExit("已有部署任务运行中，请稍后重试。") from None
    except (OSError, ValueError, subprocess.CalledProcessError) as error:
        raise SystemExit(f"操作未完成，{error}") from None

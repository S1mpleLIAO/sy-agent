"""Generate one Frappe app offline, then register its bind mounts and install it on the existing site."""

import json
import os
from pathlib import Path
import re
import subprocess
import tempfile

import yaml

from app_registry import (
    BENCH,
    SERVICES,
    SITE,
    add_app,
    check_app,
    expect,
    git_rules,
    live_spec,
    mounts,
    read_apps,
    valid_name,
    validate_services,
)


def write(path, content):
    """Replace one file atomically. Keep apps.txt owned by the site user."""
    if path.exists() and path.read_bytes() == content:
        return
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as f:
        try:
            f.write(content)
            if path.exists():
                st = path.stat()
                os.fchown(f.fileno(), st.st_uid, st.st_gid)
                os.fchmod(f.fileno(), st.st_mode & 0o777)
            else:
                os.fchmod(f.fileno(), 0o644)
            f.flush()
            os.fsync(f.fileno())
        except BaseException:
            Path(f.name).unlink(missing_ok=True)
            raise
    try:
        os.replace(f.name, path)
    finally:
        Path(f.name).unlink(missing_ok=True)


def display_name(name, title):
    value = title if title is not None else name.replace("_", " ").title()
    expect(
        2 <= len(value) <= 80 and re.fullmatch(r"[^\W\d_][\w -]*", value) and value == value.strip(),
        "显示名称须为 2 至 80 个字符，使用中英文、数字、空格、下划线或短横线，以字母或汉字开头。",
    )
    return value


def scaffold(out, name, title, image):
    """Use the same generator as Bench new-app, without pip/git or a writable live Bench."""
    valid_name(name)
    title = display_name(name, title)
    module = name.replace("_", " ").title()
    out.mkdir(mode=0o755)
    os.chown(out, 1000, 0)
    answers = [module, title, "森远", "admin@example.invalid", "custom", "n", "version-16"]
    script = """
        if [ -e "apps/$1" ] || env/bin/python -c 'import importlib.util,sys;sys.exit(importlib.util.find_spec(sys.argv[1]) is None)' "$1"; then
            echo "应用名称与镜像中的现有应用或 Python 模块冲突" >&2
            exit 2
        fi
        # This generator has no site. Use only Frappe, independent of the base volume.
        echo frappe > sites/apps.txt
        echo '{}' > sites/common_site_config.json
        exec bench make-app /out "$1" --no-git
    """
    subprocess.run(
        [
            "docker",
            "run",
            "--rm",
            "--pull",
            "never",
            "--network",
            "none",
            "-i",
            "--user",
            "1000:0",
            "-v",
            f"{out}:/out",
            "--tmpfs",
            "/home/frappe/frappe-bench/sites:rw,nosuid,nodev,noexec,uid=1000,gid=0,mode=0750",
            "--entrypoint",
            "sh",
            image,
            "-ec",
            script,
            "new-app",
            name,
        ],
        input="\n".join(answers) + "\n",
        text=True,
        stdout=subprocess.PIPE,
        check=True,
    )
    app = out / name
    expect(app.is_dir() and not app.is_symlink(), "Frappe 未生成预期目录")
    hooks = app / name / "hooks.py"
    source = hooks.read_text()
    for field, value in [("app_title", title), ("app_license", "Proprietary")]:
        source, count = re.subn(
            rf"^{field} = .+$",
            field + " = " + json.dumps(value, ensure_ascii=False),
            source,
            count=1,
            flags=re.M,
        )
        expect(count == 1, f"请复核当前版本 Frappe 生成的 {field}")
    hooks.write_text(source)
    # Keep a stable ASCII module path and the Chinese display name separate.
    expect(
        (app / name / "modules.txt").read_text().strip() == module and (app / name / name).is_dir(),
        "生成的模块路径与应用名不一致，请复核 Frappe 版本。",
    )
    # Keep the bind target in Git even before the module has a standard DocType.
    models = app / name / name / "doctype"
    models.mkdir(exist_ok=True)
    (models / "__init__.py").touch()
    (app / f"{name}.pth").write_text(f"{BENCH}/apps/{name}\n")
    (app / "license.txt").write_text("Proprietary\n")
    (app / "README.md").write_text(
        f"# {title}\n\n应用包名为 `{name}`，模块为 `{module}`。\n"
        f"在仓库根目录运行 `./manage check` 和 `./manage frappe`。数据模型变更按项目开发文档迁移。\n"
    )
    for item in [app, *app.rglob("*")]:
        expect(not item.is_symlink() and (item.is_file() or item.is_dir()), "拒绝链接或特殊文件")
        os.chown(item, os.getuid(), os.getgid())
        item.chmod(0o755 if item.is_dir() else 0o644)
    # Only this empty directory needs to accept new models. The app itself is mounted read-only.
    os.chown(models, 1000, 0)
    os.chown(models / "__init__.py", 1000, 0)
    check_app(app, name)
    return app


def append_bench(raw, name):
    names = raw.decode().splitlines()
    expect("frappe" in names and "senyuan" in names, "站点 apps.txt 缺少现有应用，请先核对")
    expect(names.count(name) <= 1, f"{name} 在 apps.txt 中重复")
    if name in names:
        return raw
    return raw + (b"" if raw.endswith(b"\n") else b"\n") + name.encode() + b"\n"


class Deployment:
    def __init__(self, root, fc):
        self.root = root
        self.fc = fc
        self.f = root / "runtime/frappe"
        self.compose = self.f / "compose.yaml"
        self.bench = self.f / "state/sites/apps.txt"
        self.registry = root / "apps/apps.json"
        self.ignore = root / ".gitignore"
        self.apps = read_apps(root / "apps")
        self.site = SITE

    def run(self, *args, capture=False):
        return subprocess.run(
            [*self.fc, *args],
            check=True,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE if capture else None,
            text=True,
        ).stdout

    def bench_cmd(self, *args, capture=False):
        return self.run(
            "exec", "-T", "-u", "1000", "backend", "bench", "--site", self.site, *args, capture=capture
        )

    def backup_site(self):
        program = Path(__file__).with_name("site_backup.py").read_text()
        self.run(
            "exec",
            "-T",
            "-u",
            "1000",
            "backend",
            "env/bin/python",
            "-B",
            "-c",
            program,
            self.site,
            capture=True,
        )

    def installed(self):
        return json.loads(self.bench_cmd("list-apps", "--format", "json", capture=True))[self.site]

    def converge(self):
        self.run("up", "-d", "--no-deps", "--pull", "never", "--wait", "--wait-timeout", "150", *SERVICES)
        running = self.run("ps", "--status", "running", "--services", capture=True).splitlines()
        expect(set(SERVICES) <= set(running), "有 Frappe 服务尚未启动")

    def validate_proposal(self, spec, tmp):
        resolved = yaml.safe_load(spec)
        expect(
            self.fc[-2:] == ["-f", str(self.root / "compose.yaml")]
            and self.fc[self.fc.index("-p") + 1] == resolved["name"],
            "Compose 项目名或配置路径与部署目标不符",
        )
        proposal = tmp / "compose.yaml"
        proposal.write_text(spec)
        subprocess.run(
            [*self.fc[:-2], "--project-directory", str(self.f), "-f", str(proposal), "config", "-q"],
            check=True,
            stdin=subprocess.DEVNULL,
        )

    def verify(self, apps):
        from dev_mode import validate_runtime

        writable = set()
        config = json.loads(self.run("config", "--format", "json", capture=True))
        ids = self.run("ps", "-q", *SERVICES, capture=True).split()
        expect(len(ids) == len(SERVICES), "应用服务尚未全部运行")
        # Inspect the actual container mounts without returning the environment or site secrets.
        info = subprocess.check_output(
            [
                "docker",
                "inspect",
                "--format",
                '{{index .Config.Labels "com.docker.compose.service"}} {{json .Mounts}}',
                *ids,
            ],
            text=True,
        )
        seen = set()
        for line in info.splitlines():
            service, encoded = line.split(" ", 1)
            seen.add(service)
            actual = {m["Destination"]: m for m in json.loads(encoded)}
            for dest, mount in actual.items():
                if mount.get("RW") and dest.startswith(BENCH + "/apps/"):
                    writable.add((service, mount["Source"], dest))
            expected = {m["target"]: m for m in config["services"][service]["volumes"]}
            for folder, name in apps.items():
                for src, dest in mounts(folder, name, True):
                    m = actual.get(dest, {})
                    expect(
                        m.get("Source") == str((self.f / src).resolve()) == expected[dest]["source"]
                        and m.get("RW") is False,
                        f"{service} 的 {name} 挂载异常",
                    )
        expect(seen == set(SERVICES), "服务名单与部署计划不符")
        validate_runtime(self, apps, writable)
        self.run(
            "exec",
            "-T",
            "-u",
            "1000",
            "backend",
            "env/bin/python",
            "-B",
            "-c",
            "import importlib,sys,pathlib\nfor app in sys.argv[1:]:\n"
            " path=pathlib.Path(importlib.import_module(app).__file__).resolve()\n"
            ' assert path==pathlib.Path.cwd()/"apps"/app/app/"__init__.py", path',
            *apps.values(),
        )

    def create(self, name, title, tmp, check, preview=False, resume=False):
        valid_name(name)
        folder = self.root / "apps" / name
        files = (self.registry, self.ignore, self.compose, self.bench)
        expect(
            all(p.is_file() and not p.is_symlink() for p in files),
            "应用清单或配置文件缺失，或路径为符号链接",
        )
        before = {p: p.read_bytes() for p in files}
        if resume:
            expect(self.apps.get(name) == name, "只允许恢复已在清单中的新应用")
            check_app(folder, name)
            desired = self.apps
        else:
            desired = add_app(self.apps, name)
            expect(not os.path.lexists(folder), "应用目录已存在，未覆盖任何文件")
            expect(name not in before[self.bench].decode().splitlines(), "应用已在 Bench 注册")
            display_name(name, title)
        bench_data = append_bench(before[self.bench], name)
        current = live_spec(self.root, self.apps)
        spec = live_spec(self.root, desired)
        validate_services(spec, desired, live=True)
        resolved = yaml.safe_load(spec)
        active = yaml.safe_load(before[self.compose])
        same = active == yaml.safe_load(current)
        if resume and not same:
            previous = live_spec(self.root, {key: val for key, val in self.apps.items() if key != name})
            same = active == yaml.safe_load(previous)
        expect(same, "当前 Compose 与仓库配置不一致，已停止以保护现场配置。")
        expect(
            set(self.apps.values()) - ({name} if resume else set())
            <= set(before[self.bench].decode().splitlines()),
            "之前的应用尚未完成注册，请先恢复。",
        )
        check()
        image = resolved["services"]["backend"]["image"]
        if not resume:
            staged = scaffold(tmp / "generated", name, title, image)
        self.validate_proposal(spec, tmp)
        if preview:
            print(
                f"预览通过，将创建 {folder}，挂载到 {len(SERVICES)} 个服务，安装到 {self.site}。本次未改动源码或站点。"
            )
            return
        existing = set(self.installed())
        expected = {"frappe", *self.apps.values()} - ({name} if resume else set())
        expect(expected <= existing, "当前站点缺少已登记的应用，请先完成上次安装")
        expect(resume or name not in existing, "站点中已有同名应用")
        if name not in existing:
            print("正在备份当前站点数据库。", flush=True)
            self.backup_site()
        expect(all(p.read_bytes() == data for p, data in before.items()), "配置已变更，请重新运行")
        moved = False
        switched = False
        installing = False
        try:
            if not resume:
                expect(not os.path.lexists(folder), "应用目录已被占用")
                staged.rename(folder)
                moved = True
                write(self.registry, (json.dumps(desired, indent=2) + "\n").encode())
                write(self.ignore, git_rules(before[self.ignore].decode(), desired).encode())
                check()
            expect(live_spec(self.root, desired) == spec, "应用模块列表或开发模式已变化，请重新核对")
            write(self.compose, spec.encode())
            print("正在加载应用代码及静态资源。", flush=True)
            switched = True
            self.converge()
            self.verify(desired)
            expect(self.bench.read_bytes() == before[self.bench], "apps.txt 有并发修改，请核对")
            write(self.bench, bench_data)
            installing = True
            if name not in existing:
                self.bench_cmd("install-app", name)
            self.bench_cmd("clear-cache")
            expect(existing | {name} <= set(self.installed()), "站点未返回完整安装清单")
        except BaseException:
            if installing or resume:
                print(
                    f"保留现有代码和挂载，排查后执行 ./manage new-app {name} --resume。不会自动卸载或覆盖数据库。"
                )
            else:
                for p in (self.registry, self.ignore, self.compose):
                    write(p, before[p])
                if switched:
                    try:
                        self.converge()
                    except BaseException:
                        print(
                            "已还原原配置，但服务恢复失败。请检查 ./manage status 和容器日志，确认服务恢复后再重试。"
                        )
                        raise
                if moved:
                    folder.rename(staged)
                print("尚未安装到数据库，已恢复原配置。")
            raise
        print(f"已安装 {name} 到 {self.site}。源码位于 {folder}，已核对 {len(SERVICES)} 个服务。")

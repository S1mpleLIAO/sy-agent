"""Frappe Desk writes standard DocTypes into the checkout only on the development site."""

import json
import os
from pathlib import Path
import re
import subprocess

import yaml

from app_registry import BENCH, SITE, expect, live_spec, valid_name

FRAPPE_UID = 1000
ACCESS = "system.posix_acl_access"


def config_path(root):
    return root / "runtime/frappe/state/sites" / SITE / "site_config.json"


def enabled(root):
    site = config_path(root)
    for file in (site, site.parent.parent / "common_site_config.json"):
        if file.is_file():
            config = json.loads(file.read_bytes())
            if "developer_mode" in config:
                value = config["developer_mode"]
                expect(value in (False, True, "0", "1"), "请检查 developer_mode 配置")
                return bool(int(value))
    return False


def doctype_mounts(root, apps):
    """Only declared module directories. The pending new-app scaffold has one same-name module."""
    base = root / "apps"
    pairs = []
    for folder, package in apps.items():
        valid_name(folder)
        valid_name(package)
        app = base / folder
        if not app.exists() and folder == package:
            modules = [package]
        else:
            source = app / package / "modules.txt"
            expect(source.resolve() == source and source.is_file(), f"{folder} 模块清单无效")
            modules = [v.strip() for v in source.read_text().splitlines() if v.strip()]
        expect(modules, f"{package} 未声明模块")
        for label in modules:
            module = label.lower().replace(" ", "_").replace("-", "_")
            expect(re.fullmatch(r"[\w]+", module), f"不支持的模块名 {label}")
            rel = Path(folder, package, module, "doctype")
            path = base / rel
            expect(
                path.resolve() == path and (not path.exists() or path.is_dir()),
                f"禁止链接或无效目录 {rel}",
            )
            dest = f"{BENCH}/apps/{package}/{package}/{module}/doctype"
            expect((path, dest) not in pairs, f"模块重复 {label}")
            pairs.append((path, dest))
    return pairs


def with_dev_mounts(text, root, apps, mode=None):
    if not (enabled(root) if mode is None else mode):
        return text
    spec = yaml.safe_load(text)
    backend = spec["services"]["backend"]
    # Compose uses an anchor shared by workers and the websocket server. Detach before adding any bind.
    bindings = [
        f"../../{p.relative_to(root)}:{dest}:rw" for p, dest in doctype_mounts(root, apps)
    ]
    backend["volumes"] = [*backend["volumes"], *bindings]
    backend["environment"] = {**backend.get("environment", {}), "PYTHONDONTWRITEBYTECODE": "1"}
    return yaml.safe_dump(spec, sort_keys=False, allow_unicode=True)


def validate_runtime(deployment, apps, actual):
    """Reject unexpected writable app mounts, including accidental inheritance by workers."""
    mode = enabled(deployment.root)
    pairs = doctype_mounts(deployment.root, apps) if mode else []
    expected = {("backend", str(path), dest) for path, dest in pairs}
    expect(actual == expected, "实际可写挂载与开发模式不一致，请核对 Compose")
    deployment.run(
        "exec",
        "-T",
        "-u",
        str(FRAPPE_UID),
        "backend",
        "env/bin/python",
        "-B",
        "-c",
        """
import frappe,os,sys
from pathlib import Path
frappe.init(site=sys.argv[1],sites_path='sites')
if int(frappe.conf.get("developer_mode",0))!=int(sys.argv[2]):
    raise SystemExit('Frappe 实际模式与配置不符')
for d in sys.argv[3:]:
    path=Path(d)
    if not path.is_dir() or os.access(path.parent, os.W_OK):
        raise SystemExit('应用目录保护异常 '+d)
    for p in (path,*path.rglob('*')):
        if (p.is_dir() or p.suffix in ('.json','.py','.js')) and not os.access(p,os.W_OK):
            raise SystemExit('Frappe 无写入权限 '+str(p))
frappe.destroy()
""",
        deployment.site,
        str(int(mode)),
        *[dest for _, dest in pairs],
    )


class Permissions:
    """Grant a named user ACL on existing source only. Never change ownership or replace pre-existing ACLs."""

    def __init__(self, root, apps):
        self.root = root
        self.paths = [p for p, _ in doctype_mounts(root, apps)]
        self.file = root / "runtime/frappe/state/doctype-access.json"
        self.managed = json.loads(self.file.read_bytes()) if self.file.exists() else {}
        self.previous = {}
        self.created = []

    def apply(self, mode):
        for directory in self.paths:
            if not directory.exists():
                if not mode:
                    continue
                expect((directory.parent / "__init__.py").is_file(), f"缺少模块 {directory.parent}")
                directory.mkdir()
                self.created.append(directory)
            for path in [directory, *directory.rglob("*")]:
                expect(not path.is_symlink(), f"DocType 源码中有链接 {path}")
                if not path.is_dir() and path.suffix not in (".json", ".py", ".js"):
                    continue
                st = path.stat()
                expect(
                    path.is_dir() or (path.is_file() and st.st_nlink == 1),
                    f"不处理特殊文件或硬链接 {path}",
                )
                key = str(path.relative_to(self.root))
                acl = os.getxattr(path, ACCESS) if ACCESS in os.listxattr(path) else None
                if mode:
                    if st.st_uid == FRAPPE_UID or acl is not None:
                        continue
                    self.previous[path] = (None, st.st_mode & 0o7777)
                    rights = "rwx" if path.is_dir() else "rw-"
                    subprocess.run(["setfacl", "-m", f"u:{FRAPPE_UID}:{rights}", str(path)], check=True)
                    self.managed[key] = [st.st_ino, os.getxattr(path, ACCESS).hex(), st.st_mode & 0o7777]
                elif acl and self.managed.get(key, [])[:2] == [st.st_ino, acl.hex()]:
                    self.previous[path] = (acl, st.st_mode & 0o7777)
                    os.removexattr(path, ACCESS)
                    # Linux keeps the ACL mask as group bits when removing the extended ACL.
                    os.chmod(path, self.managed[key][2])

    def commit(self, mode):
        from new_app import write

        if mode and self.managed:
            write(self.file, (json.dumps(self.managed, indent=2) + "\n").encode())
        elif not mode:
            self.file.unlink(missing_ok=True)

    def undo(self):
        for path, (acl, mode) in self.previous.items():
            if acl is None:
                if ACCESS in os.listxattr(path):
                    os.removexattr(path, ACCESS)
            else:
                os.setxattr(path, ACCESS, acl)
            os.chmod(path, mode)
        for directory in reversed(self.created):
            if not any(directory.iterdir()):
                directory.rmdir()


def switch(deployment, mode, tmp):
    from new_app import write

    root = deployment.root
    site = config_path(root)
    compose = deployment.compose
    expect(all(p.is_file() and not p.is_symlink() for p in (site, compose)), "站点配置不存在或为符号链接")
    before = compose.read_bytes()
    old = site.read_bytes()
    current = live_spec(root, deployment.apps)
    expect(yaml.safe_load(before) == yaml.safe_load(current), "现有 Compose 与源码配置不一致，未覆盖部署")
    desired = live_spec(root, deployment.apps, mode=mode)
    deployment.validate_proposal(desired, tmp)
    config = json.loads(old)
    config["developer_mode"] = int(mode)
    updated = (json.dumps(config, ensure_ascii=False, indent=1) + "\n").encode()
    changed = enabled(root) != mode or yaml.safe_load(before) != yaml.safe_load(desired)
    permissions = Permissions(root, deployment.apps)
    expect(site.read_bytes() == old and compose.read_bytes() == before, "配置有并发修改，请重试")
    try:
        permissions.apply(mode)
        if changed:
            write(compose, desired.encode())
            write(site, updated)
            reload_backend(deployment)
        deployment.verify(deployment.apps)
        permissions.commit(mode)
    except BaseException:
        write(site, old)
        write(compose, before)
        permissions.undo()
        if changed:
            reload_backend(deployment)
        raise
    if mode:
        print("开发模式已开启，仅 Frappe 后端可写入以下 DocType 目录。")
        for path in permissions.paths:
            print(path)
    else:
        print("开发模式已关闭，所有应用源码挂载已恢复只读。")


def reload_backend(deployment):
    deployment.run(
        "up", "-d", "--no-deps", "--pull", "never", "--wait", "--wait-timeout", "150", "backend"
    )
    deployment.bench_cmd("clear-cache")
    # Nginx upstream addresses may have changed when Docker recreated the backend.
    deployment.run("exec", "-T", "frontend", "nginx", "-s", "reload")

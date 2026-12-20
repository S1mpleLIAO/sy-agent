"""Registry, validation and mounts shared by site deployment and portable assembly."""

import ast
import json
import keyword
import re
import sys
import tomllib

import yaml

BENCH = "/home/frappe/frappe-bench"
PYTHON = "python3.14"
SITE = "procurement.localhost"
SERVICES = ("backend", "frontend")
RESERVED = (
    set(sys.stdlib_module_names)
    | set(keyword.kwlist)
    | {
        "apps",
        "assets",
        "bench",
        "config",
        "deploy",
        "erpnext",
        "frappe",
        "hooks",
        "logs",
        "build",
        "data",
        "backup",
        "backups",
        "coverage",
        "db",
        "demo",
        "dist",
        "files",
        "imports",
        "private",
        "releases",
        "secret",
        "sso",
        "uploads",
        "vendor",
        "node_modules",
        "routing",
        "secrets",
        "setup",
        "sites",
        "state",
        "tests",
        "venv",
        "www",
    }
)
MARK = "      # @frappe-apps\n"
START = "# BEGIN managed Frappe apps\n"
END = "# END managed Frappe apps\n"


def expect(ok, message):
    if not ok:
        raise ValueError(message)


def valid_name(name):
    expect(
        isinstance(name, str)
        and 2 <= len(name) <= 64
        and re.fullmatch(r"[a-z][a-z0-9]*(?:_[a-z0-9]+)*", name)
        and name not in RESERVED
        and not name.startswith("token")
        and "credential" not in name,
        "应用名须为 2 至 64 位小写英文、数字和单下划线，以字母开头，且不能使用保留名称。",
    )


def unique_pairs(items):
    result = {}
    for folder, package in items:
        valid_name(folder)
        valid_name(package)
        expect(not ({folder, package} & (set(result) | set(result.values()))), "目录名或应用名重复")
        result[folder] = package
    return result


def read_apps(folder):
    apps = json.loads((folder / "apps.json").read_text(), object_pairs_hook=unique_pairs)
    expect(isinstance(apps, dict) and apps.get("procurement") == "senyuan", "缺少现有采购应用映射")
    return apps


def add_app(apps, name):
    valid_name(name)
    expect(name not in apps and name not in apps.values(), "此名称已被目录或应用使用，未覆盖任何代码。")
    return {**apps, name: name}


def check_app(path, name):
    """Validate files without importing code from the host checkout."""
    valid_name(name)
    required = [
        "pyproject.toml",
        f"{name}.pth",
        f"{name}/__init__.py",
        f"{name}/hooks.py",
        f"{name}/modules.txt",
        f"{name}/public",
    ]
    expect(
        not path.is_symlink() and path.is_dir() and not (path / ".git").exists(),
        f"{path.name} 须是仓库内的独立目录，不能含嵌套 Git 仓库",
    )
    for rel in required:
        p = path / rel
        expect(
            p.resolve().is_relative_to(path.resolve())
            and not p.is_symlink()
            and (p.is_dir() if rel.endswith("/public") else p.is_file()),
            f"缺失或无效的应用文件 {name}/{rel}",
        )
    expect(
        (path / f"{name}.pth").read_text().splitlines() == [f"{BENCH}/apps/{name}"],
        f"{name}.pth 路径错误",
    )
    project = tomllib.loads((path / "pyproject.toml").read_text())["project"]["name"]
    expect(project.replace("-", "_") == name, f"{name} 的 pyproject.toml 包名不匹配")
    hooks = ast.parse((path / name / "hooks.py").read_text())
    ids = [
        stmt.value.value
        for stmt in hooks.body
        if isinstance(stmt, ast.Assign)
        and any(isinstance(t, ast.Name) and t.id == "app_name" for t in stmt.targets)
        and isinstance(stmt.value, ast.Constant)
    ]
    expect(ids == [name], f"{name} 的 hooks.py 应用名不匹配")
    expect(bool((path / name / "modules.txt").read_text().strip()), f"{name} 未声明模块")
    return required[:-1]


def git_rules(original, apps):
    expect(original.count(START) == original.count(END) == 1, "请检查 .gitignore 中的应用区段")
    prefix, tail = original.split(START)
    suffix = tail.split(END)[1]
    return prefix + START + "".join(f"!/apps/{n}/\n" for n in apps if n != "procurement") + END + suffix


def mounts(folder, package, live=False):
    source = ("../../apps/" if live else "./") + folder
    return [
        (source, f"{BENCH}/apps/{package}"),
        (f"{source}/{package}.pth", f"{BENCH}/env/lib/{PYTHON}/site-packages/{package}.pth"),
        (f"{source}/{package}/public", f"{BENCH}/assets/{package}"),
    ]


def render(template, apps):
    expect(template.count(MARK) == 2, "Compose 模板须包含后端与网关两个挂载位置")
    lines = "".join(
        f"      - {src}:{dest}:ro\n"
        for directory, name in apps.items()
        for src, dest in mounts(directory, name)
    )
    return template.replace(MARK, lines)


def live_compose(portable, apps):
    expect(portable.count("./routing/frappe.conf.template") == 1, "网关挂载已变化，请复核")
    for folder, name in apps.items():
        for (src, target), (dst, _) in zip(mounts(folder, name), mounts(folder, name, True)):
            token = f"      - {src}:{target}:ro\n"
            expect(portable.count(token) == 2, f"应用挂载不完整 {name}")
            portable = portable.replace(token, f"      - {dst}:{target}:ro\n")
    from topology import compact
    return compact(portable.replace(
        "./routing/frappe.conf.template", "../../docker/frappe/routing/frappe.conf.template"
    ))


def live_spec(root, apps, mode=None):
    from dev_mode import with_dev_mounts
    from integration import read
    from urllib.parse import urlsplit

    cfg = read(root / "runtime/config/development.json")
    template = (root / "docker/frappe/compose.yaml.in").read_text()
    spec = render(template, apps).replace("192.0.2.10:18384", urlsplit(cfg["frappe"]).netloc)
    spec=live_compose(spec, apps)
    if 'weknora' in cfg:
        # Fresh sites use the internal connector, without the legacy identity proxy.
        doc=yaml.safe_load(spec)
        frontend=doc['services']['frontend']
        doc['networks'].pop('sy-login')
        frontend['networks'].pop('sy-login')
        frontend['volumes']=[x.replace('../../docker/frappe/routing/','./routing/')
                             for x in frontend['volumes'] if not x.startswith('../sso/')]
        spec=yaml.safe_dump(doc,sort_keys=False,allow_unicode=True)
    return with_dev_mounts(spec, root, apps, mode)


def validate_services(spec, apps, live=False):
    services = yaml.safe_load(spec)["services"]
    for service in SERVICES:
        actual = services[service]["volumes"]
        for folder, name in apps.items():
            for src, dest in mounts(folder, name, live):
                expect(actual.count(f"{src}:{dest}:ro") == 1, f"{service} 缺少 {name} 的只读挂载")

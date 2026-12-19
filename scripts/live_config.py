"""Convert a rendered, private assembly into paths for the existing single checkout."""

import os
from pathlib import Path

import yaml


def configs(assembly: Path, server_image: str, root: Path | None = None) -> tuple[bytes, bytes]:
    """Keep secrets, site state, generated files and the upstream deployment outside Git."""
    from app_registry import live_compose, read_apps, validate_services

    apps = read_apps(assembly / "frappe")
    frappe = live_compose((assembly / "frappe/compose.yaml").read_text(), apps)
    if root is not None:
        from dev_mode import with_dev_mounts

        frappe = with_dev_mounts(frappe, root, apps)
    validate_services(frappe, apps, live=True)
    template = (assembly / "knowwork/src/deploy/sy-proxy.yml").read_text()
    template = template.replace("../web/dist:", "../../static:")
    template = template.replace(
        "./guard.py:/guard.py:ro", "../../../../docker/knowwork/guard.py:/guard.py:ro"
    )
    cfg = yaml.safe_load(template)
    services = cfg["services"]
    services["sy-engine"]["group_add"] = [str(os.stat("/var/run/docker.sock").st_gid)]
    for service in ["api", "worker"]:
        services[service]["image"] = server_image
    for env in [cfg["x-net"], *(s.get("environment", {}) for s in services.values())]:
        if "HTTPS_PROXY" in env:
            env["HTTPS_PROXY"] = os.environ.get("SY_HTTPS_PROXY", "")
    return frappe.encode(), yaml.safe_dump(cfg, sort_keys=False).encode()

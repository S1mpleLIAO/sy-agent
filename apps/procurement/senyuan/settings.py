"""Request-local integration settings. Never return a whole config to a browser."""

import json
from pathlib import Path
from urllib.parse import urlsplit

import frappe


def integration():
    cached = getattr(frappe.local, "sy_integration", None)
    if cached is None:
        path = Path(frappe.get_site_path("private", "sy-settings.json"))
        cached = json.loads(path.read_text())
        for key in ("frappe", "weknora" if "weknora" in cached else "knowwork"):
            u = urlsplit(cached[key])
            if (
                u.scheme not in ("http", "https")
                or not u.hostname
                or u.username
                or u.password
                or u.path
                or u.query
                or u.fragment
            ):
                raise ValueError("无效的应用地址")
        if type(cached["upload_mb"]) is not int or not 1 <= cached["upload_mb"] <= 10:
            raise ValueError("上传大小应为 1 至 10 MB")
        frappe.local.sy_integration = cached
    return cached


def procurement_url():
    return integration()["frappe"] + "/procurement"


def upload_limit():
    return integration()["upload_mb"] * 1024**2

"""Private account binding for the KnowWork administrator. No generic role elevation."""

import json
from pathlib import Path

import frappe

from senyuan.settings import integration


def _admin():
    return frappe.session.user == "Administrator" and bool(
        frappe.db.get_value("User", "Administrator", "enabled")
    )


@frappe.whitelist(allow_guest=True, methods=["GET"])
def admin_gate():
    frappe.local.response_headers["Cache-Control"] = "no-store"
    if not _admin() or not frappe.request.cookies.get("sid") or frappe.request.headers.get("Authorization"):
        frappe.local.response.http_status_code = 403
        return False
    return True


@frappe.whitelist(methods=["GET"])
def profile():
    frappe.local.response_headers["Cache-Control"] = "no-store"
    kind, _, key = frappe.request.headers.get("Authorization", "").partition(" ")
    if kind.lower() != "bearer" or not key or not _admin():
        frappe.throw("仅限指定管理员。", frappe.PermissionError)
    config = json.loads(Path(frappe.get_site_path("private", "kw-admin-binding.json")).read_text())
    if config["client"] != integration()["client"]:
        frappe.throw("管理员单点登录配置不一致。", frappe.PermissionError)
    token = frappe.get_doc("OAuth Bearer Token", key, for_update=True)
    if (
        token.client != config["client"]
        or token.user != "Administrator"
        or token.scopes != "sy_knowwork_login"
        or token.status != "Active"
    ):
        frappe.throw("登录令牌无效。", frappe.PermissionError)
    frappe.db.set_value("OAuth Bearer Token", key, "status", "Revoked")
    frappe.local.flags.commit = True
    return dict(sub="frappe-" + config["client"] + "-Administrator", name="森远管理员", email=config["admin"])

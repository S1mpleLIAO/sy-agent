"""用户身份和 MCP 访问范围。"""

import hashlib

import frappe
import frappe.sessions

from senyuan.access import check

ALLOWED = {
    "senyuan.agent.ask",
    "senyuan.agent.inspect_plan",
    "senyuan.agent.prepare",
    "senyuan.agent.who",
    "senyuan.api.recommend_suppliers",
}


def guard():
    req = frappe.request
    if req.path.rstrip("/") != "/api/v2/mcp":
        return
    body = req.get_json(silent=True) or {}
    if not isinstance(body, dict):
        frappe.throw("请求无效", frappe.PermissionError)
    from senyuan.native_auth import METHODS, authorize

    authorize(req, body)
    if body.get("method") != "tools/call":
        return
    p = body.get("params") or {}
    if (
        not isinstance(p, dict)
        or p.get("name") != "call_method"
        or not isinstance(p.get("arguments"), dict)
        or p["arguments"].get("method") not in (ALLOWED | METHODS)
    ):
        frappe.throw("采购站点只开放查询和预览工具，请在工作台确认变更。", frappe.PermissionError)
    check()


def principal():
    check()
    u = frappe.session.user
    if not frappe.db.get_value("User", u, "enabled"):
        frappe.throw("账号已停用", frappe.PermissionError)
    return hashlib.sha256((frappe.session.sid + "|" + u).encode()).hexdigest()


def who():
    return dict(
        identity=principal()[:20], role="管理员" if frappe.session.user == "Administrator" else "采购员"
    )

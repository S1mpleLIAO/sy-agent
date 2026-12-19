import frappe
from senyuan.settings import integration
from senyuan.access import check

no_cache = 1


def get_context(context):
    if frappe.session.user == "Guest":
        frappe.local.flags.redirect_location = "/login?redirect-to=%2Fprocurement"
        raise frappe.Redirect
    check()
    context.no_cache = 1
    cfg = integration()
    context.sy_origin = cfg["knowwork"]
    context.sy_upload = cfg["upload_mb"]
    context.csrf_token = frappe.sessions.get_csrf_token()
    frappe.local.flags.commit = True
    context.sy_admin = frappe.session.user == "Administrator"
    context.sy_channel = ""
    if not cfg["assistant"]:
        return
    if context.sy_admin or "森远采购员" in frappe.get_roles():
        from senyuan.www.syassistant import _config

        try:
            context.sy_channel = _config()["key"]
        except (OSError, ValueError, KeyError):
            frappe.log_error(title="采购助手配置不可用")

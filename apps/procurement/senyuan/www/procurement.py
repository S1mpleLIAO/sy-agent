from urllib.parse import urlsplit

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
    url = urlsplit(frappe.conf.get("sy_weknora_origin") or "")
    context.sy_weknora = ""
    if url.scheme in ("http", "https") and url.hostname and not url.username and not url.password:
        context.sy_weknora = f"{url.scheme}://{url.netloc}/api/v1/auth/oidc/start"
    context.sy_upload = cfg["upload_mb"]
    context.csrf_token = frappe.sessions.get_csrf_token()
    frappe.local.flags.commit = True

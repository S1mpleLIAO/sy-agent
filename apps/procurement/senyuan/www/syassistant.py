"""KnowWork procurement member channel. No procurement data is passed to the agent."""

import base64
import hashlib
import hmac
import json
import secrets
import time
from pathlib import Path
import frappe
from senyuan.settings import integration
from senyuan.access import check

no_cache = 1


def _config():
    check()
    cfg = integration()
    if not cfg["assistant"]:
        frappe.throw("智能助手暂未开放", frappe.PermissionError)
    auth = json.loads(Path(frappe.get_site_path("private", "sy-assistant.json")).read_text())
    return dict(auth, key=cfg["web_key"])


def get_context(context):
    if frappe.session.user == "Guest":
        frappe.local.flags.redirect_location = "/login?redirect-to=%2Fsyassistant"
        raise frappe.Redirect
    context.no_cache = 1
    cfg = integration()
    if "weknora" in cfg:
        frappe.local.flags.redirect_location = "/procurement"
        raise frappe.Redirect
    context.sy_origin = cfg["knowwork"]
    context.sy_upload = cfg["upload_mb"]
    context.web_key = _config()["key"]
    context.csrf_token = frappe.sessions.get_csrf_token()
    frappe.local.flags.commit = True


def _enc(b):
    return base64.urlsafe_b64encode(b).rstrip(b"=")


@frappe.whitelist(methods=["POST"])
def login_ticket():
    config = _config()
    now = int(time.time())
    user_id = frappe.get_cached_value("User", frappe.session.user, "creation")
    user_code = frappe.session.user + "|" + str(user_id)
    sub = hmac.digest(config["salt"].encode(), user_code.encode(), "sha256").hex()
    claims = {
        "sub": "sy-" + sub,
        "name": "采购用户" + sub[:6],
        "groups": ["sy-procurement"],
        "iat": now,
        "exp": now + 60,
        "jti": secrets.token_hex(16),
    }
    from senyuan.native_auth import remember

    remember(claims, config)
    msg = _enc(b'{"alg":"HS256","typ":"JWT"}') + b"." + _enc(json.dumps(claims).encode())
    frappe.local.response_headers["Cache-Control"] = "no-store"
    return (msg + b"." + _enc(hmac.digest(config["secret"].encode(), msg, "sha256"))).decode()

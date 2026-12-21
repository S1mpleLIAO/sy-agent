"""Desk entry and live access decisions for the WeKnora connector."""
import hashlib
import hmac
import json
from pathlib import Path
from urllib.parse import urlsplit

import frappe

MANAGER = "森远智能体管理员"
BUYER = "森远采购员"


def install_role():
    if not frappe.db.exists("Role", MANAGER):
        frappe.get_doc(dict(doctype="Role", role_name=MANAGER, desk_access=1)).insert(ignore_permissions=True)
    # Admin-only users need the login grant, never the procurement MCP grant.
    origin = frappe.conf.get("sy_weknora_origin")
    if origin:
        name = frappe.db.exists("OAuth Client", {
            "app_name":"WeKnora 登录", "scopes":"openid",
            "default_redirect_uri":origin.rstrip("/") + "/api/v1/auth/oidc/callback",
        })
        if name:
            client = frappe.get_doc("OAuth Client", name)
            if MANAGER not in {r.role for r in client.allowed_roles}:
                client.append("allowed_roles", {"role": MANAGER})
                client.save(ignore_permissions=True)


def permissions():
    user = frappe.session.user
    if not user or user == "Guest":
        return None
    row = frappe.db.get_value("User", user, ["enabled", "email"], as_dict=True)
    if not row or not row.enabled or not row.email:
        return None
    roles = set(frappe.get_all("Has Role", filters={"parenttype":"User","parent":user},
                               pluck="role"))
    admin = user == "Administrator"
    return dict(email=row.email.lower(), manager=admin or MANAGER in roles, buyer=admin or BUYER in roles)


def extend_bootinfo(bootinfo):
    origin = frappe.conf.get("sy_weknora_origin") or ""
    url = urlsplit(origin)
    if (url.scheme not in ("http","https") or not url.hostname or url.username or url.password
            or url.path not in ("","/") or url.query or url.fragment):
        return
    apps = bootinfo.get("app_data")
    if apps is None:
        return
    apps[:] = [a for a in apps if a.get("app_name") != "senyuan_agents"]
    if (permissions() or {}).get("manager"):
        apps.append(dict(on_apps_screen=True, sequence_id=2, app_name="senyuan_agents",
                         app_title="智能体管理", app_logo_url="/assets/senyuan/agents.svg",
                         app_route=origin.rstrip("/")+"/sy-console", desk_route="", dock=[]))


def _shared():
    return json.loads(Path(frappe.get_site_path("private","wk-connector.json")).read_text())["secret"]


def _session_key():
    return "sy:wk:login:" + hashlib.sha256(frappe.session.sid.encode()).hexdigest()


@frappe.whitelist(methods=["GET"])
def grant():
    """Internal nginx subrequest. Only trust the connector's verified WeKnora identity."""
    headers = frappe.request.headers
    if not hmac.compare_digest(_shared(), headers.get("X-Sy-WK","")):
        frappe.throw("仅限内部连接器", frappe.PermissionError)
    who = permissions()
    if not who or not (who["manager"] or who["buyer"]):
        frappe.throw("无工作区权限", frappe.PermissionError)
    if not frappe.request.cookies.get("sid") or frappe.request.cookies["sid"] != frappe.session.sid:
        frappe.throw("需要有效的工作台会话", frappe.PermissionError)
    token = headers.get("X-Sy-Verified-Session")
    if token:
        from frappe.utils.password import encrypt
        if headers.get("X-Sy-Account","").lower() != who["email"]:
            frappe.throw("工作台账号不一致", frappe.PermissionError)
        # WeKnora's native logout revokes this user's sessions. Keep only a short-lived,
        # encrypted session reference in site Redis, never in Desk boot data or source.
        frappe.cache.set_value(_session_key(), encrypt(token), expires_in_sec=86400)
    frappe.local.response_headers["Cache-Control"] = "no-store"
    return who


def on_logout(login_manager=None):
    if not frappe.conf.get("sy_weknora_origin") or frappe.session.user == "Guest":
        return
    try:
        key = _session_key()
        wrapped = frappe.cache.get_value(key)
        if not wrapped:
            return
        import requests
        from frappe.utils.password import decrypt
        with requests.Session() as client:
            client.trust_env = False
            r = client.post("http://wk-procure:9001/portal/logout",
                            headers={"X-Sy-WK":_shared(),"Authorization":"Bearer "+decrypt(wrapped)},
                            timeout=4,allow_redirects=False)
        if r.status_code not in (200, 204, 401):
            raise RuntimeError("logout")
        frappe.cache.delete_value(key)
    except Exception:
        # Frappe must still invalidate sid if the other service is offline.
        frappe.log_error(title="智能体退出联动未完成",message="工作台已请求退出，请检查连接器可用性。")

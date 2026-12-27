"""Native session and role checks shared by nginx and the OIDC landing page."""
import hashlib
import hmac
import os
from pathlib import Path
import re
from urllib.parse import urlsplit

import requests

APP = "http://app:8080/api/v1/"
KEY = os.environ["WK_SY_KEY"]
SITE = os.environ["SY_FRAPPE_ORIGIN"]
WORKSPACE = 10000


def reserved(email):
    expected = Path("owner.sha").read_text().strip()
    return hmac.compare_digest(hashlib.sha256(email.lower().encode()).hexdigest(), expected)


def call(method, url, **kwargs):
    with requests.Session() as session:
        session.trust_env = False
        return session.request(method, url, allow_redirects=False, timeout=5, **kwargs)


def frappe_grant(sid, user=None, token=None):
    if not re.fullmatch(r"[a-zA-Z0-9_-]{12,256}",sid):
        return None
    headers = {"Host":urlsplit(SITE).netloc, "X-Frappe-Site-Name":"procurement.localhost",
               "X-Sy-WK":KEY, "Cookie":"sid="+sid,"Accept":"application/json"}
    if user and token:
        headers.update({"X-Sy-Account":user["email"],"X-Sy-Verified-Session":token})
    res = call("GET","http://backend:8000/api/method/senyuan.wk_portal.grant",headers=headers)
    return res.json()["message"] if res.status_code==200 else None


def can_manage(who, role):
    return bool(who and who.get("manager") and role=="admin")


def viewer_route(path,method):
    # Native chat lists agents and uses personal MCP OAuth. Keep administrative writes,
    # catalog source and workspace management outside that surface.
    if re.match(r"^/api/v1/(?:system/admin|skills/catalog|tenants/[^/]+/members)(?:/|$)",path):
        return False
    if re.match(r"^/api/v1/mcp-services/[^/]+/(?:tool-approvals|credentials)(?:/|$)",path):
        return False
    if method in ("GET","HEAD","OPTIONS"):
        return True
    if re.fullmatch(r"/api/v1/mcp-services/[^/]+/(?:metadata/refresh|oauth/[^/]+)/?",path):
        return True
    return not re.match(r"^/api/v1/(?:agents|mcp-services|sandbox-configs|models)(?:/|$)",path)


def authorize(env):
    path=env["PATH_INFO"]
    sid=env.get("HTTP_X_SY_SID","")
    bearer=env.get("HTTP_AUTHORIZATION","")
    target=env.get("HTTP_X_SY_RESOURCE","")
    method=env.get("HTTP_X_SY_METHOD","GET")
    # Raw file uploads (including drag/drop) may not bypass the bid review.
    kb=os.getenv("SY_BID_KB")
    if kb and method=="POST" and target.rstrip("/")=="/api/v1/knowledge-bases/"+kb+"/knowledge/file":
        return False
    if path=="/portal/entry":
        return bool((frappe_grant(sid) or {}).get("manager"))
    if path=="/portal/page":
        # Allow a standalone owner to load the shell when Frappe is not logged in.
        # The SPA additionally checks its actual native token before mounting.
        if not sid or sid=="Guest":
            return True
        return bool((frappe_grant(sid) or {}).get("manager"))
    if path not in ("/portal/api","/portal/manager"):
        return False
    check_page=path=="/portal/manager"
    if not check_page and (not bearer or target in ("/api/v1/auth/logout","/api/v1/auth/login",
                                                     "/api/v1/auth/refresh")):
        return True  # native auth enforces its own public routes and login requirements
    if not bearer.startswith("Bearer "):
        return False
    r=call("GET",APP+"auth/me",headers={"Authorization":bearer,"X-Tenant-ID":str(WORKSPACE)})
    if r.status_code!=200:
        return None
    data=r.json()
    me=data.get("data",data)
    user=me["user"]
    if not user.get("is_active"):
        return False
    role=next((x["role"] for x in me.get("memberships",[]) if int(x["tenant_id"])==WORKSPACE),None)
    if role=="owner" and user.get("is_system_admin") and reserved(user["email"]):
        return True
    if role not in ("viewer","admin"):
        return False
    remember=check_page or target.rstrip("/")=="/api/v1/auth/me"
    who=frappe_grant(sid,user,bearer[7:] if remember else None)
    if not who or who["email"]!=user["email"].lower():
        return False
    if can_manage(who,role):
        return True
    return (not check_page and role=="viewer" and who["buyer"] and viewer_route(target,method))


def handle(env, ret):
    try:
        if env["PATH_INFO"]=="/portal/logout":
            if env["REQUEST_METHOD"]!="POST" or not hmac.compare_digest(env.get("HTTP_X_SY_WK",""),KEY):
                return ret({},403)
            r=call("POST",APP+"auth/logout",headers={"Authorization":env["HTTP_AUTHORIZATION"]},json={})
            return ret({},r.status_code)
        ok=authorize(env)
        return ret({"allowed":bool(ok)},200 if ok else (401 if ok is None else 403))
    except (requests.RequestException,ValueError,KeyError,TypeError,OSError):
        return ret({"allowed":False},403)

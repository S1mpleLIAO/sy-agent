"""Bind a member's signed embed sign-in to a short-lived, procurement-only Frappe MCP credential."""
import hashlib,hmac,re
import frappe
from frappe.sessions import hash_sid
from senyuan.access import check

METHODS={'senyuan.native.query','senyuan.native.fields','senyuan.native.plan_import','senyuan.native.build_ledger'}
DISCOVERY={'initialize','notifications/initialized','server/discover','tools/list','ping'}

def remember(claims,config):
    user=frappe.session.user
    check()
    key=hmac.digest(config['secret'].encode(),('sy-mcp-v1|'+claims['jti']).encode(),'sha256').hex()
    frappe.cache.set_value('sy:kw:'+hashlib.sha256(key.encode()).hexdigest(),
        [user,hash_sid(frappe.session.sid),str(frappe.db.get_value('User',user,'creation'))],expires_in_sec=7200)

def authorize(request,body):
    key=request.headers.get('X-Sy-Member','')
    if not key:return
    deny=lambda:frappe.throw('采购授权已失效，请刷新采购工作台',frappe.PermissionError)
    if request.method!='POST' or request.cookies.get('sid') not in (None,'','Guest') or request.headers.get('Authorization') or not re.fullmatch('[a-f0-9]{64}',key):deny()
    method=body.get('method')
    if method not in DISCOVERY:
        p=body.get('params') or {}
        if (method!='tools/call' or not isinstance(p,dict) or p.get('name')!='call_method'
            or not isinstance(p.get('arguments'),dict) or p['arguments'].get('method') not in METHODS):deny()
    tag=hashlib.sha256(key.encode()).hexdigest()
    state=frappe.cache.get_value('sy:kw:'+tag)
    if not state:
        if method not in DISCOVERY or not frappe.cache.get_value('sy:discovery:'+tag):deny()
        # Only for initial server registration, no business methods.
        user='Administrator'
    else:
        user,sid,created=state
        if not frappe.db.sql("select 1 from `tabSessions` where sid=%s and user=%s and status='Active'",(sid,user)):deny()
        if str(frappe.db.get_value('User',user,'creation'))!=created:deny()
    if not frappe.db.get_value('User',user,'enabled'):deny()
    frappe.set_user(user)
    check()
    frappe.flags.sy_kw=True


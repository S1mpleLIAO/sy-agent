"""Server-side selection and short-lived approvals, separated by buyer and native session."""
import hashlib
import json
import re
import secrets
import time
import frappe
from .access import check
from .services import common as a
from .services.confirmation import _apply_confirmed
from .wk_scope import merge

LIFE = 600
DRAFT_LIFE = 86400


def _key(kind, identifier):
    return "sy:wk:"+kind+":"+hashlib.sha256(json.dumps(
        [frappe.local.site,frappe.session.user,identifier]).encode()).hexdigest()


def _read(key):
    return frappe.cache.get_value(key,use_local_cache=False) or {}


def _save(key, value, ttl):
    frappe.cache.set_value(key,value,expires_in_sec=ttl)
    a.require(_read(key).get("version")==value["version"], "暂时无法保存核对单")


def _review(kind, result, summary, columns, rows, warnings):
    if not result.get("ticket"):
        return result
    handle = secrets.token_hex(18)
    rec = frappe.flags.sy_review
    rec.update(handle=handle, ticket=result["ticket"], kind=kind, summary=summary, rows=rows,
               columns=columns, warnings=warnings, expires=int(time.time())+LIFE)
    return dict(review=summary,ticket=handle,valid_minutes=10,warnings=result.get("warnings",[]))


def _latest(handle):
    a.require(isinstance(handle,str) and re.fullmatch("[a-f0-9]{36}",handle), "无效核对单")
    rec=_read(_key("preview",handle))
    a.require(rec and rec["expires"]>time.time() and
              _read(rec["key"]).get("version")==rec["version"],"核对单已失效，请重新预览")
    return rec


@frappe.whitelist(methods=["GET"])
def details(handle):
    check()
    frappe.local.response_headers["Cache-Control"]="no-store"
    rec=_latest(handle)
    return {k:rec[k] for k in ("kind","summary","columns","rows","warnings","expires")}


@frappe.whitelist(methods=["POST"])
def displayed(handle):
    """Fail closed if a client lacks the full list, including after an upstream UI change."""
    check()
    rec=_latest(handle)
    frappe.cache.set_value(_key("shown",handle),rec["version"],expires_in_sec=LIFE)
    return True


def _available(no):
    from .dialog import get_plan
    return [int(l["n"]) for l in get_plan(no)["lines"] if float(l["remaining"])>0]


def run(action, d, importer, ledger):
    ctx=d.pop("_context",{})
    thread=ctx.get("session")
    message=ctx.get("message")
    a.require(all(isinstance(v,str) and re.fullmatch(r"[a-zA-Z0-9_.:-]{1,140}",v) for v in (thread,message)),
              "请从当前采购会话发起")
    key=_key("draft",thread)
    with frappe.cache.lock(key+":lock",timeout=100,blocking_timeout=8):
        state=_read(key)
        if action in ("confirm_import","confirm_ledger"):
            handle=d["ticket"]
            rec=_latest(handle)
            a.require(rec["key"]==key and action=="confirm_"+rec["kind"] and
                      rec["message"]==message and rec["summary"]==d.get("review"),"审批与原会话、预览或内容不一致，请重新核对")
            a.require(_read(_key("shown",handle))==rec["version"],"请在采购工作台内查看完整清单后再批准")
            # Close before applying. Even on failure a fresh preview is required.
            _save(key,dict(plans=state["plans"],version=secrets.token_hex(12)),DRAFT_LIFE)
            result=_apply_confirmed(rec["ticket"])
            frappe.cache.delete_value(key)
            frappe.cache.delete_value(_key("preview",handle))
            frappe.cache.delete_value(_key("shown",handle))
            return result
        a.require(action in ("preview_ledger","preview_import"),"无效操作")
        old=state.get("plans",[])
        if action=="preview_ledger":
            for p in old:
                a.ensure_read(a.PLAN,p["no"])
        if action=="preview_ledger" and d.get("operation")=="inspect":
            return dict(draft=old,revision=state.get("version"),submitted=False)
        if old and action=="preview_ledger" and d.get("revision")!=state["version"]:
            return dict(blocked=True,reason="请先读取当前草稿，核对范围后带最新 revision 继续",revision=state["version"],draft=old)
        version=secrets.token_hex(12)
        new=dict(version=version,plans=old)
        # A new edit supersedes its earlier approval, including a blocked draft.
        _save(key,new,DRAFT_LIFE)
        rec=frappe.flags.sy_review=dict(version=version,key=key,message=message)
        if action=="preview_import":
            result=importer(d)
        else:
            try:
                plans=merge(old,d.get("plans"),d.get("operation"),_available)
            except ValueError as e:
                return dict(blocked=True,reason=str(e),revision=version,draft=old)
            if not plans:
                frappe.cache.delete_value(key)
                return dict(blocked=True,reason="移除后无明细，草稿已清空")
            result=ledger(dict(plans=plans))
            if not result.get("blocked") or result.get("need_choices"):
                new["plans"]=plans
                _save(key,new,DRAFT_LIFE)
            result.update(revision=version,scope=[dict(no=p['no'],numbers=p['numbers']) for p in new['plans']])
        if rec.get("handle"):
            _save(_key("preview",rec["handle"]),rec,LIFE)
        return result

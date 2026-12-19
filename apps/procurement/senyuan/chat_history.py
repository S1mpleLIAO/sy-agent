"""Account-private transcripts. No stored bearer tokens, upload content or action tickets."""

import base64
import hashlib
import json
import re
import secrets
import zlib
from datetime import datetime
from zoneinfo import ZoneInfo

import frappe
from frappe.utils import get_system_timezone

from senyuan.services import common as a
from senyuan.services.access import principal as sy_principal
from senyuan.services.tickets import take as sy_take
from senyuan.services.tickets import token as sy_token

TURN = "SY Assistant Turn"
CHUNK = 30


def _account():
    sy_principal()
    user = frappe.session.user
    stamp = frappe.db.get_value("User", user, "creation")
    return hashlib.sha256(f"{user}|{stamp}".encode()).hexdigest()


def _thread(account, ref):
    if not isinstance(ref, str) or not re.fullmatch("[0-9a-f]{32}", ref):
        frappe.throw("对话不存在或没有访问权限", frappe.PermissionError)
    subject = frappe.db.get_value(TURN, dict(account_key=account, thread_ref=ref), "subject_text")
    if not subject:
        frappe.throw("对话不存在或没有访问权限", frappe.PermissionError)
    return subject


def _iso(value):
    return value.replace(tzinfo=ZoneInfo(get_system_timezone())).isoformat()


def _pack(body):
    return base64.b64encode(
        zlib.compress(json.dumps(body, default=str, ensure_ascii=False).encode())
    ).decode()


def record(ref, response, question, receipt=None):
    # A failed transcript save must never invite a second submission of a confirmed action.
    frappe.db.savepoint("sy_turn")
    try:
        account = _account()
        if ref:
            title = _thread(account, ref)
        else:
            ref = secrets.token_hex(16)
            title = " ".join(question.split())[:100] or "采购查询"
        if receipt is not None:
            data = dict(question=question, note=receipt)
            context = None
        else:
            context = sy_take("query", response["key"])
            keep = (
                "scope",
                "terms",
                "agent",
                "count",
                "approx",
                "planCount",
                "contracts",
                "totals",
                "prices",
                "priceCount",
                "groups",
                "groupCount",
            )
            data = {k: response[k] for k in keep if k in response}
            visible = (
                "no n name spec qty remaining progress due drawing"
                if data["scope"] == "plan"
                else "ledger name vendor spec amount price eta arr pay bill contract"
            )
            data.update(
                question=question,
                rows=[{k: row.get(k) for k in visible.split()} for row in response["rows"][:12]],
            )
        turn = frappe.get_doc(
            dict(
                doctype=TURN,
                account_key=account,
                thread_ref=ref,
                subject_text=title,
                turn_body=_pack(dict(view=data, context=context)),
            )
        )
        turn.insert(ignore_permissions=True)
        response["thread"] = ref
        response["savedTurn"] = turn.name
    except Exception:
        frappe.db.rollback(save_point="sy_turn")
        response["historyError"] = "这条记录未能保存到历史对话。"


def _threads(account, query, before):
    args = dict(account=account)
    where = ""
    if query:
        where = " and locate(%(term)s,subject_text)>0"
        args["term"] = str(query).strip()[:100]
    after = ""
    if before:
        stamp, ref = str(before).split("|", 1)
        args.update(stamp=datetime.fromisoformat(stamp), ref=ref)
        after = " having max(creation)<%(stamp)s or (max(creation)=%(stamp)s and thread_ref<%(ref)s)"
    rows = frappe.db.sql(
        f"""select thread_ref, max(subject_text) as subject, max(creation) as latest
        from `tabSY Assistant Turn` where account_key=%(account)s {where}
        group by thread_ref {after} order by latest desc, thread_ref desc limit {CHUNK + 1}""",
        args,
        as_dict=True,
    )
    cursor = None
    if len(rows) > CHUNK:
        last = rows[CHUNK - 1]
        cursor = last.latest.isoformat() + "|" + last.thread_ref
    return {
        "items": [dict(id=r.thread_ref, title=r.subject, updatedAt=_iso(r.latest)) for r in rows[:CHUNK]],
        "next": cursor,
    }


def _allowed(scope):
    if scope == "ledger":
        return set(frappe.get_list(a.LED, pluck="name", limit_page_length=0))
    parents = frappe.get_list(a.PLAN, pluck="name", limit_page_length=0)
    if not parents:
        return set()
    return set(
        frappe.get_all("SY Plan Item", filters={"parent": ["in", parents]}, pluck="name", limit_page_length=0)
    )


def _read(account, ref, before):
    title = _thread(account, ref)
    args = dict(account=account, ref=ref)
    where = ""
    if before:
        stamp, name = str(before).split("|", 1)
        args.update(stamp=datetime.fromisoformat(stamp), name=name)
        where = " and (creation<%(stamp)s or (creation=%(stamp)s and name<%(name)s))"
    entries = frappe.db.sql(
        f"""select name, creation, turn_body from `tabSY Assistant Turn`
        where account_key=%(account)s and thread_ref=%(ref)s {where}
        order by creation desc, name desc limit {CHUNK + 1}""",
        args,
        as_dict=True,
    )
    cursor = None
    if len(entries) > CHUNK:
        last = entries[CHUNK - 1]
        cursor = last.creation.isoformat() + "|" + last.name
    items, allowed, previous, turn = [], {}, None, None
    for row in entries[:CHUNK]:
        item = json.loads(zlib.decompress(base64.b64decode(row.turn_body)))
        view, context = item["view"], item["context"]
        if context:
            scope = context["scope"]
            if scope not in allowed:
                allowed[scope] = _allowed(scope)
            if not allowed[scope].issuperset(context["ids"]):
                view = dict(question=view["question"], note="结果包含已删除或无权访问的记录，已隐藏。")
                if previous is None:
                    previous = ""
            elif previous is None and not before:
                # Fresh, read-only follow-up scope; no file handles or mutation tickets.
                previous = sy_token("query", context)
                turn = row.name
        items.append(dict(**view, historical=True, at=_iso(row.creation)))
    return dict(title=title, items=items[::-1], previous=previous, savedTurn=turn, next=cursor)


def restore(ref, turn):
    """Reload a specific, still-visible search scope, never an action or its ticket."""
    account = _account()
    _thread(account, ref)
    a.require(isinstance(turn, str) and 0 < len(turn) <= 140, "请重新打开对话")
    encoded = frappe.db.get_value(TURN, dict(account_key=account, thread_ref=ref, name=turn), "turn_body")
    a.require(encoded, "无法恢复上次查询，请重新打开对话")
    context = json.loads(zlib.decompress(base64.b64decode(encoded)))["context"]
    a.require(
        context and _allowed(context["scope"]).issuperset(context["ids"]),
        "原结果中有已删除或无权访问的记录，请新开对话查询",
    )
    return context


@frappe.whitelist(methods=["POST"])
def history(identity, thread="", query="", before=""):
    if identity != sy_principal()[:20]:
        frappe.throw("账号已切换，请刷新工作台", frappe.PermissionError)
    account = _account()
    return _read(account, thread, before) if thread else _threads(account, query, before)

"""Business cards for the KnowWork member channel. Only a browser session can approve a preview."""

import hashlib
import re
import secrets
import zipfile

import frappe
from frappe.utils import now

from senyuan import extra_fields as ex
from senyuan.services import common as a
from senyuan.services import dialog_drafts
from senyuan.services.access import principal as sy_principal
from senyuan.services.allocation import allocations as sy_allocations
from senyuan.services.allocation import balance as sy_balance
from senyuan.services.common import ensure_read as sy_ensure_read
from senyuan.services.confirmation import confirm as sy_confirm
from senyuan.services.confirmation import prepare as sy_prepare
from senyuan.services.plan_import import inspect_plan as sy_inspect_plan
from senyuan.services.suppliers import recommend_suppliers as sy_recommend_suppliers
from senyuan.services.tickets import take as sy_take
from senyuan.services.tickets import token as sy_token


def cache_name(scope, name):
    return (
        "sy:dialog:" + scope + ":" + hashlib.sha256((frappe.session.user + "|" + name).encode()).hexdigest()
    )


def proposal_picks(assignments):
    from decimal import Decimal

    a.require(isinstance(assignments, list) and 1 <= len(assignments) <= 200, "请按明细提供供应商分配")
    picks = []
    for v in assignments:
        a.require(isinstance(v, dict) and str(v.get("line", "")).isdigit(), "请提供原序号")
        rows = v.get("rows", [])
        link = v.get("link", "")
        a.require(isinstance(rows, list) and len(rows) <= 30, "每行最多拆分给 30 家供应商")
        a.require(
            isinstance(link, str) and len(link) <= 120 and bool(link.strip()) != bool(rows),
            "每行请选择供应商分配或关联已有台账",
        )
        out = []
        for row in rows:
            a.require(
                isinstance(row, dict)
                and isinstance(row.get("vendor"), str)
                and 0 < len(row["vendor"].strip()) <= 140,
                "请提供供应商全名",
            )
            qty = ""
            if "qty" in row:
                value = row["qty"]
                qty = format(Decimal(str(value)), "f") if isinstance(value, float) else str(value)
                a.require(
                    re.fullmatch(r"[0-9]{1,12}(?:\.[0-9]{1,6})?", qty) and Decimal(qty) > 0,
                    "请提供大于零的分配数量",
                )
            out.append(dict(vendor=row["vendor"].strip(), qty=qty))
        picks.append(dict(line=str(v["line"]), rows=out, link=link.strip()))
    a.require(len({p["line"] for p in picks}) == len(picks), "同一行的分配请合并提供")
    return picks


def proposal(kind, no="", numbers=None, picks=None, *, adjust_only=False, rev="", operation=""):
    # An untrusted model can suggest selections only. It cannot vouch for exceptions or commit.
    ref = secrets.token_hex(8)
    frappe.cache.set_value(
        cache_name("offer", ref),
        dict(
            kind=kind, no=no, numbers=numbers or [], picks=picks or [],
            adjustOnly=adjust_only, rev=rev, operation=operation,
        ),
        expires_in_sec=1800,
    )
    return dict(card="SYD-" + ref, submitted=False)


def get_plan(no):
    sy_ensure_read(a.PLAN, no)
    doc = frappe.get_doc(a.PLAN, no)
    progress = sy_allocations()
    lines = [dict(a.fields(l), **sy_balance(l, progress)) for l in doc.items]
    return dict(
        no=doc.name,
        rev=a.version(doc),
        date=str(doc.plan_date),
        src=doc.origin_label,
        warning=doc.check_note or "",
        lines=lines,
    )


def get_matches(d):
    sy_ensure_read(a.PLAN, d["no"])
    return dict(
        matches=sy_recommend_suppliers(d),
        suppliers=frappe.get_list(a.SUP, pluck="name", order_by="name", limit_page_length=0),
        fields=[f for f in ex.schema() if f["edit"]],
    )


def issue(d, thread):
    kind = d.get("kind")
    a.require(kind in ("import", "batch_import", "generate"), "请重新核对操作")
    if kind == "generate":
        batches = d.get("batches")
        a.require(isinstance(batches, list) and 1 <= len(batches) <= 10, "请选择 1 至 10 份计划")
        for batch in batches:
            a.require(isinstance(batch, dict) and batch.get("no"), "缺少计划编号")
            a.require(isinstance(batch.get("numbers"), list) and batch["numbers"], "请选择要生成的行")
            # Reviewed here and again on commit. Never put extension file contents in previews.
            fs = {f["key"]: f for f in ex.schema() if f["edit"]}
            for k, cfg in batch.get("parts", {}).items():
                if k in batch.get("links", {}):
                    continue
                vals = cfg.get("extension") or {}
                files = cfg.get("extensionFiles") or {}
                a.require(
                    not (vals.keys() & files.keys()) and (vals.keys() | files.keys()) <= fs.keys(),
                    "请核对扩展字段",
                )
                for name, v in vals.items():
                    a.require(fs[name]["type"] != "Attach", "附件请上传原件")
                    ex.parse(fs[name], v)
                for name, f in fs.items():
                    if f["required"] and f["type"] != "Check":
                        a.require(name in files or vals.get(name) not in ("", None), "请填写" + f["label"])
    r = sy_prepare(d)
    if r.get("ticket"):
        r["ticket"] = sy_token(
            "dialog",
            dict(
                thread=thread,
                draftVersion=d.get("draftVersion"),
                underlying=r["ticket"],
                kind=kind,
                plan=batches[0]["no"] if kind == "generate" else d.get("no", ""),
                plans=[b["no"] for b in batches] if kind == "generate" else [],
                links=[key for b in batches for key in b.get("links", {})] if kind == "generate" else [],
            ),
        )
    return r


def approve(d, thread):
    item = sy_take("dialog", d["ticket"])
    a.require(item["thread"] == thread, "请回到原对话核对")
    a.require(item.get("draftVersion") == d.get("draftVersion"), "核对单已失效，请载入最新进度")
    sy_take("dialog", d["ticket"], True)
    result = sy_confirm(item["underlying"])
    receipt = dict(
        kind=item["kind"],
        plan=item["plan"],
        ids=result.get("ids", []),
        links=len(item["links"]),
        time=now()[:19],
        turn=str(d.get("turn") or "")[:150],
    )
    if item["kind"] == "batch_import":
        receipt.update(plans=result["plans"], plan=result["plans"][0])
    elif item.get("plans") and len(item["plans"]) > 1:
        receipt["plans"] = item["plans"]
    k = cache_name("receipt", thread)

    def save_receipt():
        try:
            prev = frappe.cache.get_value(k) or []
            frappe.cache.set_value(k, (prev + [receipt])[-12:], expires_in_sec=7 * 86400)
        except Exception:
            frappe.log_error(title="采购对话回执写入失败")

    frappe.db.after_commit.add(save_receipt)
    return receipt


@frappe.whitelist(methods=["POST"])
def flow(action, thread, data=None):
    req = frappe.request
    sy_principal()
    a.require(
        not getattr(frappe.local, "mcp_request", None)
        and not frappe.flags.sy_kw
        and req.cookies.get("sid")
        and not req.headers.get("Authorization")
        and req.headers.get("X-Frappe-CSRF-Token") == frappe.sessions.get_csrf_token(),
        "请使用当前采购账号操作。",
    )
    a.require(isinstance(thread, str) and re.fullmatch(r"[A-Za-z0-9_.:-]{1,160}", thread), "会话标识无效")
    frappe.local.response_headers["Cache-Control"] = "no-store"
    d = frappe.parse_json(data or {})
    a.require(isinstance(d, dict), "请核对参数")
    if action == "receipts":
        rows = frappe.cache.get_value(cache_name("receipt", thread)) or []
        return [
            r
            for r in rows
            if all(frappe.has_permission(a.PLAN, "read", doc=no) for no in r.get("plans", [r["plan"]]))
            and all(frappe.has_permission(a.LED, "read", doc=i) for i in r.get("ids", []))
        ]
    if action == "offer":
        ref = str(d.get("ref") or "")
        a.require(re.fullmatch(r"[a-f0-9]{16}", ref), "核对单无效")
        return frappe.cache.get_value(cache_name("offer", ref)) or {}
    if action == "inspect":
        try:
            return sy_inspect_plan(d)
        except (zipfile.BadZipFile, ValueError, KeyError, TypeError):
            frappe.throw("无法读取原件，请使用未加密的 .xlsx 采购计划。")
    if action == "plans":
        return frappe.get_list(
            a.PLAN,
            fields=["name", "plan_date", "origin_label"],
            order_by="plan_date desc,creation desc",
            limit_page_length=0,
        )
    if action == "plan":
        return get_plan(d["no"])
    if action == "matches":
        return get_matches(d)
    if action in ("draft_read", "draft_status", "draft_save", "preview", "approve"):
        return dialog_drafts.dispatch(action, thread, d, issue, approve)
    frappe.throw("不支持的操作")

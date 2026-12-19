"""采购操作预览和人工确认。"""

import frappe
import frappe.sessions

from . import common as a
from .access import principal
from .ledger import generate
from .plan_import import batch_import, preview_import, run_import
from .tickets import take, token


def prepare(data):
    principal()
    d = frappe.parse_json(data)
    if d.get("kind") == "import":
        return preview_import(d)
    if d.get("kind") == "batch_import":
        return batch_import(d.get("files"))
    batches = d["batches"]
    a.require(
        0 < len(batches) <= 50 and len(set(b["no"] for b in batches)) == len(batches), "不可重复选择计划"
    )
    summary = []
    for b in sorted(batches, key=lambda b: b["no"]):
        summary += generate(b)[0]
    return dict(ticket=token("confirm", dict(kind="generate", data=batches)), summary=summary)


def confirm(ticket, thread=None):
    principal()
    a.require(
        not getattr(frappe.local, "mcp_request", None)
        and frappe.request.cookies.get("sid")
        and not frappe.request.headers.get("Authorization")
        and frappe.request.headers.get("X-Frappe-CSRF-Token") == frappe.sessions.get_csrf_token(),
        "请通过工作台确认",
    )
    payload = take("confirm", ticket, True)
    if payload["kind"] == "batch_import":
        result = batch_import(payload["data"], commit=True)
        action = "批量导入采购计划"
        note = "已导入 " + "、".join(result["plans"])
    elif payload["kind"] == "import":
        result = run_import(payload["data"])
        action = "导入采购计划 " + result["plan"]
        note = result["plan"] + " 已导入。"
    else:
        ids = []
        for b in sorted(payload["data"], key=lambda b: b["no"]):
            ids += generate(b, True)[1]
        result = dict(ids=ids)
        action = "根据计划生成台账"
        note = "已处理 " + str(len(ids)) + " 条台账。"
    if thread is not None:
        from senyuan.chat_history import record

        record(thread, result, action, note)
    return result

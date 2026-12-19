"""操作留痕和审计查询。"""

import frappe
import frappe.sessions

from senyuan.access import check

from .common import text


def record(doc, action, diffs, reason="", event=None):
    event = event or frappe.generate_hash(length=20)
    for label, before, after in diffs:
        row = frappe.get_doc(
            dict(
                doctype="SY Ledger Change",
                ledger=doc.name,
                operator_id=frappe.session.user,
                action_type=action,
                field_label=label,
                before_value=before or "",
                after_value=after or "",
                reason=reason,
                event_id=event,
            )
        )
        row.flags.from_ledger = True
        row.insert(ignore_permissions=True)


def audit(ledger="", keyword="", offset=0, imports="0"):
    check()
    filters = {}
    if ledger:
        filters["ledger"] = ledger
    if imports != "1" and not ledger:
        filters["action_type"] = ["!=", "历史导入"]
    q = text(keyword)[:80]
    any_of = (
        {
            k: ["like", "%" + q + "%"]
            for k in (
                "ledger",
                "operator_id",
                "action_type",
                "field_label",
                "before_value",
                "after_value",
                "reason",
            )
        }
        if q
        else {}
    )
    rows = frappe.get_all(
        "SY Ledger Change",
        fields=[
            "ledger",
            "creation",
            "operator_id",
            "action_type",
            "field_label",
            "before_value",
            "after_value",
            "reason",
            "event_id",
        ],
        filters=filters,
        or_filters=any_of,
        order_by="creation desc, name desc",
        limit_start=max(0, int(offset)),
        limit_page_length=51,
    )
    for r in rows:
        r.creation = str(r.creation)[:19]
    return dict(items=rows[:50], more=len(rows) > 50)

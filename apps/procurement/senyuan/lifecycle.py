import frappe
from senyuan.services.audit import record
from frappe.utils import now


def phase(d):
    if d.get("archive_method") == "历史归档" and d.get("archived_at"):
        return "已归档"
    if d.order_state == "已取消":
        return "已取消"
    progress = (d.arrival_state, d.payment_state, d.invoice_state)
    if progress == ("已到货", "已付款", "已结"):
        return "已归档" if d.approved_by and d.approved_at else "待审核"
    return "待确认" if "待确认" in progress else "进行中"


def save(doc, action, diffs, reason="", event=None):
    previous = doc.ledger_status
    doc.ledger_status = phase(doc)
    if doc.ledger_status != previous:
        diffs.append(("台账状态", previous, doc.ledger_status))
    doc.flags.via_ledger = True
    if doc.is_new():
        doc.insert(ignore_permissions=True)
    else:
        doc.save(ignore_permissions=True)
    record(doc, action, diffs, reason, event)

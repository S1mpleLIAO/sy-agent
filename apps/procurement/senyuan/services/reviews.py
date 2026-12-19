"""单条及批量审核归档。"""

import frappe
import frappe.sessions
from frappe.utils import now

from senyuan.access import check
from senyuan.lifecycle import phase, save

from .common import LED, locked, require, text


def review(data):
    check()
    data = frappe.parse_json(data)
    d = locked(LED, data["id"], data["rev"])
    reason = text(data.get("reason"))
    require(len(reason) <= 500, "说明最多 500 字。")
    if data["action"] == "approve":
        require(
            d.ledger_status == "待审核" and phase(d) == "待审核", "到货、付款、发票三项完成后才能审核归档。"
        )
        d.approved_by = frappe.session.user
        d.approved_at = now()
        action = "审核归档"
        d.update(
            dict(
                archive_method=action,
                prior_status=d.ledger_status,
                archive_basis=reason,
                archived_by=d.approved_by,
                archived_at=d.approved_at,
            )
        )
    else:
        require(data["action"] == "reopen" and d.ledger_status == "已归档", "请核对台账状态。")
        require(reason, "请填写重新打开的原因。")
        d.approved_by = d.approved_at = None
        d.update(
            dict(
                archive_method=None, prior_status=None, archive_basis=None, archived_by=None, archived_at=None
            )
        )
        action = "重新打开"
    save(d, action, [], reason)
    return d.ledger_status


def batch_review(data):
    check()
    data = frappe.parse_json(data)
    require(data.get("confirmed") is True, "请先确认所选记录三项均已完成。")
    reason = text(data.get("reason"))
    require(len(reason) <= 500, "说明最多 500 字。")
    from senyuan.batch_archive import archive_group

    return archive_group(data.get("rows"), note=reason)

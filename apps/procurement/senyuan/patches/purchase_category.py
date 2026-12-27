"""Only label unambiguous, active hydraulic records once. Never change the original source."""
import frappe
from senyuan.services.assignment import seed
from senyuan.services.common import PLAN, LED


def execute():
    seed()
    for dt in (PLAN, LED):
        rows = {"origin_label": ["in", ["液压", "液压类"]], "purchase_category": ["is", "not set"]}
        if dt == LED:
            rows["ledger_status"] = ["not in", ["已取消", "已归档"]]
        for name in frappe.get_all(dt, filters=rows, pluck="name"):
            frappe.db.set_value(dt, name, "purchase_category", "液压类")

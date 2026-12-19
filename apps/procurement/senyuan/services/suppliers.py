"""供应商维护和推荐的权限入口，匹配规则统一在 sourcing。"""

import frappe
import frappe.sessions

from senyuan.access import check

from .common import PLAN, SUP, require, version


def supplier(v):
    if not v:
        return None
    existing = frappe.db.exists(SUP, v)
    if existing:
        return existing
    return frappe.get_doc(dict(doctype=SUP, supplier_title=v)).insert(ignore_permissions=True).name


def recommend_suppliers(data):
    check()
    from senyuan.sourcing import candidates

    data = frappe.parse_json(data)
    p = frappe.get_doc(PLAN, data["no"])
    require(version(p) == data["rev"], "采购计划已修改，请刷新后重新核对。")
    p.check_permission("read")
    numbers = data.get("numbers")
    require(isinstance(numbers, list) and 0 < len(numbers) <= 2000, "请核对计划明细序号。")
    selected = {str(n) for n in numbers}
    lines = [l for l in p.items if str(l.line_number) in selected]
    require(lines and len(lines) == len(selected) == len(numbers), "请选择有效且不重复的计划明细。")
    return candidates(p, lines)

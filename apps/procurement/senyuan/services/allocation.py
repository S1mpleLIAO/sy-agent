"""分配、已用数量和待采余量。"""

import hashlib
import json
from decimal import Decimal as D

import frappe
import frappe.sessions

from . import common as a


def allocations(lock=False, line_ids=None):
    vals = {}
    if lock:
        rows = frappe.db.sql(
            """select source_line,sy_parent_line,purchased_qty,sy_waived,order_state,ledger_status,name,modified from `tabSY Ledger` where source_line in %(ids)s or sy_parent_line in %(ids)s order by name for update""",
            dict(ids=tuple(line_ids)),
            as_dict=True,
        )
    else:
        rows = frappe.get_list(
            a.LED,
            fields=[
                "name",
                "source_line",
                "sy_parent_line",
                "purchased_qty",
                "sy_waived",
                "order_state",
                "ledger_status",
                "modified",
            ],
            filters={"plan": ["is", "set"]},
            limit_page_length=0,
        )
    for r in rows:
        k = r.sy_parent_line or r.source_line
        if not k:
            continue
        v = vals.setdefault(k, [D(0), D(0), []])
        v[2].append(r.name + str(r.modified))
        if r.ledger_status == "已取消" or r.order_state == "已取消":
            continue
        v[0] += D(str(r.purchased_qty or 0))
        v[1] += D(str(r.sy_waived or 0))
    return vals


def balance(l, progress):
    used, waived, versions = progress.get(l.name, (D(0), D(0), []))
    left = max(D(0), D(str(l.request_qty)) - used - waived)
    return dict(
        progress="已生成" if not left else "部分生成" if used else "未生成",
        allocated=a.number(used),
        remaining=a.number(left),
        waived=a.number(waived),
        unit=l.unit_label or "",
        # 未分配行的 versions 都为空，核对凭证仍须区分原计划明细。
        allocRev=hashlib.sha256(json.dumps([l.name, sorted(versions)]).encode()).hexdigest()[:20],
    )

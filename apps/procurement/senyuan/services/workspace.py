"""工作台查询和扩展字段。"""

import json
from decimal import Decimal, ROUND_HALF_UP
from datetime import date

import frappe
import frappe.sessions

from senyuan.access import check

from .allocation import allocations, balance
from .assignment import CATEGORY, categories, directory
from .common import (
    ARCH,
    CON,
    INITIAL_PROGRESS,
    LED,
    PLAN,
    SUP,
    clean_row,
    drawing,
    fields,
    text,
    version,
)


def workspace():
    check()
    from senyuan import extra_fields as ex

    meta = ex.schema()
    buyers = directory()
    groups = categories()
    for group in groups:
        if group.default_purchaser not in buyers:
            group.default_purchaser = None

    def assignment(doc):
        user = doc.purchaser or ""
        return dict(purchaseCategory=doc.purchase_category or "", buyer=user,
                    buyerName=buyers.get(user) or user)
    progress = allocations()
    today = frappe.utils.today()
    plans = []
    lines = {}
    plan_rows = {}
    allowed = frappe.get_list(PLAN, fields=["*"], limit_page_length=0, order_by="plan_date desc, name desc")
    for l in (
        frappe.get_all(
            "SY Plan Item",
            filters={"parent": ["in", [p.name for p in allowed]]},
            fields=["*"],
            order_by="idx asc",
        )
        if allowed
        else []
    ):
        plan_rows[l.name] = l.line_number
        lines.setdefault(l.parent, []).append(
            dict(
                fields(l),
                sourceLine=l.name,
                drawing=l.sy_drawing or drawing(l.plan_note),
                **balance(l, progress),
            )
        )
    for p in allowed:
        created = text(p.creation)[:19]
        plans.append(
            dict(
                **assignment(p),
                pending=json.loads(p.sy_import or "{}").get("pending", []),
                no=p.name,
                date=text(p.plan_date),
                createdAt=created,
                createdDay=created[:10],
                importDay=created[:10] if p.original_file or p.original_name else "",
                src=p.origin_label or "",
                file=p.original_name or "",
                sheetNames=json.loads(p.sheet_list or "[]"),
                fileNo=p.filename_no or "",
                warning=p.check_note or "",
                lines=lines.get(p.name, []),
                rev=version(p),
            )
        )
    contracts = {
        c.name: dict(file=c.original_name or "", vendor=c.supplier or "")
        for c in frappe.get_all(CON, fields=["name", "original_name", "supplier"])
    }
    rs = []
    raw = {
        r.name: r for r in frappe.get_all(ARCH, fields=["name", "sheet_name", "row_number", "source_cells"])
    }
    for d in frappe.get_list(LED, fields=["*"], limit_page_length=0, order_by="creation desc, name desc"):
        row = fields(d)
        created = text(d.creation)[:19]
        legacy = bool(d.archive_ref or d.record_source == "Excel 导入")
        row.update(
            createdAt=created,
            createdDay=created[:10],
            generatedDay="" if legacy else created[:10],
            importDay=created[:10] if legacy else "",
            planDateISO=text(d.plan_date),
            dueISO=text(d.planned_date),
        )
        row.update(clean_row(d))
        row.update(assignment(d))
        deadline = (d.planned_date or d.expected_date) if d.order_state == "未下单" else d.expected_date
        estimate = None
        if d.price_entered and d.purchased_qty:
            estimate = str((Decimal(str(d.unit_price or 0)) * Decimal(str(d.purchased_qty))).quantize(
                Decimal("0.01"), rounding=ROUND_HALF_UP))
        row.update(qtyUnit=d.purchase_unit or "", qtyValue=text(d.purchased_qty), estimated=estimate,
                   deadline=text(deadline), dueDays=(deadline - date.fromisoformat(today)).days if deadline else None)
        row.update(ex.fields(d, meta))
        ct = contracts.get(d.contract, {})
        row.update(
            sourceLine=d.sy_parent_line or d.source_line or "",
            planRow=plan_rows.get(d.sy_parent_line or d.source_line),
            allocationReason=d.sy_reason or "",
        )
        row.update(
            id=d.name,
            ledger=d.name,
            no=d.plan or "",
            src=d.origin_label or "",
            date=text(d.plan_date),
            rev=version(d),
            ordered=text(d.ordered_on),
            received=text(d.received_on),
            file=ct.get("file", ""),
            logs=json.loads(d.change_log or "[]"),
        )
        row["vendor"] = ct.get("vendor") or row["vendor"]
        row.update(
            phase=d.ledger_status,
            source=d.record_source,
            approver=d.archived_by or d.approved_by or "",
            approved=text(d.archived_at or d.approved_at)[:19],
            method=d.archive_method or "",
            basis=d.archive_basis or "",
            prior=d.prior_status or "",
        )
        if d.archive_ref:
            a = raw[d.archive_ref]
            c = json.loads(a.source_cells)
            row.update(
                sheet=a.sheet_name,
                line=a.row_number,
                raw=c,
                n=c[1],
                qty=c[4],
                date=row["date"] or c[0],
                due=row["due"] or c[5],
                path=c[15],
            )
        rs.append(row)
    return dict(
        procurementGroups=groups,
        purchasers=buyers,
        currentUser=frappe.session.user,
        canConfigure=bool(frappe.has_permission(CATEGORY, "write")),
        today=today,
        extensions=meta,
        plans=plans,
        rows=rs,
        initial_progress=INITIAL_PROGRESS,
        contracts=contracts,
        suppliers=frappe.get_all(SUP, pluck="name", order_by="name"),
        user="管理员"
        if frappe.session.user == "Administrator"
        else frappe.get_cached_value("User", frappe.session.user, "full_name"),
    )


def history():
    check()
    records = frappe.get_all(
        ARCH, fields=["name", "sheet_name", "row_number", "source_cells"], order_by="row_number desc"
    )
    return [
        dict(ledger=x.name, source=x.sheet_name, hist=x.row_number, cols=json.loads(x.source_cells))
        for x in records
    ]


def lookup_extra(key, query=""):
    from senyuan.extra_fields import link_options

    return link_options(key, query)


def download_extra(ledger, key):
    from senyuan.extra_fields import download

    return download(ledger, key)

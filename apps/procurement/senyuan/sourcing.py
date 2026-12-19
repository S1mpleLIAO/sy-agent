"""供应商推荐只读，和生成台账共享同一套筛选与复核规则。"""

import re
import unicodedata
from collections import defaultdict
from decimal import Decimal

import frappe

from senyuan.services.common import drawing, number


def norm(value):
    s = unicodedata.normalize("NFKC", str(value or "")).strip().casefold()
    s = re.sub(r"\s+", " ", s)
    return "" if s in {"", "-", "—", "/", "无", "未填写", "待定"} else s


# All clients use the bulk vendor returned by candidates(). A buyer still approves the preview.
MATCH_LABELS = {
    "exact": "品名、规格和编码一致",
    "drawing": "图号匹配",
    "no_code": "品名和规格一致，编码不全",
    "no_spec": "品名和编码一致，规格不全",
}
MATCH_RANK = {kind: rank for rank, kind in enumerate(MATCH_LABELS)}


def match(line, record, same=False):
    if not norm(line.item_title) or norm(line.item_title) != norm(record.item_title):
        return ""
    a, b = norm(line.specification), norm(record.specification)
    x, y = norm(line.product_code), norm(record.product_code)
    if a and b and x and y:
        if a == b and x == y:
            return "exact"
        if x == y:
            return "same_code"
        if a == b:
            return "same_spec"
        return ""
    g, h = drawing(line.plan_note), drawing(record.plan_note)
    if g and g == h and not (a and b and a != b) and not (x and y and x != y):
        return "drawing"
    if a and a == b:
        if not x and g and h and g != h:
            return "different_drawing"
        return "no_code"
    # Supplier history need not have the same date or quantity as this demand.
    if x and x == y and (not a or not b):
        if g and h and g != h:
            return "different_drawing"
        return "no_spec"
    return ""


def bulk_vendor(options, flags, possible, matched_vendors, drawings):
    # Work on the complete history available to this user, never a truncated MCP page.
    if flags or possible or len(options) != 1:
        return ""
    option = options[0]
    vendor = option["vendor"]
    if option["kind"] == "exact":
        return vendor
    # Collect only direct name+code or name+spec evidence, including unknown
    # suppliers. A drawing alone never qualifies a line for batch adoption.
    if matched_vendors == {vendor} and len(drawings) <= 1:
        return vendor
    return ""


def _qty(value):
    return Decimal(str(value or 0))


def _link_amount(line, record):
    """Display and validate the same purchase amount even after the record is locked."""
    qty = getattr(record, "purchased_qty", None)
    unit = getattr(record, "purchase_unit", None)
    # Only legacy rows with neither purchase field may inherit the original request.
    if not qty and not unit:
        qty, unit = record.request_qty, record.unit_label
    qty = _qty(qty)
    shown = number(qty) + (unit or "") if qty else "数量未填"
    planned, requested, purchased = norm(line.unit_label), norm(record.unit_label), norm(unit)
    if not planned or not purchased:
        return shown, "数量单位不明"
    if planned != purchased or (requested and requested != planned):
        return shown, "数量单位不同"
    if not qty == _qty(line.request_qty) == _qty(record.request_qty):
        return shown, "数量与计划不符"
    return shown, ""


def candidates(plan, lines):
    import hashlib

    groups = defaultdict(list)
    names = {norm(l.item_title) for l in lines}
    fields = [
        "name",
        "item_title",
        "plan_note",
        "specification",
        "product_code",
        "request_qty",
        "purchased_qty",
        "purchase_unit",
        "supplier",
        "plan_date",
        "order_state",
        "arrival_state",
        "payment_state",
        "invoice_state",
        "legacy_contract",
        "contract",
        "ledger_status",
        "record_source",
        "plan",
        "ordered_on",
        "received_on",
        "source_line",
        "unit_label",
        "modified",
        "planned_date",
    ]
    records = frappe.get_list(
        "SY Ledger", fields=fields, limit_page_length=0, order_by="plan_date desc, name desc"
    )
    for r in records:
        if (
            r.plan == plan.name
            or r.order_state == "已取消"
            or r.ledger_status == "已取消"
            or norm(r.item_title) not in names
        ):
            continue
        groups[norm(r.item_title)].append(r)
    results = []
    for l in lines:
        choices = {}
        possible = []
        flags = []
        if not l.planned_date or l.planned_date < plan.plan_date:
            flags.append(dict(reason="供货日期需核对", id="", spec="", code=""))
        if not norm(l.specification) and not norm(l.product_code):
            flags.append(dict(reason="规格和编码均未填写，请核对图号和供应商", id="", spec="", code=""))
        historical_specs = {}
        historical_codes = {}
        missing_code = bool(not norm(l.product_code) and norm(l.specification))
        missing_spec = bool(norm(l.product_code) and not norm(l.specification))
        matched_vendors = set()
        historical_drawings = set()
        for other in plan.items:
            if other.name == l.name:
                continue
            kind = match(l, other)
            if (
                missing_code
                and kind in ("drawing", "no_code")
                and norm(other.specification) == norm(l.specification)
                and norm(other.product_code)
            ):
                historical_codes.setdefault(
                    norm(other.product_code), ("第 " + str(other.line_number) + " 行", other)
                )
            if (
                missing_spec
                and kind in ("drawing", "no_spec")
                and norm(other.product_code) == norm(l.product_code)
                and norm(other.specification)
            ):
                historical_specs.setdefault(
                    norm(other.specification), ("第 " + str(other.line_number) + " 行", other)
                )
            if kind in ("same_code", "same_spec", "different_drawing"):
                flags.append(
                    dict(
                        reason={
                            "same_code": "计划内同编码、不同规格",
                            "same_spec": "计划内同规格、不同编码",
                            "different_drawing": "计划内图号不同，请核对图纸",
                        }[kind],
                        id="第 " + str(other.line_number) + " 行",
                        spec=other.specification or "",
                        code=other.product_code or "",
                    )
                )
        for r in groups[norm(l.item_title)]:
            same = bool(
                plan.plan_date
                and str(r.plan_date) == str(plan.plan_date)
                and _qty(r.request_qty) == _qty(l.request_qty)
            )
            kind = match(l, r, same)
            if not kind:
                continue
            if kind in ("same_code", "same_spec", "different_drawing"):
                flags.append(
                    dict(
                        reason={
                            "same_code": "同编码、不同规格",
                            "same_spec": "同规格、不同编码",
                            "different_drawing": "匹配记录的图号不同，请核对图纸",
                        }[kind],
                        id=r.name,
                        spec=r.specification or "",
                        code=r.product_code or "",
                    )
                )
                if kind != "different_drawing" or not same:
                    continue
            by_code = bool(
                norm(l.product_code)
                and norm(l.product_code) == norm(r.product_code)
                and (not norm(l.specification) or not norm(r.specification))
            )
            by_spec = missing_code and norm(l.specification) == norm(r.specification)
            if by_spec and norm(r.product_code):
                historical_codes.setdefault(norm(r.product_code), (r.name, r))
            if by_code and missing_spec and norm(r.specification):
                historical_specs.setdefault(norm(r.specification), (r.name, r))
            if same:
                amount, why = _link_amount(l, r)
                if r.plan or r.source_line:
                    why = "已有计划关联"
                elif r.ledger_status == "已归档":
                    why = "已归档，请先重新打开"
                possible.append(
                    dict(
                        id=r.name,
                        vendor=r.supplier or "供应商未填",
                        rev=str(r.modified),
                        blocked=why,
                        kind=kind,
                        item=r.item_title,
                        spec=r.specification or "",
                        code=r.product_code or "",
                        qty=amount,
                        day=str(r.plan_date),
                        due=str(r.planned_date or ""),
                        contract=r.contract or r.legacy_contract or "",
                        arrival=r.arrival_state or "",
                        payment=r.payment_state or "",
                        invoice=r.invoice_state or "",
                    )
                )
                continue
            if kind not in MATCH_RANK:
                continue
            evidence = (
                r.order_state in ("已下单", "部分下单")
                or r.arrival_state in ("已到货", "部分到货")
                or r.payment_state in ("已付款", "部分付款")
                or r.invoice_state in ("已结", "部分已结")
                or r.contract
                or norm(r.legacy_contract)
                or r.ordered_on
                or r.received_on
            )
            if not evidence:
                continue
            if by_code or by_spec:
                matched_vendors.add(r.supplier if norm(r.supplier) else None)
                drawn = drawing(r.plan_note)
                if drawn:
                    historical_drawings.add(drawn)
            if not norm(r.supplier):
                continue
            if r.supplier not in choices or MATCH_RANK[kind] < MATCH_RANK[choices[r.supplier]["kind"]]:
                choices[r.supplier] = dict(
                    vendor=r.supplier,
                    count=0,
                    last=str(r.plan_date or ""),
                    id=r.name,
                    rank=MATCH_RANK[kind],
                    kind=kind,
                    basis=MATCH_LABELS[kind],
                    spec=r.specification or "",
                    code=r.product_code or "",
                )
            if choices[r.supplier]["kind"] == kind:
                choices[r.supplier]["count"] += 1
        if len(historical_codes) > 1:
            for entry_id, entry in historical_codes.values():
                flags.append(
                    dict(
                        reason="同品名、同规格对应多个产品编码，请核对",
                        id=entry_id,
                        spec=entry.specification,
                        code=entry.product_code,
                    )
                )
        if len(historical_specs) > 1:
            for entry_id, entry in historical_specs.values():
                flags.append(
                    dict(
                        reason="同品名、同编码对应多个规格，请核对",
                        id=entry_id,
                        spec=entry.specification,
                        code=entry.product_code,
                    )
                )
        recs = list(choices.values())
        recs.sort(key=lambda c: c["last"], reverse=True)
        recs.sort(key=lambda c: -c["count"])
        recs.sort(key=lambda r: MATCH_RANK[r["kind"]])
        digest = hashlib.sha256(repr((plan.name, l.name, flags)).encode()).hexdigest() if flags else ""
        bulk = bulk_vendor(recs, flags, possible, matched_vendors, historical_drawings)
        # Preserve the workbench's original automatic prefill for unambiguous exact matches only.
        default = bulk if bulk and recs[0]["kind"] == "exact" else ""
        results.append(
            dict(
                n=l.line_number,
                options=recs,
                possible=possible,
                flags=flags,
                review=digest,
                bulkVendor=bulk,
                defaultVendor=default,
            )
        )
    return results


def verify(data, p, lines, require, *, locked_targets=None):
    vendors = data.get("vendors")
    require(isinstance(vendors, dict), "请刷新页面，并为所选明细逐行确定供应商。")
    links = data.get("links", {})
    require(isinstance(links, dict), "关联参数错误。")
    by_number = {str(line.line_number): line for line in lines}
    require(
        not (set(links) & set(vendors)) and set(links) | set(vendors) == set(by_number),
        "每条计划明细必须选择关联已有台账或指定供应商新建台账。",
    )
    targets = {}
    for key, pick in links.items():
        require(
            isinstance(pick, dict)
            and isinstance(pick.get("id"), str)
            and pick.get("id")
            and isinstance(pick.get("rev"), str)
            and pick.get("confirmed") is True,
            "请逐行确认是同一条采购需求。",
        )
        require(pick["id"] not in targets, "同一条台账不能同时关联多条计划明细。")
        targets[pick["id"]] = key
    for n, value in vendors.items():
        require(
            isinstance(value, str)
            and bool(norm(value))
            and len(value.strip()) <= 140
            and not re.search(r"[\x00-\x1f<>]", value),
            "第 " + n + " 行供应商为空或名称无效，请核对。",
        )
        vendors[n] = value.strip()
    if any(not frappe.db.exists("SY Supplier", v) for v in set(vendors.values())):
        require(data.get("add_supplier") is True, "请核对并确认新增供应商名称。")
    checked = data.get("acknowledged") or {}
    # Recheck the caller-visible candidates, then lock targets in stable order.
    for info in candidates(p, lines):
        key = str(info["n"])
        part = (data.get("parts") or {}).get(key, {})
        if part.get("bulk") is True:
            require(
                bool(info["bulkVendor"])
                and vendors.get(key) == info["bulkVendor"]
                and len(part.get("rows") or []) == 1,
                "第 " + key + " 行的唯一供应商推荐已变化，请重新查询或手动选择。",
            )
        if info["review"]:
            reviews = data.get("reviews") or {}
            require(
                isinstance(reviews, dict) and reviews.get(key) == info["review"],
                "第 " + key + " 行的规格或编码需要人工复核，请核对异常后再提交。",
            )
        if key in links:
            pick = links[key]
            eligible = any(
                x["id"] == pick["id"] and x["rev"] == pick["rev"] and not x["blocked"]
                for x in info["possible"]
            )
            require(eligible, "第 " + key + " 行的已有台账已变更或不符合关联条件，请刷新核对。")
        elif info["possible"]:
            require(
                isinstance(checked, dict) and checked.get(key) == sorted(d["id"] for d in info["possible"]),
                "第 " + key + " 行存在同日相似记录，请重新核对后再生成。",
            )
    existing = {}
    for ledger, key in sorted(targets.items()):
        doc = (
            locked_targets[ledger] if locked_targets is not None
            else frappe.get_doc("SY Ledger", ledger, for_update=True)
        )
        require(
            str(doc.modified) == links[key]["rev"]
            and not doc.plan
            and not doc.source_line
            and doc.ledger_status not in ("已取消", "已归档")
            and doc.order_state != "已取消",
            "原台账已被修改、关联、取消或归档，请刷新核对。",
        )
        _, blocked = _link_amount(by_number[key], doc)
        require(not blocked, "第 " + key + " 行的已有台账" + blocked + "，请刷新核对。")
        existing[key] = doc
    return vendors, existing

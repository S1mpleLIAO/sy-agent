"""台账创建、关联已有台账及修改。"""

import base64
import re
from decimal import Decimal
from decimal import Decimal as D
from functools import partial

import frappe
import frappe.sessions
from frappe.utils import today

from senyuan.access import check
from senyuan.lifecycle import phase, save
from senyuan.sourcing import norm

from . import common as a
from .allocation import allocations, balance
from .assignment import inherit, resolve, update
from .common import (
    CATS,
    CON,
    INITIAL_PROGRESS,
    LABEL,
    LED,
    MAP,
    category,
    clean_row,
    date,
    ensure_read,
    locked,
    quantity,
    require,
    text,
    validated_line,
)
from .documents import attach, validate_file
from .suppliers import supplier


def start_ledger(l, day, src):
    doc = frappe.new_doc(LED)
    vals = validated_line(l)
    vals.pop("extra_note")
    doc.update(vals)
    doc.update(
        dict(
            plan_date=day,
            origin_label=src,
            purchased_qty=doc.request_qty,
            purchase_unit=doc.unit_label,
            expected_date=doc.planned_date,
            material_type=category(doc.item_title),
            change_log="[]",
        )
    )
    doc.update({MAP[k]: v for k, v in INITIAL_PROGRESS.items()})
    return doc


def generate(d, write=False, legacy=False):
    preview, ids, _ = generate_batch([d], write=write, legacy=legacy)
    return preview, ids


def generate_batch(batches, write=False, legacy=False):
    """同一次请求按固定顺序加锁。所有行复核完毕后，才在当前事务中写入。"""
    from senyuan import extra_fields as ex

    check()
    ordered = sorted(batches, key=lambda b: b["no"])
    a.require(0 < len(ordered) <= 50 and len({b["no"] for b in ordered}) == len(ordered), "不可重复选择计划")
    plans, targets = [], set()
    for d in ordered:
        ensure_read(a.PLAN, d["no"])
        p = a.locked(a.PLAN, d["no"], d["rev"])
        a.require(p.name == d["no"], "计划编号不一致，请刷新后重选")
        nums = set(d["numbers"])
        lines = [l for l in p.items if l.line_number in nums]
        a.require(lines and len(lines) == len(nums) == len(d["numbers"]), "请重新核对所选明细")
        plans.append((d, p, lines))
        links = d.get("links", {})
        a.require(isinstance(links, dict), "关联参数错误")
        for pick in links.values():
            key = pick.get("id") if isinstance(pick, dict) else None
            a.require(isinstance(key, str) and key, "请核对关联台账")
            a.require(key not in targets, "同一条台账不能同时关联多条计划明细。")
            targets.add(key)

    progress = allocations(True, [l.name for _, _, lines in plans for l in lines])
    locked_targets = {}
    for key in sorted(targets):
        ensure_read(a.LED, key)
        locked_targets[key] = frappe.get_doc(a.LED, key, for_update=True)

    preview, jobs = [], []
    meta = ex.schema()
    for d, p, lines in plans:
        _prepare_lines(d, p, lines, progress, locked_targets, meta, preview, jobs, legacy)
    warnings = _batch_warnings(plans) if len(plans) > 1 else []
    ids = []
    if write:
        for persist in jobs:
            ids.extend(persist())
    return preview, ids, warnings


def _batch_warnings(plans):
    from senyuan.sourcing import match

    buckets = {}
    for _, plan, lines in plans:
        for line in lines:
            key = (str(plan.plan_date), norm(line.item_title), D(str(line.request_qty)))
            buckets.setdefault(key, []).append((plan.name, line))
    warnings = []
    for entries in buckets.values():
        if len({no for no, _ in entries}) < 2:
            continue
        similar = []
        for no, line in entries:
            if any(
                no != other_no and match(line, other, True) not in ("", "same_spec", "same_code")
                for other_no, other in entries
            ):
                similar.append(f"{no} 第{line.line_number}行")
        if similar:
            warnings.append("、".join(similar) + " 存在同日相似需求。请确认是不同需求，再分别入账。")
    return warnings


def _prepare_lines(d, p, lines, progress, locked_targets, meta, preview, jobs, legacy):
    from senyuan import extra_fields as ex
    from senyuan.sourcing import verify

    vendors, existing = verify(d, p, lines, a.require, locked_targets=locked_targets)
    for l in lines:
        k = str(l.line_number)
        b = balance(l, progress)
        left = D(b["remaining"])
        a.require(left > 0, "已全部分配，请刷新")
        cfg = d.get("parts", {}).get(k, {})
        a.require(
            (legacy and l.name not in progress) or cfg.get("rev") == b["allocRev"],
            "计划明细或分配数量已变动，请重新核对",
        )
        if (
            p.check_note
            or not l.product_code
            and not l.specification
            or not l.planned_date
            or l.planned_date < p.plan_date
        ):
            a.require(d.get("confirmed") is True, "请核对计划异常")
        prior = existing.get(k)
        if prior:
            ensure_read(a.LED, prior.name)
            a.require(
                l.name not in progress
                and phase(prior) == prior.ledger_status
                and D(str(prior.purchased_qty or prior.request_qty)) == left,
                "原台账数量、状态不符或已分配",
            )
            preview.append(
                [p.name, k, l.item_title, "关联 " + prior.name,
                 prior.supplier or "", a.number(left) + (l.unit_label or "")]
            )
            jobs.append(partial(_link, p, l, prior, left))
            continue

        parts = cfg.get("rows") or [dict(vendor=vendors[k], qty=str(left))]
        a.require(1 <= len(parts) <= 30 and parts[0]["vendor"].strip() == vendors[k], "请核对供应商和拆分")
        total = D(0)
        seen = set()
        for part in parts:
            v = a.text(part["vendor"])
            qty = a.text(part["qty"])
            a.require(re.fullmatch(r"\d{1,12}(?:\.\d{1,6})?", qty) and D(qty) > 0, "分配数量必须为正数")
            a.require(
                v and len(v) <= 140 and not re.search(r"[\x00-\x1f<>]", v) and norm(v) not in seen,
                "请核对拆分供应商，不能重复",
            )
            seen.add(norm(v))
            total += D(qty)
            a.require(frappe.db.exists(a.SUP, v) or d.get("add_supplier") is True, "请确认新增供应商")
            preview.append([p.name, k, l.item_title, "新建", v, qty + (l.unit_label or "")])
        reason = a.text(cfg.get("reason"))
        a.require(total == left or bool(reason), "采购数量有差异，请填写原因")
        a.require(total <= left or cfg.get("over") is True, "超量采购需要单独确认")
        waived = left - total if total < left and cfg.get("close") is True else D(0)
        if total != left:
            preview.append(
                [
                    p.name,
                    k,
                    l.item_title,
                    "超量" if total > left else "余量免采" if waived else "待采购",
                    reason,
                    a.number(abs(left - total)),
                ]
            )
        validated_line(a.fields(l))
        extensions = ex.prepare(cfg.get("extension", {}), cfg.get("extensionFiles", {}), meta)
        jobs.append(partial(_create, p, l, extensions, parts, waived, reason, l.name not in progress))


def _link(p, l, prior, left):
    k = str(l.line_number)
    prior.plan = p.name
    prior.source_line = l.name
    if not prior.purchased_qty:
        prior.purchased_qty = float(left)
        prior.purchase_unit = l.unit_label
    save(
        prior,
        "关联采购计划",
        [("采购计划编号", None, p.name), ("计划明细行", None, k)]
        + inherit(p, prior, fill_only=True),
        reason="人工确认同一采购需求",
    )
    return [prior.name]


def _create(p, l, extensions, parts, waived, reason, first_allocation):
    from senyuan import extra_fields as ex

    k = str(l.line_number)
    ids = []
    for i, part in enumerate(parts):
        doc = start_ledger(a.fields(l), p.plan_date, p.origin_label)
        doc.plan = p.name
        doc.record_source = "计划生成"
        doc.sy_parent_line = l.name
        doc.source_line = l.name if not i and first_allocation else None
        doc.purchased_qty = float(part["qty"])
        doc.sy_waived = float(waived) if not i else 0
        doc.sy_reason = reason
        doc.supplier = supplier(part["vendor"].strip())
        extra, pending = ex.apply_prepared(doc, extensions)
        save(
            doc,
            "计划生成",
            extra + inherit(p, doc)
            + [
                ("采购计划", None, p.name + " 第" + k + "行"),
                ("采购数量", None, str(part["qty"])),
                ("供应商", None, doc.supplier),
            ],
            reason=("人工复核，" + reason)[:130],
        )
        ex.bind(doc, pending)
        ids.append(doc.name)
    return ids


def generate_from_plan(data):
    return generate(frappe.parse_json(data), True, True)[1]


def change(data):
    check()
    data = frappe.parse_json(data)
    from senyuan import extra_fields as ex

    ext = data.get("extension") or {}
    files = data.get("extensionFiles") or {}
    meta = ex.schema()
    changes = {k: text(v) for k, v in data["values"].items()}
    rows = data.get("rows") or {}
    new = data.get("manual") is True
    if new:
        require(not rows and date(changes.get("date")), "请填写计划日期。")
        docs = [
            start_ledger(
                dict(
                    n=1,
                    name=changes.get("name"),
                    spec=changes.get("spec"),
                    code=changes.get("code"),
                    qty=changes.get("amount"),
                    due=changes.get("eta"),
                    note=changes.get("note"),
                ),
                date(changes["date"]),
                changes.get("src"),
            )
        ]
        docs[0].line_number = 0
        docs[0].source_line = None
        docs[0].record_source = "手动新增"
    else:
        require(0 < len(rows) <= 2000, "请先选择台账记录。")
        docs = [locked(LED, k, rows[k]) for k in sorted(rows)]
    require(not files or len(docs) == 1, "请单独上传附件")
    require(all(d.ledger_status != "已归档" for d in docs), "已归档的台账请先重新打开。")
    event = frappe.generate_hash(length=20)
    attach_data = data.get("filedata")
    if not new and not attach_data and len(docs) == 1:
        current = clean_row(docs[0])
        changes = {k: v for k, v in changes.items() if current.get(k) != v}
    if attach_data and "contract" not in changes and len(docs) == 1:
        changes["contract"] = clean_row(docs[0])["contract"]
    contract = changes.get("contract")
    if attach_data:
        require(contract, "请填写合同号。")
        raw = base64.b64decode(attach_data, validate=True)
        validate_file(data["filename"], raw)
    if contract:
        vendors = {v for d in docs if (v := changes.get("vendor", d.supplier))}
        require(len(vendors) <= 1, "同一合同只能对应一个供应商。")
        v = next(iter(vendors), "")
        if frappe.db.exists(CON, contract):
            c = frappe.get_doc(CON, contract, for_update=True)
            require(not v or not c.supplier or v == c.supplier, "合同与供应商不一致，请重新核对。")
            require(not (attach_data and c.attachment), "该合同已有附件，禁止直接覆盖。")
            if not c.supplier and v:
                c.supplier = supplier(v)
                c.save(ignore_permissions=True)
        else:
            c = frappe.get_doc(dict(doctype=CON, contract_no=contract, supplier=supplier(v))).insert(
                ignore_permissions=True
            )
        changes["vendor"] = c.supplier or ""
        changes["contract"] = c.name
        if attach_data:
            attach(c, "attachment", data["filename"], raw)
    if "vendor" in changes:
        changes["vendor"] = supplier(changes["vendor"]) or ""
    result = []
    for doc in docs:
        old = clean_row(doc)
        if "contract" in changes:
            doc.legacy_contract = None
        for k, field in MAP.items():
            if k in changes:
                val = changes[k]
                if k == "eta":
                    val = date(val)
                elif k == "category":
                    require(val in CATS, "请选择有效的物料类别。")
                elif k in ("order", "arr", "pay", "bill"):
                    require(val in doc.meta.get_field(field).options.splitlines(), "状态选项无效。")
                doc.set(field, val or None)
        if (
            (doc.source_line or doc.sy_parent_line)
            and old["order"] == "已取消"
            and doc.order_state != "已取消"
        ):
            key = doc.sy_parent_line or doc.source_line
            source = frappe.get_doc("SY Plan Item", key, for_update=True)
            left = balance(source, allocations(True, [key]))["remaining"]
            require(
                Decimal(left) >= Decimal(str(doc.purchased_qty or 0)) + Decimal(str(doc.sy_waived or 0)),
                "该计划余量已重新分配，请先核对采购数量。",
            )
        if "amount" in changes:
            if (doc.source_line or doc.sy_parent_line) and changes["amount"] != old["amount"]:
                require(False, "已分配的计划数量不能直接改写，请在计划中核对分配。")
            doc.purchased_qty, doc.purchase_unit = quantity(changes["amount"])
        if "price" in changes:
            price = changes["price"]
            require(not price or re.fullmatch(r"\d{1,12}(\.\d{1,6})?", price), "单价应为非负数字。")
            doc.unit_price = float(price or 0)
            doc.price_entered = int(bool(price))
        if doc.contract:
            sv = frappe.db.get_value(CON, doc.contract, "supplier")
            require(not sv or doc.supplier == sv, "供应商与关联合同不一致，请同时调整合同。")
        if doc.order_state in ("已下单", "部分下单"):
            if new or old["order"] != doc.order_state:
                doc.ordered_on = doc.ordered_on or today()
        else:
            doc.ordered_on = None
        if new or old["arr"] != doc.arrival_state:
            doc.received_on = today() if doc.arrival_state == "已到货" else None
        updated = clean_row(doc)
        diffs = [(LABEL[k], old[k], v) for k, v in updated.items() if old[k] != v]
        if new or "purchaseCategory" in changes or "buyer" in changes:
            values = resolve(changes, doc.origin_label, current=None if new else doc)
            diffs.extend(update(doc, values))
        extra_diffs, pending = ex.apply(doc, ext, files, meta)
        diffs.extend(extra_diffs)
        if attach_data:
            diffs.append(("合同附件", "", data["filename"]))
        if new:
            diffs.insert(0, ("品名", "", doc.item_title))
        if diffs:
            action = "手动新增" if new else ("批量修改" if len(docs) > 1 else "人工修改")
            save(doc, action, diffs, event=event)
            ex.bind(doc, pending)
            result.append(doc.name)
    return result

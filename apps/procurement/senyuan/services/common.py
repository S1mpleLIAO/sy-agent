"""字段、数量标准化和并发版本校验。"""

import datetime
import re
from decimal import Decimal

import frappe
import frappe.sessions

PLAN = "SY Plan"


LED = "SY Ledger"


CON = "SY Contract"


SUP = "SY Supplier"


ARCH = "SY Archive"


MAP = {
    "eta": "expected_date",
    "vendor": "supplier",
    "contract": "contract",
    "order": "order_state",
    "arr": "arrival_state",
    "pay": "payment_state",
    "bill": "invoice_state",
    "memo": "remarks",
    "oa": "office_note",
    "category": "material_type",
}


LABEL = {
    "eta": "预计供货时间",
    "vendor": "供应商",
    "contract": "合同号",
    "order": "下单情况",
    "arr": "到货情况",
    "pay": "付款情况",
    "bill": "发票情况",
    "memo": "补充说明",
    "oa": "原表 0A",
    "category": "物料类别",
    "amount": "采购数量",
    "price": "单价",
}


CATS = ["管路接头", "油缸类", "泵类", "阀类", "其他"]


INITIAL_PROGRESS = {"order": "未下单", "arr": "未到货", "pay": "未付款", "bill": "未结"}


def require(cond, msg):
    if not cond:
        frappe.throw(msg)


def text(v):
    return "" if v is None else str(v).strip()


def date(v):
    if not v:
        return None
    if isinstance(v, (int, float)):
        from openpyxl.utils.datetime import from_excel

        v = from_excel(v)
    try:
        return datetime.date.fromisoformat(str(v)[:10]).isoformat()
    except ValueError:
        frappe.throw("请核对日期格式，使用年-月-日。")


QUANTITY = re.compile(r"(\d{1,12}(?:\.\d{1,6})?)\s*([^\d.\s]{0,16})")


def quantity(v):
    m = QUANTITY.fullmatch(text(v))
    require(m and Decimal(m[1]) > 0, "数量需要大于零，可带单位，例如 10个。")
    return float(m[1]), m[2]


def number(x):
    value = format(Decimal(str(x or 0)), "f")
    return value.rstrip("0").rstrip(".") if "." in value else value


def category(v):
    return next(
        (CATS[i] for i, p in enumerate(("接头|三通|法兰|套筒|丝头", "缸", "泵", "阀")) if re.search(p, v)),
        CATS[-1],
    )


def validated_line(l):
    qty, unit = quantity(l.get("qty"))
    require(text(l.get("name")), "请填写品名。")
    return dict(
        line_number=int(l["n"]),
        item_title=text(l["name"]),
        specification=text(l.get("spec")),
        request_qty=qty,
        unit_label=unit,
        planned_date=date(l.get("due")),
        product_code=text(l.get("code")),
        plan_note=text(l.get("note")),
        extra_note=text(l.get("extra")),
    )


def fields(l):
    return dict(
        n=l.line_number,
        name=l.item_title,
        spec=l.specification or "",
        qty=number(l.request_qty) + (l.unit_label or ""),
        due=text(l.planned_date),
        code=l.product_code or "",
        note=l.plan_note or "",
        extra=l.get("extra_note") or "",
    )


def version(d):
    return str(d.modified)


def locked(dt, key, rev):
    d = frappe.get_doc(dt, key, for_update=True)
    require(version(d) == rev, "记录已被修改，请刷新后重新核对。")
    return d


def drawing(v):
    m = re.search(
        r"(?:如图|图号|图纸编号|图纸)\s*[:：]?\s*([A-Za-z\d][A-Za-z\d._/()（）-]{2,60})", str(v or "")
    )
    return m[1] if m else ""


def clean_row(doc):
    r = {k: text(doc.get(v)) for k, v in MAP.items()}
    r.update(
        amount=number(doc.purchased_qty) + (doc.purchase_unit or ""),
        price=number(doc.unit_price) if doc.price_entered else "",
    )
    r["contract"] = r["contract"] or doc.get("legacy_contract") or ""
    if not doc.purchased_qty:
        r["amount"] = ""
    return r


def ensure_read(dt, name):
    if not frappe.has_permission(dt, "read", doc=name):
        frappe.throw("无权读取该记录", frappe.PermissionError)

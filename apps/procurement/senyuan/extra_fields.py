"""SY Ledger custom fields, exposed only through the same controlled workbench as core fields."""

import base64
import datetime
import re
from decimal import Decimal, InvalidOperation
from pathlib import Path

import frappe
from frappe.utils.file_manager import save_file

from senyuan.access import check
from senyuan.services import common as a
from senyuan.services.documents import validate_file as sy_validate_file

TYPES = {
    "Data",
    "Date",
    "Check",
    "Select",
    "Small Text",
    "Text",
    "Currency",
    "Int",
    "Float",
    "Link",
    "Attach",
}
NUM = {"Int", "Float", "Currency"}


def schema():
    check()
    meta = frappe.get_meta(a.LED)
    custom = set(
        frappe.get_all("Custom Field", filters={"dt": a.LED, "is_system_generated": 0}, pluck="fieldname")
    )
    allowed = set(meta.get_permitted_fieldnames(user=frappe.session.user, permission_type="read"))
    result = []
    for f in meta.fields:
        k, t = f.fieldname, f.fieldtype
        if k not in custom or k not in allowed or t not in TYPES:
            continue
        if (
            not re.fullmatch(r"[a-zA-Z_][a-zA-Z0-9_]{0,138}", k)
            or f.hidden
            or f.get("mask")
            or f.get("is_virtual")
            or f.get("depends_on")
        ):
            continue
        if f.get("read_only_depends_on") or f.get("mandatory_depends_on"):
            continue
        link = f.options if t == "Link" else None
        if t == "Link" and not (link and frappe.has_permission(link, "read")):
            continue
        # SY Ledger deliberately has no general write permission. Elevated levels stay read-only.
        edit = not (f.read_only or f.get("fetch_from") or f.permlevel or f.get("set_only_once"))
        opt = [x for x in (f.options or "").splitlines() if x] if t == "Select" else []
        default = f.get("default")
        if default == "Today" and t == "Date":
            default = frappe.utils.today()
        if default == "__user" and t == "Link":
            default = frappe.session.user
        result.append(
            dict(
                key=k,
                label=f.label or k,
                type=t,
                edit=edit,
                required=bool(f.reqd),
                default=str(default or ""),
                column=bool(f.in_list_view),
                filter=bool(f.in_standard_filter and t != "Attach"),
                export=bool(
                    not f.get("report_hide") and t != "Attach" and frappe.has_permission(a.LED, "export")
                ),
                options=opt,
                link=link,
                nonNegative=bool(f.get("non_negative")),
                length=int(f.length or 140) if t == "Data" else 10000,
            )
        )
    return result


def display(f, v):
    if f["type"] == "Check":
        return "是" if str(v or 0) == "1" else "否"
    if v is None:
        return ""
    if f["type"] == "Attach":
        return Path(str(v)).name
    if f["type"] in NUM:
        return format(Decimal(str(v)).normalize(), "f")
    return str(v)


def fields(doc, meta):
    return {"ex_" + f["key"]: display(f, doc.get(f["key"])) for f in meta}


def find_link(f, query, exact=False):
    dt = f["link"]
    filters = {"name": query if exact else ["like", "%" + query[:60] + "%"]}
    if dt == "User":
        filters.update(enabled=1, user_type="System User")
    return frappe.get_list(
        dt, filters=filters, pluck="name", order_by="name asc", limit_page_length=1 if exact else 20
    )


def link_options(key, query=""):
    f = next((x for x in schema() if x["key"] == key and x["type"] == "Link" and x["edit"]), None)
    a.require(f, "关联字段不可用")
    return find_link(f, str(query).strip())


def parse(f, v):
    t = f["type"]
    label = f["label"]
    a.require(isinstance(v, (str, int, float)) or v is None, "字段值错误")
    s = str(v if v is not None else "").strip()
    if t == "Check":
        a.require(s in ("0", "1", "是", "否"), label + " 请选择是或否")
        return int(s in ("1", "是"))
    if not s:
        a.require(not f["required"], "请填写" + label)
        return None
    a.require(len(s) <= f["length"] and "\x00" not in s, label + " 过长或包含无效字符")
    if t == "Select":
        a.require(s in f["options"], label + " 选项无效")
    if t == "Date":
        try:
            return datetime.date.fromisoformat(s).isoformat()
        except ValueError:
            frappe.throw(label + " 请输入有效日期")
    if t in NUM:
        try:
            a.require(
                re.fullmatch(r"-?\d{1,14}(\.\d{1,9})?", s) and (t != "Int" or "." not in s),
                label + " 数值格式有误",
            )
            val = Decimal(s)
            a.require(not f["nonNegative"] or val >= 0, label + " 不能小于零")
            if t == "Int":
                a.require(-2147483648 <= val <= 2147483647, label + " 超出整数范围")
            return int(val) if t == "Int" else float(val)
        except InvalidOperation:
            frappe.throw(label + " 数值无效")
    if t == "Link":
        a.require(s in find_link(f, s, True), label + " 不存在或没有查看权限")
    return s


def prepare(values, files, meta, doc=None):
    """核对可写字段、必填值和原件内容。预览和整批复核时均不落盘。"""
    files = files or {}
    a.require(isinstance(values, dict) and isinstance(files, dict), "请刷新扩展字段")
    editable = {f["key"]: f for f in meta if f["edit"]}
    a.require(
        not (values.keys() & files.keys()) and (values.keys() | files.keys()) <= editable.keys(),
        "字段已变更或不允许写入，请刷新",
    )
    entries = []
    for k, f in editable.items():
        if k in files:
            item = files[k]
            a.require(f["type"] == "Attach" and isinstance(item, dict), "请核对附件字段")
            name = item.get("name", "")
            a.require(
                isinstance(name, str) and name and name == Path(name).name and "\\" not in name
                and len(name) <= 140, "请检查文件名"
            )
            try:
                raw = base64.b64decode(item.get("data", ""), validate=True)
            except (ValueError, TypeError):
                frappe.throw("无法读取附件，请重新上传")
            sy_validate_file(name, raw)
            entries.append((f, (name, raw)))
        elif k in values:
            a.require(f["type"] != "Attach", "请上传附件原件")
            entries.append((f, parse(f, values[k])))
        elif f["required"] and f["type"] != "Check":
            value = doc.get(k) if doc is not None else f.get("default")
            a.require(value not in (None, ""), "请填写" + f["label"])
    return entries


def apply_prepared(doc, entries):
    diffs, pending = [], []
    for f, value in entries:
        k = f["key"]
        old = doc.get(k)
        if f["type"] == "Attach":
            name, raw = value
            file = save_file(name, raw, doc.doctype, None if doc.is_new() else doc.name, is_private=1, df=k)
            a.require(file.file_url.startswith("/private/files/"), "附件必须是私有文件")
            value = file.file_url
            pending.append((file.name, k))
        doc.set(k, value)
        before, after = display(f, old), display(f, doc.get(k))
        if before != after:
            diffs.append((f["label"], before, after))
    return diffs, pending


def apply(doc, values, files=None, meta=None):
    if not doc.is_new():
        doc.check_permission("read")
    entries = prepare(values, files, meta if meta is not None else schema(), doc)
    return apply_prepared(doc, entries)


def bind(doc, pending):
    for key, field in pending:
        frappe.db.set_value(
            "File", key, dict(attached_to_doctype=a.LED, attached_to_name=doc.name, attached_to_field=field)
        )


def download(ledger, key):
    allowed = {f["key"] for f in schema() if f["type"] == "Attach"}
    a.require(key in allowed, "无权下载该附件")
    doc = frappe.get_doc(a.LED, ledger)
    doc.check_permission("read")
    url = doc.get(key)
    a.require(url and url.startswith("/private/files/"), "未找到私有附件")
    name = frappe.db.get_value(
        "File",
        dict(
            file_url=url,
            attached_to_doctype=a.LED,
            attached_to_name=doc.name,
            attached_to_field=key,
            is_private=1,
        ),
        "name",
    )
    a.require(name, "附件未关联到本台账")
    file = frappe.get_doc("File", name)
    return dict(name=file.file_name, content=base64.b64encode(file.get_content()).decode())

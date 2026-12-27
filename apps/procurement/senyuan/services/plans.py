"""采购计划和明细编辑。"""

import base64
import datetime
import io
import json
import re
import zipfile

import frappe
import frappe.sessions
from frappe.utils import now

from senyuan.access import check
from senyuan.settings import upload_limit

from .common import LED, PLAN, date, drawing, locked, require, text, validated_line
from .documents import attach


def read_xlsx(raw):
    import openpyxl

    require(0 < len(raw) <= upload_limit(), f"请上传不超过 {upload_limit() // 1048576} 兆的工作簿。")
    with zipfile.ZipFile(io.BytesIO(raw)) as z:
        require(sum(f.file_size for f in z.infolist()) < 64 * 1024**2, "工作簿解压后过大。")
    b = openpyxl.load_workbook(io.BytesIO(raw), read_only=True, data_only=True, keep_links=False)
    require("计划" in b.sheetnames, "找不到计划工作表。")
    sheet = b["计划"]
    require((sheet.max_row or 0) <= 10000, "计划工作表行数过多。")
    title = text(sheet["A1"].value)
    no = re.search(r"[A-Za-z]+-\d+", title)
    dt = re.search(r"(20\d\d)年(\d+)月(\d+)日", title)
    lines = []
    for n, name, spec, qty, due, code, note, extra in sheet.iter_rows(min_row=3, max_col=8, values_only=True):
        if not text(n).isdigit():
            continue
        lines.append(
            dict(n=int(n), name=name, spec=spec, qty=qty, due=due, code=code, note=note, extra=extra)
        )
    return (
        lines,
        b.sheetnames,
        no[0] if no else "",
        datetime.date(*map(int, dt.groups())).isoformat() if dt else "",
    )


def make_plan(data, filename="", raw=None):
    warning = ""
    original = ""
    lines = data.get("lines", [])
    names = []
    if raw:
        require(filename.lower().endswith(".xlsx"), "请上传工作簿。")
        lines, names, hno, hdt = read_xlsx(raw)
        found = re.search(r"液压(\d+)\.xlsx$", filename, re.I)
        fd = re.search(r"(20\d\d)-(\d+)-(\d+)", filename)
        original = "YY-" + found[1] if found else ""
        no = text(data.get("no")) or hno
        day = date(data.get("date")) or hdt
        if (
            (original and original != hno)
            or (fd and datetime.date(*map(int, fd.groups())).isoformat() != hdt)
            or hno != no
            or hdt != day
        ):
            warning = f"文件名为 {filename}，表头为 {hno}（{hdt}）。请核对编号和日期。"
    else:
        no = text(data.get("no"))
        day = date(data.get("date"))
    require(no and day and re.fullmatch(r"[\w.-]{1,80}", no), "请检查计划编号和日期。")
    require(not frappe.db.exists(PLAN, no), "该计划已存在，请核对版本，避免重复导入。")
    require(0 < len(lines) <= 2000, "每份计划需要 1 至 2000 条明细。")
    rows = [validated_line(l) for l in lines]
    ids = [l["line_number"] for l in rows]
    require(min(ids) > 0 and len(set(ids)) == len(ids), "原序号为空或重复，请核对。")
    doc = frappe.get_doc(
        dict(
            doctype=PLAN,
            plan_no=no,
            plan_date=day,
            origin_label=text(data.get("src")),
            check_note=warning,
            filename_no=original,
            sheet_list=json.dumps(names, ensure_ascii=False),
            items=rows,
        )
    )
    from .assignment import resolve

    doc.update(resolve(data, doc.origin_label, no))
    doc.insert(ignore_permissions=True)
    if raw:
        attach(doc, "original_file", filename, raw)
    return doc.name


def create_plan(data):
    check()
    data = frappe.parse_json(data)
    return make_plan(
        data,
        data.get("filename", ""),
        base64.b64decode(data["filedata"], validate=True) if data.get("filedata") else None,
    )


def edit_line(data):
    check()
    data = frappe.parse_json(data)
    p = locked(PLAN, data["no"], data["rev"])
    line = next((l for l in p.items if l.line_number == int(data["line"]["n"])), None)
    require(line and not frappe.db.exists(LED, {"source_line": line.name}), "这行已生成台账或不存在。")
    vals = validated_line(data["line"])
    vals.pop("extra_note")
    line.sy_drawing = drawing(vals.get("plan_note"))
    line.update(vals)
    p.save(ignore_permissions=True)
    return p.name


def resolve_plan_row(data):
    check()
    data = frappe.parse_json(data)
    doc = locked(PLAN, data["no"], data["rev"])
    doc.check_permission("read")
    info = json.loads(doc.sy_import or "{}")
    pending = info.get("pending", [])
    rec = next((r for r in pending if r["row"] == int(data["row"])), None)
    require(rec, "该暂存行不存在或已经处理")
    line = validated_line(data["line"])
    require(
        line["line_number"] > 0 and not any(x.line_number == line["line_number"] for x in doc.items),
        "序号须为未使用的正整数",
    )
    line["sy_drawing"] = drawing(line["plan_note"])
    doc.append("items", line)
    pending.remove(rec)
    info.setdefault("resolved", []).append(
        dict(original=rec, operator=frappe.session.user, time=now(), number=line["line_number"])
    )
    doc.sy_import = json.dumps(info, ensure_ascii=False, default=str)
    doc.check_note = "原件中有 " + str(len(pending)) + " 行暂存待处理，请查看计划详情。" if pending else ""
    doc.save(ignore_permissions=True)
    return doc.name

"""工作表检查、历史比对、版本去重和批量导入。"""

import base64
import datetime as dt
import hashlib
import io
import json
import re
import zipfile
from decimal import Decimal as D
from pathlib import Path

import frappe
import frappe.sessions

from senyuan.settings import upload_limit
from senyuan.sourcing import norm

from . import common as a
from .access import principal
from .common import drawing
from .documents import attach
from .plans import make_plan
from .tickets import take, token

IMPORT_FIELDS = {
    "name": "品名",
    "spec": "规格",
    "qty": "数量",
    "due": "供货时间",
    "code": "编码",
    "note": "备注",
    "extra": "补充信息",
}


def inspect_plan(data):
    import openpyxl

    principal()
    d = frappe.parse_json(data)
    filename = d["filename"]
    a.require(Path(filename).name == filename and filename.lower().endswith(".xlsx"), "只支持 xlsx 采购计划")
    raw = base64.b64decode(d["filedata"], validate=True)
    a.require(0 < len(raw) <= upload_limit(), f"文件不能超过 {upload_limit() // 1048576} MB")
    with zipfile.ZipFile(io.BytesIO(raw)) as z:
        a.require(sum(x.file_size for x in z.infolist()) < 64 * 1024**2, "工作簿解压后过大")
    wb = openpyxl.load_workbook(io.BytesIO(raw), read_only=True, data_only=True, keep_links=False)
    sheet = d.get("sheet") or ("计划" if "计划" in wb.sheetnames else "")
    if not sheet:
        return dict(sheets=wb.sheetnames)
    a.require(sheet in wb.sheetnames, "请选择有效工作表")
    try:
        return parse_worksheet(wb, sheet, filename, raw)
    except frappe.ValidationError as e:
        if not d.get("batch"):
            raise
        frappe.clear_messages()
        return dict(sheets=wb.sheetnames, sheet=sheet, issue=str(e))
    finally:
        wb.close()


def parse_worksheet(wb, sheet, filename, raw):
    import openpyxl

    ws = wb[sheet]
    a.require((ws.max_row or 0) <= 10000, "主表行数超过上限")
    title = a.text(ws["A1"].value)
    hn = re.search(r"[A-Za-z]+-\d+", title)
    hd = re.search(r"(20\d\d)年(\d+)月(\d+)日", title)
    fn = re.search("液压(\\d+)", filename)
    fd = re.search(r"(20\d\d)-(\d+)-(\d+)", filename)

    def day(m):
        try:
            return dt.date(*map(int, m.groups())).isoformat() if m else ""
        except ValueError:
            return ""

    no = hn[0] if hn else ""
    date = day(hd)
    fileno = "YY-" + fn[1] if fn else ""
    fileday = day(fd)
    lines = []
    pending = []
    seen = set()
    header = list(next(ws.iter_rows(min_row=2, max_row=2, max_col=8, values_only=True), [None] * 8))
    a.require(
        all(
            x in re.sub(r"\s", "", str(header[i]))
            for i, x in [(0, "序号"), (1, "品名"), (2, "规格"), (3, "数量"), (4, "供货"), (5, "编码")]
        ),
        "第 2 行表头与采购模板不符，请核对工作表和前六列顺序。",
    )
    for idx, values in enumerate(ws.iter_rows(min_row=3, max_col=8, values_only=True), 3):
        n, name, spec, qty, due, code, note, extra = [a.text(x) for x in values]
        if re.match(r"^(计划员|制表人|编制人|编制|审核|审批|合计|负责人)[：:\s]?", n):
            continue
        if not any([n, name, spec, qty, code, note, extra]):
            continue
        if not n.isdigit() and not any([name, spec, qty, code]) and not note:
            continue
        reason = ""
        if not n.isdigit() or int(n) <= 0 or int(n) in seen:
            reason = "序号缺失或重复"
        elif not name:
            reason = "品名为空"
        elif (
            not re.fullmatch(r"\d{1,12}(?:\.\d{1,6})?\s*[^\d.]{0,16}", qty)
            or D(re.match(r"\d+(?:\.\d+)?", qty)[0]) <= 0
        ):
            reason = "数量无效"
        try:
            x = values[4]
            if isinstance(x, (int, float)):
                x = openpyxl.utils.datetime.from_excel(x, wb.epoch)
            due = dt.date.fromisoformat(str(x)[:10]).isoformat() if x else ""
        except Exception:
            reason = "供货日期无效"
        if reason:
            pending.append(dict(row=idx, reason=reason, values=[a.text(v)[:240] for v in values]))
            continue
        seen.add(int(n))
        flags = []
        if not code:
            flags.append("缺编码")
        if not spec:
            flags.append("缺规格")
        if not due:
            flags.append("缺交期")
        if due and date and due < date:
            flags.append("交期早于计划")
        if "加急" in note:
            flags.append("加急")
        lines.append(
            dict(
                n=int(n),
                name=name,
                spec=spec,
                qty=qty,
                due=due,
                code=code,
                note=note,
                extra=extra,
                drawing=drawing(note),
                flags=flags,
                row=idx,
            )
        )
    a.require(0 < len(lines) <= 2000, "没有可导入的明细或超过 2000 条，请检查源表")
    for l in lines:
        for x in lines:
            if x is l:
                continue
            if l["code"] and l["code"] == x["code"] and l["spec"] != x["spec"]:
                l["flags"].append("同编码不同规格")
                break
            if (
                l["name"] == x["name"]
                and l["spec"]
                and l["spec"] == x["spec"]
                and l["code"]
                and x["code"]
                and l["code"] != x["code"]
            ):
                l["flags"].append("同规格不同编码")
                break
            if all(l[k] == x[k] for k in ["name", "spec", "code", "qty", "due", "note"]):
                l["flags"].append("疑似重复行")
                break
    key = token(
        "file",
        dict(
            file=raw,
            filename=filename,
            sheets=wb.sheetnames,
            sheet=sheet,
            no=no,
            date=date,
            fileno=fileno,
            fileday=fileday,
            lines=lines,
            pending=pending,
        ),
    )
    return dict(
        key=key,
        no=no,
        date=date,
        fileno=fileno,
        fileday=fileday,
        sheet=sheet,
        sheets=wb.sheetnames,
        lines=lines,
        pending=pending,
        src="液压" if "液压" in title else "",
        warning=bool(not no or not date or fileno and fileno != no or fileday and fileday != date),
    )


def canonical_lines(lines):
    return {l["n"]: {k: norm(l.get(k)) for k in IMPORT_FIELDS} for l in lines}


def plan_history():
    # One permission-filtered snapshot per check, independent of the number of uploads.
    for p in frappe.get_list(a.PLAN, fields=["name", "plan_date"], limit_page_length=0):
        doc = frappe.get_doc(a.PLAN, p.name)
        yield (
            p,
            canonical_lines(a.fields(l) for l in doc.items),
            json.loads(doc.sy_import or "{}").get("digest"),
        )


def check_import(d, x, history, groups=None):
    no = a.text(d.get("no"))
    day = a.date(d.get("date"))
    a.require(
        re.fullmatch(r"[\w.-]{1,80}", no) and day and a.text(d.get("src")), "请核对计划编号、日期和出处"
    )
    if (
        no != x["no"]
        or day != x["date"]
        or x["fileno"]
        and no != x["fileno"]
        or x["fileday"]
        and day != x["fileday"]
    ):
        a.require(d.get("confirmed") is True, "请先确认编号和日期差异")
    new = canonical_lines(x["lines"])
    digest = hashlib.sha256(x["file"]).hexdigest()
    item = dict(
        no=no,
        filename=x["filename"],
        date=day,
        src=a.text(d.get("src")),
        sheet=x["sheet"],
        count=len(new),
        pending=len(x["pending"]),
        reason="",
    )
    if groups is not None:
        signature = json.dumps(new, sort_keys=True, ensure_ascii=False)
        for key in [("编号", norm(no)), ("原件", digest), ("日期和明细", day, signature)]:
            groups.setdefault(key, []).append(item)
    for p, old, stored_digest in history:
        if norm(p.name) == norm(no) or old == new and a.text(p.plan_date) == day or stored_digest == digest:
            changes = []
            if x["pending"]:
                changes.append("上传文件含 " + str(len(x["pending"])) + " 条待处理行，请核对原件")
            if str(p.plan_date) != day:
                changes.append("计划日期　" + str(p.plan_date) + " → " + day)
            for n in sorted(set(old) | set(new)):
                if n not in old or n not in new:
                    changes.append("第 %s 条　%s" % (n, "新增" if n in new else "移除"))
                    continue
                for k, t in IMPORT_FIELDS.items():
                    if old[n][k] != new[n][k]:
                        changes.append("第 %s 条 %s　%s → %s" % (n, t, old[n][k] or "空", new[n][k] or "空"))
            item.update(exists=p.name, changes=changes, reason="已有计划 " + p.name + "，不会覆盖")
            break
    return item


def preview_import(d):
    row = check_import(d, take("file", d["key"]), plan_history())
    if row.get("exists"):
        return dict(exists=row["exists"], changes=row["changes"])
    return dict(ticket=token("confirm", dict(kind="import", data=d)), count=row["count"], no=row["no"])


def batch_import(files, commit=False):
    # Only submit handles to files inspected in this Frappe session, never model-provided lines.
    a.require(isinstance(files, list) and 1 <= len(files) <= 10, "每批请选择 1 至 10 份采购计划")
    history = list(plan_history())
    groups = {}
    rows = []
    pending = []
    for d in files:
        a.require(
            isinstance(d, dict) and set(d) <= {"key", "no", "src", "date", "confirmed"}, "请检查批量导入参数"
        )
        x = take("file", d.get("key"))
        a.require(not x["pending"] or d.get("confirmed") is True, "请先核对暂存行")
        row = check_import(d, x, history, groups)
        rows.append(row)
        pending.append(
            dict(
                key=d["key"],
                no=row["no"],
                date=row["date"],
                src=row["src"],
                confirmed=d.get("confirmed") is True,
            )
        )
    # Never pick the first of two conflicting versions on the user's behalf.
    for key, duplicates in groups.items():
        if len(duplicates) > 1:
            for row in duplicates:
                if not row["reason"]:
                    row["reason"] = "本批" + key[0] + "重复，请返回只保留一份"
    valid = [d for d, row in zip(pending, rows) if not row["reason"]]
    if commit:
        a.require(len(valid) == len(files), "计划已发生变化，整批未提交，请重新核对")
        # All writes are within the same Frappe POST transaction.
        return dict(plans=[save_plan(d)["plan"] for d in valid])
    result = dict(rows=rows, count=len(valid), lineCount=sum(r["count"] for r in rows if not r["reason"]))
    if valid:
        result["ticket"] = token("confirm", dict(kind="batch_import", data=valid))
    return result


def run_import(d):
    row = check_import(d, take("file", d["key"]), plan_history())
    a.require(not row.get("exists"), "计划已存在，未覆盖")
    return save_plan(d)


def save_plan(d):
    x = take("file", d["key"], True)
    no = make_plan(dict(no=d["no"], date=d["date"], src=d["src"], lines=x["lines"]))
    doc = frappe.get_doc(a.PLAN, no)
    doc.sheet_list = json.dumps(x["sheets"], ensure_ascii=False)
    doc.filename_no = x["fileno"]
    doc.sy_import = json.dumps(
        dict(
            sheet=x["sheet"],
            pending=x["pending"],
            digest=hashlib.sha256(x["file"]).hexdigest(),
            header=x["no"],
            date=x["date"],
            by=frappe.session.user,
            version=1,
        ),
        ensure_ascii=False,
        default=str,
    )
    if x["pending"]:
        doc.check_note = "原件中有 " + str(len(x["pending"])) + " 行暂存待处理，请查看计划详情。"
    for l, y in zip(doc.items, x["lines"]):
        l.sy_drawing = y["drawing"]
    attach(doc, "original_file", x["filename"], x["file"])
    return dict(plan=no)

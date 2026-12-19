"""原件存取和附件校验。"""

import base64
from pathlib import Path

import frappe
import frappe.sessions
from frappe.utils.file_manager import save_file

from senyuan.access import check
from senyuan.settings import upload_limit

from .common import CON, PLAN, require


def attach(doc, field, filename, raw):
    require(0 < len(raw) <= upload_limit(), f"附件大小应在 {upload_limit() // 1048576} 兆以内。")
    require(filename == Path(filename).name and "\\" not in filename, "请检查文件名。")
    file = save_file(filename, raw, doc.doctype, doc.name, is_private=1, df=field)
    doc.set(field, file.file_url)
    doc.original_name = filename
    doc.save(ignore_permissions=True)


def original(kind, code):
    check()
    require(kind in ("plan", "contract"), "附件类型无效。")
    dt, field = (PLAN, "original_file") if kind == "plan" else (CON, "attachment")
    doc = frappe.get_doc(dt, code)
    doc.check_permission("read")
    link = doc.get(field)
    require(link and link.startswith("/private/files/"), "尚未关联原件。")
    name = frappe.db.get_value(
        "File", dict(attached_to_doctype=dt, attached_to_name=doc.name, file_url=link, is_private=1), "name"
    )
    require(name, "找不到原件。")
    raw = frappe.get_doc("File", name).get_content()
    return dict(filename=doc.original_name, raw=base64.b64encode(raw).decode())


def validate_file(name, raw):
    ext = Path(name).suffix.lower()
    require(ext in (".pdf", ".png", ".jpg", ".jpeg", ".docx", ".doc"), "请选择合同图片、文档或便携文档。")
    require(
        raw.startswith(
            {
                ".pdf": b"%PDF-",
                ".png": b"\x89PNG",
                ".jpg": b"\xff\xd8",
                ".jpeg": b"\xff\xd8",
                ".docx": b"PK\x03\x04",
                ".doc": b"\xd0\xcf\x11\xe0",
            }[ext]
        ),
        "附件内容与扩展名不符。",
    )

"""保留原有 Frappe 路径、方法、参数和权限。业务实现见 services 目录。"""

import frappe
from .services import audit as _audit
from .services import documents as _documents
from .services import ledger as _ledger
from .services import plans as _plans
from .services import reviews as _reviews
from .services import suppliers as _suppliers
from .services import workspace as _workspace

# 兼容现有站点脚本和钩子，不增加远程可调用的方法。
from .services.common import (
    PLAN,
    LED,
    CON,
    SUP,
    ARCH,
    MAP,
    LABEL,
    CATS,
    require,
    text,
    date,
    quantity,
    number,
    category,
    validated_line,
    fields,
    version,
    locked,
    INITIAL_PROGRESS,
    clean_row,
)
from .services.documents import attach, validate_file
from .services.ledger import start_ledger
from .services.plans import read_xlsx, make_plan
from .services.suppliers import supplier
from .lifecycle import phase, save


@frappe.whitelist(methods=["POST"])
def create_plan(data):
    return _plans.create_plan(data)


@frappe.whitelist(methods=["POST"])
def assign_plan(data):
    from .services.assignment import assign_plan as assign

    return assign(data)


@frappe.whitelist(methods=["POST"])
def edit_line(data):
    return _plans.edit_line(data)


@frappe.whitelist(methods=["POST"])
def recommend_suppliers(data):
    return _suppliers.recommend_suppliers(data)


@frappe.whitelist(methods=["POST"])
def generate(data):
    return _ledger.generate_from_plan(data)


@frappe.whitelist(methods=["POST"])
def change(data):
    return _ledger.change(data)


@frappe.whitelist(methods=["GET"])
def workspace():
    return _workspace.workspace()


@frappe.whitelist(methods=["GET"])
def history():
    return _workspace.history()


@frappe.whitelist(methods=["GET"])
def original(kind, code):
    return _documents.original(kind, code)


@frappe.whitelist(methods=["POST"])
def review(data):
    return _reviews.review(data)


@frappe.whitelist(methods=["GET"])
def audit(ledger="", keyword="", offset=0, imports="0"):
    return _audit.audit(ledger, keyword, offset, imports)


@frappe.whitelist(methods=["POST"])
def batch_review(data):
    return _reviews.batch_review(data)


@frappe.whitelist(methods=["POST"])
def resolve_plan_row(data):
    return _plans.resolve_plan_row(data)


@frappe.whitelist(methods=["GET"])
def lookup_extra(key, query=""):
    return _workspace.lookup_extra(key, query)


@frappe.whitelist(methods=["GET"])
def download_extra(ledger, key):
    return _workspace.download_extra(ledger, key)

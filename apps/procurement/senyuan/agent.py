"""保留原有 Frappe 路径、方法、参数和权限。业务实现见 services 目录。"""

import frappe
from .services import access as _access
from .services import confirmation as _confirmation
from .services import plan_import as _plan_import
from .services import query as _query

# 兼容现有站点脚本和钩子，不增加远程可调用的方法。
from .services.access import ALLOWED, guard, principal
from .services.allocation import allocations, balance
from .services.common import drawing, ensure_read
from .services.ledger import generate
from .services.plan_import import (
    parse_worksheet,
    IMPORT_FIELDS,
    canonical_lines,
    plan_history,
    check_import,
    preview_import,
    batch_import,
    run_import,
    save_plan,
)
from .services.query import (
    plan_rows,
    ledger_rows,
    dates,
    labels,
    parse,
    ai_parse,
    local_terms,
    matches,
    totals,
    summarize,
)
from .services.tickets import token, take
import datetime as dt


@frappe.whitelist(methods=["GET"])
def who():
    return _access.who()


@frappe.whitelist(methods=["POST"])
def ask(data):
    return _query.ask(data)


@frappe.whitelist(methods=["POST"])
def inspect_plan(data):
    return _plan_import.inspect_plan(data)


@frappe.whitelist(methods=["POST"])
def prepare(data):
    return _confirmation.prepare(data)


@frappe.whitelist(methods=["POST"])
def confirm(ticket, thread=None):
    return _confirmation.confirm(ticket, thread)

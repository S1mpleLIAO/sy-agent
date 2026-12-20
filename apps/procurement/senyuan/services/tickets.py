"""会话绑定和一次性凭证。"""

import re
import secrets

import frappe
import frappe.sessions

from . import common as a
from .access import principal


def token(kind, data):
    key = secrets.token_hex(18)
    frappe.cache.set_value("sy:" + kind + ":" + principal() + ":" + key, data, expires_in_sec=600)
    return key


def take(kind, key, consume=False):
    a.require(isinstance(key, str) and re.fullmatch("[0-9a-f]{36}", key), "该操作无效")
    k = "sy:" + kind + ":" + principal() + ":" + key
    result = frappe.cache.get_value(k)
    if result is None:
        # Signal reinspection to the browser, including JSON-RPC errors wrapped by MCP.
        # Never renew or replay the original credential.
        if kind in ("file", "confirm", "dialog"):
            frappe.local.response_headers["X-SY-Review-Expired"] = "1"
        frappe.throw("当前账号的预览已失效，请重新核对")
    if consume:
        a.require(frappe.cache.set("sy:used:" + key, "1", nx=True, ex=700), "请勿重复确认")
        frappe.cache.delete_value(k)
    return result

"""Schedule membership reconciliation after role changes, never copy Frappe credentials."""
from pathlib import Path
import json
import frappe


def on_user_change(doc, method=None, *args, **kwargs):
    if not frappe.conf.get("sy_weknora_origin") or doc.name in ("Administrator", "Guest"):
        return
    old = doc.get_doc_before_save()
    buyer = lambda d: bool(d and d.enabled and any(r.role == "森远采购员" for r in d.roles))
    manager = lambda d: bool(d and d.enabled and any(r.role == "森远智能体管理员" for r in d.roles))
    if not (buyer(doc) or buyer(old) or manager(doc) or manager(old) or method == "on_trash"):
        return
    private = Path(frappe.get_site_path("private"))
    if method == "on_trash" or (buyer(old) and not buyer(doc)) or (old and old.email != doc.email):
        cfg = private / "wk-connector.json"
        if cfg.exists():
            client = json.loads(cfg.read_text())["client"]
            for user in {doc.name, old.name if old else doc.name}:
                for tok in frappe.get_all("OAuth Bearer Token", filters=dict(user=user, client=client, status="Active"), pluck="name"):
                    frappe.db.set_value("OAuth Bearer Token", tok, "status", "Revoked")
    def signal():
        try:
            (private / "wk-members.changed").touch()
        except OSError:
            frappe.log_error(title="WeKnora 角色同步通知失败，等待定时重试")
    frappe.db.after_commit.add(signal)


@frappe.whitelist(methods=["GET"])
def current():
    from .access import check
    check()
    frappe.local.response_headers["Cache-Control"] = "no-store"
    cfg = Path(frappe.get_site_path("private", "wk-connector.json"))
    active = False
    if cfg.exists():
        active = bool(frappe.db.exists("OAuth Bearer Token", dict(
            user=frappe.session.user, client=json.loads(cfg.read_text())["client"], status="Active"
        )))
    return dict(email=frappe.db.get_value("User", frappe.session.user, "email").lower(), mcp_active=active)

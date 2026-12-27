"""采购分工是单据快照。读取和写入权限仍由采购角色、单据权限决定。"""
import frappe
from senyuan.access import check
from .common import LED, PLAN, ensure_read, locked, require, text

CATEGORY = "SY Purchase Category"


def seed():
    if not frappe.db.exists(CATEGORY, "液压类"):
        frappe.get_doc(dict(doctype=CATEGORY, category_name="液压类", enabled=1,
                            plan_prefix="YY", source_label="液压")).insert(ignore_permissions=True)


def eligible(user):
    return bool(user and frappe.db.get_value("User", user, "enabled")
                and (user == "Administrator" or "森远采购员" in frappe.get_roles(user)))


def directory():
    ids = frappe.get_all("Has Role", filters={"parenttype": "User", "role": "森远采购员"}, pluck="parent")
    users = frappe.get_all("User", filters={"name": ["in", [*ids, "Administrator"]], "enabled": 1},
                           fields=["name", "full_name"], order_by="full_name asc, name asc")
    return {u.name: ("管理员" if u.name == "Administrator" else u.full_name or u.name) for u in users}


@frappe.whitelist()
def search_buyers(doctype, txt, searchfield, start, page_len, filters=None, **kwargs):
    frappe.only_for("System Manager")
    key = text(txt).lower()
    rows = [[uid, name] for uid, name in directory().items() if key in (uid + " " + name).lower()]
    i = max(0, int(start))
    return rows[i:i + min(100, max(1, int(page_len)))]


def categories():
    return frappe.get_all(CATEGORY, fields=["name", "source_label", "plan_prefix", "default_purchaser"],
                          filters={"enabled": 1}, order_by="name asc")


def infer(src, no, options):
    src = text(src)
    prefix, sep, _ = text(no).upper().partition("-")
    matches = [c for c in options if (src and src in (c.name, c.source_label))
               or (sep and prefix and prefix == c.plan_prefix)]
    return matches[0].name if len(matches) == 1 else ""


def resolve(data, src="", no="", current=None):
    """Explicit blank means unassigned. Omitted values use the plan/category defaults."""
    before = text(current.get("purchase_category")) if current else ""
    old_buyer = text(current.get("purchaser")) if current else ""
    group = text(data.get("purchaseCategory", before))
    if current is None and "purchaseCategory" not in data:
        group = infer(src, no, categories())
    default = ""
    if group and (group != before or current is None):
        config = frappe.db.get_value(CATEGORY, group, ["enabled", "default_purchaser"], as_dict=True)
        require(config and config.enabled, "该采购类别不可用，请刷新后重选。")
        if config.default_purchaser and eligible(config.default_purchaser):
            default = config.default_purchaser
    buyer = text(data.get("buyer", old_buyer if current else default))
    if buyer and buyer != old_buyer:
        require(eligible(buyer), "该负责人已停用或没有采购角色，请刷新后重选。")
    return {"purchase_category": group or None, "purchaser": buyer or None}


def update(doc, values):
    changes = []
    for field, label in (("purchase_category", "采购类别"), ("purchaser", "采购负责人")):
        if text(doc.get(field)) != text(values[field]):
            changes.append((label, doc.get(field), values[field]))
            doc.set(field, values[field])
    return changes


def inherit(plan, ledger, *, fill_only=False):
    changes = []
    for key, label in (("purchase_category", "采购类别"), ("purchaser", "采购负责人")):
        value = getattr(plan, key, None)
        if not value or (fill_only and getattr(ledger, key, None)):
            continue
        if key == "purchaser" and not eligible(value):
            frappe.throw("计划负责人已停用或失去采购角色，请先调整分工。")
        if key == "purchase_category":
            require(frappe.db.get_value(CATEGORY, value, "enabled"), "计划采购类别已停用，请先调整分工。")
        changes.append((label, None, value))
        setattr(ledger, key, value)
    return changes


def assign_plan(data):
    from senyuan.lifecycle import save

    check()
    data = frappe.parse_json(data)
    ensure_read(PLAN, data["no"])
    plan = locked(PLAN, data["no"], data["rev"])
    values = resolve(data, current=plan)
    if update(plan, values):
        plan.save(ignore_permissions=True)
    changed = 0
    if data.get("related") is not None:
        rows = data["related"]
        require(isinstance(rows, dict), "请核对交接清单。")
        current = frappe.get_list(LED, filters={"plan": plan.name, "ledger_status": ["in", ["进行中", "待确认"]]},
                                  pluck="name", limit_page_length=0)
        require(set(rows) == set(current), "关联台账已发生变化，请刷新后重试。")
        event = frappe.generate_hash(length=20)
        for key in sorted(rows):
            doc = locked(LED, key, rows[key])
            require(doc.plan == plan.name and doc.ledger_status in ("进行中", "待确认"), "台账状态已变化，请刷新。")
            diffs = update(doc, resolve(data, current=doc))
            if diffs:
                save(doc, "调整采购分工", diffs, reason="随计划 " + plan.name + " 交接", event=event)
                changed += 1
    return changed

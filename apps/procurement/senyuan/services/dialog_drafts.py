"""One durable, versioned checkpoint per Frappe account and KnowWork conversation."""

import hashlib
import json
import re
import secrets

import frappe

from senyuan import extra_fields as ex
from senyuan.services import common as a

DT = "SY Dialog Draft"
INVALID = "采购草稿格式无效，请重新核对"


def _key(thread):
    user = frappe.session.user
    created = frappe.db.get_value("User", user, "creation")
    return hashlib.sha256(f"{user}|{created}|{thread}".encode()).hexdigest()


def _get(key, lock=False, status=False):
    fields = ["revision_id"] if status else ["revision_id", "draft_body"]
    row = frappe.db.get_value(DT, key, fields, as_dict=True, for_update=lock)
    if not row:
        return "0", None
    return row.revision_id, json.loads(row.draft_body) if not status and row.draft_body else None


def _save(key, body):
    version = secrets.token_hex(16)
    frappe.db.set_value(DT, key, {"revision_id": version, "draft_body": json.dumps(body, ensure_ascii=False)})
    return version


def _text(obj, name, limit=160):
    value = obj.get(name, "")
    a.require(isinstance(value, str) and len(value) <= limit, INVALID)
    return value


def _files(files):
    a.require(isinstance(files, list) and 1 <= len(files) <= 10, INVALID)
    for f in files:
        a.require(isinstance(f, dict) and isinstance(f.get("size"), int) and f["size"] >= 0, INVALID)
        path = _text(f, "path", 512)
        a.require(not path or re.fullmatch(r"input/[^/\\]+", path), INVALID)
        item = dict(name=_text(f, "name", 512), size=f["size"], path=path,
                    sheet=_text(f, "sheet"), skip=f.get("skip") is True)
        if isinstance(f.get("meta"), dict):
            item["meta"] = {k: _text(f["meta"], k, 500) for k in ("no", "date", "src")}
        yield item


def _line(line, fields):
    a.require(isinstance(line, dict) and _text(line, "n", 16).isdigit(), INVALID)
    rows = line.get("rows")
    ext = line.get("extension", {})
    a.require(isinstance(rows, list) and 1 <= len(rows) <= 30 and all(isinstance(r, dict) for r in rows), INVALID)
    a.require(isinstance(ext, dict) and ext.keys() <= fields, "扩展字段已变化，请重新核对")
    return dict(n=line["n"], rev=_text(line, "rev"), selected=line.get("selected") is True,
                changed=line.get("changed") is True, link=_text(line, "link"),
                reason=_text(line, "reason", 4000), hasFiles=line.get("hasFiles") is True,
                rows=[dict(qty=_text(r, "qty", 64), vendor=_text(r, "vendor", 500)) for r in rows],
                extension={k: _text(ext, k, 65535) for k in ext})


def _clean(data):
    """Whitelist restorable inputs only. Never persist approvals, ticket keys, or file bytes."""
    a.require(isinstance(data, dict) and len(json.dumps(data, ensure_ascii=False).encode()) <= 2_000_000, INVALID)
    out = dict(stage=data.get("stage"), turn=_text(data, "turn", 160))
    if out["stage"] == "idle":
        return out
    if out["stage"] == "import":
        return dict(out, files=list(_files(data.get("files"))))
    plans = data.get("plans")
    a.require(out["stage"] == "review" and isinstance(plans, list) and 1 <= len(plans) <= 10, INVALID)
    fields = {f["key"] for f in ex.schema() if f["edit"] and f["type"] != "Attach"}
    result = []
    for plan in plans:
        a.require(isinstance(plan, dict) and isinstance(plan.get("lines"), list), INVALID)
        no = _text(plan, "no")
        a.ensure_read(a.PLAN, no)
        lines = [_line(row, fields) for row in plan["lines"]]
        a.require(len({line["n"] for line in lines}) == len(lines), INVALID)
        result.append(dict(no=no, rev=_text(plan, "rev"), lines=lines))
    a.require(len({p["no"] for p in result}) == len(result), INVALID)
    return dict(out, plans=result, blocked=data.get("blocked") is True)


def _readable(body):
    if not body:
        return body
    receipt = body.get("receipt", {})
    plans = [p["no"] for p in body.get("plans", [])]
    if receipt:
        plans = receipt.get("plans", [receipt["plan"]])
    if not all(frappe.has_permission(a.PLAN, "read", doc=no) for no in plans) or not all(
        frappe.has_permission(a.LED, "read", doc=i) for i in receipt.get("ids", [])
    ):
        return {"stage": "idle", "turn": body["turn"]}
    if body["stage"] == "review":
        allowed = {f["key"] for f in ex.schema() if f["edit"] and f["type"] != "Attach"}
        for plan in body["plans"]:
            for line in plan["lines"]:
                line["extension"] = {k: v for k, v in line["extension"].items() if k in allowed}
    return body


def _matches(body, data):
    if body["stage"] == "import":
        return data.get("kind") == ("batch_import" if len(body["files"]) > 1 else "import")
    if data.get("kind") != "generate":
        return False
    expected = {}
    for plan in body["plans"]:
        selected = {l["n"]: l for l in plan["lines"] if l["selected"]}
        if selected:
            expected[plan["no"]] = (plan["rev"], selected)
    batches = data.get("batches")
    if not isinstance(batches, list) or len(batches) != len(expected):
        return False
    for batch in batches:
        if not isinstance(batch, dict) or batch.get("no") not in expected:
            return False
        rev, lines = expected.pop(batch["no"])
        if rev != batch.get("rev") or {str(n) for n in batch.get("numbers", [])} != lines.keys():
            return False
        for k, line in lines.items():
            part = batch.get("parts", {}).get(k, {})
            link = batch.get("links", {}).get(k, {}).get("id", "")
            if link != line["link"] or part.get("rev") != line["rev"]:
                return False
            if not link and (
                part.get("rows") != [dict(r, vendor=r["vendor"].strip()) for r in line["rows"]]
                or part.get("reason", "") != line.get("reason", "").strip()
                or part.get("extension", {}) != line.get("extension", {})
            ):
                return False
    return True


def dispatch(action, thread, data, issue, approve):
    key = _key(thread)
    if action in ("draft_read", "draft_status"):
        version, body = _get(key, status=action == "draft_status")
        return dict(version=version, snapshot=_readable(body))

    expected = data.get("draftVersion")
    a.require(isinstance(expected, str) and expected, "核对单已失效，请刷新页面后继续")
    if action == "draft_save" and expected == "0":
        # MariaDB. Two first writers must lock the same row even before a checkpoint exists.
        user = frappe.session.user
        frappe.db.sql(
            """INSERT INTO `tabSY Dialog Draft`
            (name, creation, modified, owner, modified_by, revision_id, draft_body)
            VALUES (%s, NOW(6), NOW(6), %s, %s, '0', '') ON DUPLICATE KEY UPDATE name=name""",
            (key, user, user),
        )
    # Keep this lock until the Frappe POST transaction commits, including the business write.
    version, body = _get(key, lock=True)
    if expected != version:
        return dict(outdated=True)
    if action == "draft_save":
        return dict(version=_save(key, _clean(data.get("snapshot"))))
    if not body or body["stage"] not in ("import", "review") or body.get("blocked"):
        return dict(outdated=True)
    if action == "preview":
        a.require(_matches(body, data), "核对内容已变化，请载入最新进度")
        return issue(data, thread)
    a.require(action == "approve", INVALID)
    receipt = approve(data, thread)
    done = dict(stage="done", turn=receipt["turn"], receipt=receipt)
    return dict(receipt, draftVersion=_save(key, done))

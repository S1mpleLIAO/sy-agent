"""Procurement operations available through Frappe's built-in MCP call_method. No commits."""

import re
from datetime import date
from urllib.parse import urlencode

import frappe
from frappe.utils import today

from senyuan import extra_fields as ex
from senyuan.services import common as a
from senyuan.services.access import principal as sy_principal
from senyuan.services.allocation import allocations as sy_allocations
from senyuan.services.allocation import balance as sy_balance
from senyuan.services.common import ensure_read as sy_ensure_read
from senyuan.services.query import ledger_rows as sy_ledger_rows
from senyuan.services.query import matches as sy_matches
from senyuan.services.query import plan_rows as sy_plan_rows
from senyuan.services.query import summarize as sy_summarize
from senyuan.services.suppliers import recommend_suppliers as sy_recommend_suppliers
from senyuan.settings import procurement_url
from senyuan.sourcing import norm

ATTRS = {
    "ledger",
    "no",
    "code",
    "name",
    "spec",
    "vendor",
    "contract",
    "drawing",
    "category",
    "src",
    "phase",
    "progress",
    "order",
    "arr",
    "pay",
    "bill",
}
DATES = {"date", "due", "generated", "eta", "importDay", "ordered", "received", "archived", "updated"}


def request(data):
    sy_principal()
    d = frappe.parse_json(data or {})
    a.require(isinstance(d, dict), "请提供查询条件")
    return d


def url(action, **kw):
    return procurement_url() + "?" + urlencode(dict(syTask=action, **kw))


@frappe.whitelist(methods=["POST"])
def fields(data=None):
    """List visible procurement ledger extension fields and supported filters."""
    request(data)
    items = [
        dict(
            key=f["key"],
            label=f["label"],
            type=f["type"],
            choices=f["options"],
            filter=f["filter"],
            editInWorkbench=f["edit"],
            requiresConfirmation=True,
            required=f["required"],
        )
        for f in ex.schema()
        if f["type"] != "Attach"
    ]
    return dict(today=today(), extensions=items, writableViaMCP=False)


@frappe.whitelist(methods=["POST"])
def query(data=None):
    """Read one authorized slice of current plans or ledger with explicit filters. No file access."""
    d = request(data)
    scope = d.get("scope", "ledger")
    a.require(scope in ["plan", "ledger"], "scope 请选择 plan 或 ledger")
    pl = scope == "plan"
    a.require(
        set(d)
        <= {
            "scope",
            "filters",
            "extension",
            "show",
            "by",
            "start",
            "end",
            "group",
            "page",
            "mode",
            "include_cancel",
            "keyword",
            "limit",
        },
        "存在不支持的查询条件",
    )
    filters = d.get("filters") or {}
    valid = ATTRS - (
        {"ledger", "vendor", "contract", "category", "phase", "order", "arr", "pay", "bill"}
        if pl
        else {"progress"}
    )
    a.require(
        isinstance(filters, dict)
        and filters.keys() <= valid
        and all(isinstance(v, (str, int)) and str(v).strip() for v in filters.values()),
        "该查询对象不支持指定字段，或筛选值为空",
    )
    by = d.get("by") or "date"
    a.require(by in ({"date", "due", "importDay"} if pl else DATES - {"importDay"}), "日期类型无效")
    group = d.get("group") or ""
    a.require(
        group in (["", "name", "no", "month"] if pl else ["", "name", "category", "vendor", "no", "month"]),
        "分组不支持",
    )
    span = None
    if d.get("start") or d.get("end"):
        days = [
            today() if v == "today" else str(v)
            for v in (d.get("start") or "0001-01-01", d.get("end") or "9999-12-31")
        ]
        span = [date.fromisoformat(v).isoformat() for v in days]
        a.require(span[0] <= span[1], "日期范围无效")
    state = {k: v for k, v in filters.items() if k in ("arr", "pay", "bill", "order", "phase", "progress")}
    eq = {k: norm(str(v)) for k, v in filters.items() if k not in state}
    f = dict(
        status=state,
        date=by,
        span=span,
        mode=d.get("mode", "list"),
        group=group,
        include_cancel=d.get("include_cancel") is True or state.get("phase") == "已取消",
    )
    ext = d.get("extension") or {}
    show = d.get("show") or []
    a.require(isinstance(ext, dict) and isinstance(show, list), "扩展字段格式不正确")
    meta = {x["key"]: x for x in ex.schema() if x["type"] != "Attach"} if (ext or show) and not pl else {}
    a.require(
        set(show) <= meta.keys() and all(k in meta and meta[k]["filter"] for k in ext),
        "扩展字段未授权或没有开启筛选",
    )
    kw = norm(str(d.get("keyword") or ""))
    records = sy_plan_rows() if pl else sy_ledger_rows()
    rows = []
    for r in records:
        if not sy_matches(r, f) or any(norm(str(r.get(k) or "")) != v for k, v in eq.items()):
            continue
        if kw and not any(kw in norm(str(r.get(k) or "")) for k in valid):
            continue
        rows.append(r)
    if meta and rows:
        keys = sorted(set(ext) | set(show))
        values = frappe.get_list(a.LED, fields=["name", *keys], limit_page_length=0)
        extra = {x.name: {k: ex.display(meta[k], x.get(k)) for k in keys} for x in values}
        rows = [
            r
            for r in rows
            if r["ledger"] in extra
            and all(norm(extra[r["ledger"]][k]) == norm(str(v)) for k, v in ext.items())
        ]
        for r in rows:
            r["extra"] = {meta[k]["label"]: extra[r["ledger"]][k] for k in show}
    limit = max(1, min(12, int(d.get("limit", 8))))
    page = max(1, int(d.get("page", 1)))
    start = (page - 1) * limit
    out = dict(
        today=today(), scope=scope, count=len(rows), page=page, more=start + limit < len(rows), dates=span, by=by
    )
    if pl:
        out["plans"] = len({r["no"] for r in rows})
    if group or f["mode"] in ("price", "stats"):
        stats = sy_summarize(rows, f, "")
        if not pl:
            out["totals"] = stats["totals"]
        if group:
            out.update(groups=stats["groups"][start : start + limit], groupCount=stats["groupCount"])
        if f["mode"] == "price":
            out.update(prices=stats["prices"][start : start + limit], priceCount=stats["priceCount"])
        # 两种汇总可以同时请求，最后一个分组展示完才结束翻页。
        out["more"] = start + limit < max(out.get("groupCount", 0), out.get("priceCount", 0))
    if not group and f["mode"] not in ("stats", "price"):
        keys = (
            "no n name spec code qty due progress remaining"
            if pl
            else "ledger no name spec vendor amount phase eta order arr pay bill extra"
        ).split()
        out["items"] = [
            {k: r[k] for k in keys if r.get(k) not in (None, "")} for r in rows[start : start + limit]
        ]
        if len(rows) == 1 and not pl:
            out["view"] = url("edit", ledger=rows[0]["ledger"])
    return out


@frappe.whitelist(methods=["POST"])
def plan_import(data=None):
    """Check duplicate plan numbers. The member chat card reads the original Excel attachment."""
    from senyuan.dialog import proposal

    d = request(data)
    no = str(d.get("no") or "").strip()[:80]
    # Inspection is performed on the actual conversation original in the member browser.
    # No number in an MCP request says nothing about the presence of an attachment.
    result = dict(
        **proposal("import", no),
        stage="awaiting_workbook_review",
        action="已发起原件核对。对话内会自动识别和查重，当前尚未拿到核对结果，请勿宣称已完成。"
        "不要推断文件缺失或要求重传，不要重复调用或发问卷。只提示用户核对识别结果，新计划点“确认导入计划”，若提示重复且核对一致则点“使用已有计划继续”。",
    )
    if no:
        result.update(plan=no, existing=bool(frappe.get_list(a.PLAN, filters={"name": no}, limit=1)))
    return result


def _scope(d, picks):
    """Normalise a delta without treating its targets as the full selection."""
    nums = d.get("numbers", [])
    a.require(
        isinstance(nums, list)
        and ("numbers" not in d or 1 <= len(nums) <= 200)
        and all(re.fullmatch(r"[1-9][0-9]*", str(n)) for n in nums)
        and len(set(map(str, nums))) == len(nums),
        "请核对计划明细序号",
    )
    assigned = {p["line"] for p in picks}
    wanted = set(map(str, nums)) or assigned
    op = d.get("operation", "assign" if picks and not nums else "replace")
    a.require(op in ("replace", "add", "remove", "assign"), "无法识别范围操作")
    if op == "assign":
        a.require(assigned and assigned == wanted, "只换供应商时请明确需要修改的行")
    else:
        a.require(nums or "operation" not in d, "请提供要操作的行号")
    a.require(op != "remove" or not picks, "移除行不能同时分配供应商")
    a.require(assigned <= wanted, "指定供应商的行不在本次生成范围内")
    return op, wanted, assigned


@frappe.whitelist(methods=["POST"])
def build_ledger(data=None):
    """Prepare supplier and duplication review for unallocated plan lines, never create a ledger."""
    from senyuan.dialog import proposal, proposal_picks

    d = request(data)
    a.require(d.keys() <= {"no", "numbers", "assignments", "operation"}, "请核对计划编号、序号和分配")
    no = str(d.get("no") or "").strip()
    picks = proposal_picks(d["assignments"]) if "assignments" in d else []
    op, wanted, assigned = _scope(d, picks)
    a.require(no or not wanted, "指定明细时请提供计划编号")
    if not no:
        return dict(**proposal("generate"), action="请在对话内选择计划，默认选择待采行，可展开调整范围，回复末尾列出 card 值。")
    sy_ensure_read(a.PLAN, no)
    doc = frappe.get_doc(a.PLAN, no)
    progress = sy_allocations()
    a.require(wanted <= {str(l.line_number) for l in doc.items}, "部分序号不属于该采购计划")
    if op == "remove":
        removed = [l.line_number for l in doc.items if str(l.line_number) in wanted]
        return dict(
            **proposal("generate", doc.name, removed, operation=op, rev=a.version(doc)),
            plan=no, operation=op, affected=removed, first=[],
            action="仅从当前草稿移除指定原序号，其他行及其他计划不变，不会删除计划或已有台账。若已移空，说明可重新追加，不能提示确认生成。",
        )
    selected = [
        l
        for l in doc.items
        if (not wanted or str(l.line_number) in wanted) and sy_balance(l, progress)["progress"] != "已生成"
    ]
    if not selected:
        # Even a zero-row response must supersede a broader ticket in the current conversation.
        return dict(
            **proposal("allocated", doc.name),
            plan=no,
            count=0,
            action="选择范围已全部分配，请勿重复生成。请在回复末尾单独列出 card 值以停止旧核对。",
        )
    chosen = [l.line_number for l in selected]
    if op == "add" or "operation" in d:
        a.require(len(chosen) == len(wanted), "部分指定行已全部分配，请重新核对范围")
    a.require(assigned <= set(map(str, chosen)), "部分指定行已全部分配，请重新核对范围")
    candidates = sy_recommend_suppliers(
        dict(no=no, rev=a.version(doc), numbers=[l.line_number for l in selected[:12]])
    )
    review = []
    for l in selected[:12]:
        r = next(x for x in candidates if x["n"] == l.line_number)
        review.append(
            dict(
                line=l.line_number,
                item=l.item_title,
                remaining=sy_balance(l, progress)["remaining"],
                bulkVendor=r["bulkVendor"],
                vendors=[x["vendor"] for x in r["options"][:4]],
                evidence=[
                    dict(
                        vendor=x["vendor"], basis=x.get("basis"), history_rows=x["count"], last_plan=x["last"]
                    )
                    for x in r["options"][:4]
                    if x["kind"] in ("no_spec", "no_code", "drawing")
                ],
                conflicts=bool(r.get("flags") or r.get("review")),
                possible=len(r["possible"]),
            )
        )
    # Assignment targets describe changes to an existing draft, never a new selection.
    offer = proposal(
        "generate", doc.name, chosen if wanted else [], picks,
        adjust_only=op == "assign", rev=a.version(doc), operation=op,
    )
    return dict(
        **offer,
        plan=no,
        operation=op,
        affected=chosen[:200],
        count=len(selected),
        first=review,
        action={
            "add": "只追加指定行，保留原选行、拆分和其他计划。返回行仅是本次追加目标。",
            "assign": "仅修改指定行供应商，保留其余选中行和其他计划。返回行仅是修改目标，不代表完整范围。",
            "replace": "本次用指定明细替换原生成范围，未改的重叠行保留原分配。",
        }[op] + "这是草稿。最终由本人核对提交。仅 bulkVendor 可作为推荐。候选名单不能证明供应商是新增或已存在。",
    )

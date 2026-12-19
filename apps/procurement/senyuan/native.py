"""Procurement operations available through Frappe's built-in MCP call_method. No commits."""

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
    exists = bool(no and frappe.get_list(a.PLAN, filters={"name": no}, limit=1))
    return dict(
        **proposal("import", no),
        plan=no or None,
        existing=exists if no else None,
        action="请在本对话核对附件，可一次选择 1 至 10 份 .xlsx 计划，系统自动查重，仅展开异常。核对后点击“确认导入计划”，再核对推荐与异常并点击“确认生成台账”。未上传请使用输入框的附件按钮。若计划已存在，请核对差异后选择已有计划。请在回复末尾单独列出 card 值。",
    )


@frappe.whitelist(methods=["POST"])
def build_ledger(data=None):
    """Prepare supplier and duplication review for unallocated plan lines, never create a ledger."""
    from senyuan.dialog import proposal, proposal_picks

    d = request(data)
    a.require(d.keys() <= {"no", "numbers", "assignments"}, "请核对计划编号、序号和分配")
    no = str(d.get("no") or "").strip()
    nums = d.get("numbers", [])
    a.require(
        isinstance(nums, list)
        and ("numbers" not in d or 1 <= len(nums) <= 200)
        and all(str(n).isdigit() for n in nums)
        and len(set(map(str, nums))) == len(nums),
        "请核对计划明细序号",
    )
    picks = proposal_picks(d["assignments"]) if "assignments" in d else []
    assigned = {p["line"] for p in picks}
    wanted = set(map(str, nums)) or assigned
    a.require(assigned <= wanted, "指定供应商的行不在本次生成范围内")
    a.require(no or not wanted, "指定明细时请提供计划编号")
    if not no:
        return dict(**proposal("generate"), action="请在对话内选择计划，默认选择待采行，可展开调整范围，回复末尾列出 card 值。")
    sy_ensure_read(a.PLAN, no)
    doc = frappe.get_doc(a.PLAN, no)
    progress = sy_allocations()
    a.require(wanted <= {str(l.line_number) for l in doc.items}, "部分序号不属于该采购计划")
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
    # Initial assignment-only cards are scoped to those lines. In a review they only edit existing picks.
    offer = proposal(
        "generate", doc.name, chosen if wanted else [], picks,
        adjust_only=bool(picks and not nums), rev=a.version(doc),
    )
    return dict(
        **offer,
        plan=no,
        count=len(selected),
        first=review,
        action="仅 bulkVendor 非空且无冲突、无相似台账时在草稿预填供应商，品名一致且历史供应商唯一时，缺产品编码按规格或材质匹配，缺规格按产品编码匹配。冲突和疑似重复需复核。evidence 为参考依据。请在对话内确认供应商、拆分和关联，提交前检查汇总。回复末尾单独列出 card 值。",
    )

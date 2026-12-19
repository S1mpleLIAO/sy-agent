"""计划和台账筛选、日期处理及统计。"""

import calendar
import datetime as dt
import json
import re
from decimal import Decimal as D
from pathlib import Path

import frappe
import frappe.sessions
from frappe.utils import today

from senyuan.sourcing import norm
from senyuan.settings import integration

from . import common as a
from .access import principal
from .allocation import allocations, balance
from .common import drawing
from .tickets import take, token


def plan_rows():
    plans = frappe.get_list(
        a.PLAN,
        fields=[
            "name",
            "plan_date",
            "origin_label",
            "creation",
            "original_name",
            "modified",
            "check_note",
            "sy_import",
        ],
        limit_page_length=0,
        order_by="plan_date desc,name desc",
    )
    if not plans:
        return []
    items = frappe.get_all(
        "SY Plan Item",
        filters={"parent": ["in", [p.name for p in plans]]},
        fields=["*"],
        order_by="idx",
        limit_page_length=0,
    )
    parents = {p.name: p for p in plans}
    progress = allocations()
    out = []
    for l in items:
        p = parents[l.parent]
        r = a.fields(l)
        r.update(
            no=p.name,
            date=a.text(p.plan_date),
            src=p.origin_label,
            importDay=str(p.creation)[:10] if p.original_name else "",
            drawing=l.sy_drawing or drawing(l.plan_note),
            lineId=l.name,
            rev=str(p.modified),
        )
        r.update(balance(l, progress))
        out.append(r)
    return out


def ledger_rows():
    cols = [
        "name",
        "creation",
        "modified",
        "item_title",
        "specification",
        "request_qty",
        "unit_label",
        "planned_date",
        "product_code",
        "plan_note",
        "plan",
        "line_number",
        "plan_date",
        "origin_label",
        "material_type",
        "purchased_qty",
        "purchase_unit",
        "unit_price",
        "price_entered",
        "expected_date",
        "supplier",
        "contract",
        "legacy_contract",
        "order_state",
        "arrival_state",
        "payment_state",
        "invoice_state",
        "remarks",
        "office_note",
        "ordered_on",
        "received_on",
        "ledger_status",
        "archive_ref",
        "record_source",
        "archived_at",
        "approved_at",
    ]
    docs = frappe.get_list(a.LED, fields=cols, order_by="plan_date desc,name desc", limit_page_length=0)
    contracts = (
        {
            c.name: c.original_name
            for c in frappe.get_list(a.CON, fields=["name", "original_name"], limit_page_length=0)
        }
        if frappe.has_permission(a.CON, "read")
        else {}
    )
    rows = []
    for d in docs:
        r = a.fields(d)
        r.update(a.clean_row(d))
        r.update(
            ledger=d.name,
            no=d.plan or "",
            phase=d.ledger_status,
            date=a.text(d.plan_date),
            contract=d.contract or d.legacy_contract or "",
            src=d.origin_label or "",
            unit=d.purchase_unit or d.unit_label or "",
            drawing=drawing(d.plan_note),
            num=d.purchased_qty or 0,
            file=contracts.get(d.contract) or "",
            ordered=a.text(d.ordered_on),
            received=a.text(d.received_on),
            archived=a.text(d.archived_at or d.approved_at)[:10],
            generated="" if d.archive_ref or d.record_source == "Excel 导入" else str(d.creation)[:10],
            updated=str(d.modified)[:10],
        )
        rows.append(r)
    return rows


labels = {
    "date": "计划日期",
    "generated": "台账生成日期",
    "importDay": "导入日期",
    "ordered": "下单登记日期",
    "received": "到货登记日期",
    "archived": "归档日期",
    "due": "计划供货时间",
    "eta": "预计供货时间",
    "updated": "最后修改日期",
}


def dates(q):
    now = dt.date.fromisoformat(today())

    def day(x):
        return x.isoformat()

    if "今天" in q or "今日" in q or "昨天" in q or "明天" in q:
        t = day(now + dt.timedelta(days=1 if "明天" in q else -1 if "昨天" in q else 0))
        return [t, t]
    if "本周" in q or "这周" in q:
        t = now - dt.timedelta(days=now.weekday())
        return [day(t), day(t + dt.timedelta(days=6))]
    hits = re.findall(
        r"(?<!\d)(?:(20\d\d)[年./-])?(\d{1,2})月(\d{1,2})[日号]|(?<!\d)(20\d\d)[./-](\d\d?)[./-](\d\d?)(?![\d-])",
        q,
    )
    if hits:
        ds = [day(dt.date(int(y or Y or now.year), int(m or M), int(d or DD))) for y, m, d, Y, M, DD in hits]
        return [ds[0], ds[-1]]
    year = re.search(r"(20\d{2})年", q)
    y = int(year[1]) if year else now.year - int("去年" in q)
    m = re.search(r"(\d{1,2})月", q)
    if m or re.search("本月|这个月|上月|上个月", q):
        month = int(m[1]) if m else now.month - int(bool(re.search("上个?月", q)))
        if month == 0:
            y -= 1
            month = 12
        return [day(dt.date(y, month, 1)), day(dt.date(y, month, calendar.monthrange(y, month)[1]))]
    if year or "今年" in q or "去年" in q:
        return [str(y) + "-01-01", str(y) + "-12-31"]
    return []


def parse(q, old):
    more = bool(old and re.search("其中|只看|这些|这批|上述|上面|这几|再筛|上次|按.+分组|^导出|^继续", q))
    plan = bool(
        re.search(
            r"采购计划|需求|未生成|待生成|没.{0,3}生成|导入|上传|计划供货|要求供货|需要供货|计划明细|计划里|计划中|生成台账|YY[- ]?\d+",
            q,
            re.I,
        )
    ) and not re.search("已生成的台账|台账记录|关联合同|查询台账|对应台账", q)
    if re.search("历史价格|价格对比|报价|历史采购|台账明细", q):
        plan = False
    if more:
        plan = old["scope"] == "plan"
    f = dict(
        scope="plan" if plan else "ledger",
        terms=[],
        status={},
        group="",
        mode="list",
        span=dates(q),
        date="date",
        include_cancel="取消" in q,
        follow=more,
    )
    for pattern, k in [
        ("导入|上传", "importDay"),
        ("新增|生成日期|生成的台账", "generated"),
        ("计划供货|要求供货|需要供货", "due"),
        ("供货|应.{0,2}到货|预计|交期|交付", "eta"),
        ("实际到货|到货的|收到", "received"),
        ("下单", "ordered"),
        ("归档", "archived"),
        ("修改", "updated"),
    ]:
        if re.search(pattern, q):
            f["date"] = k
            break
    if plan and f["date"] not in ["importDay", "date"]:
        f["date"] = "due" if f["date"] == "eta" or f["date"] == "due" else "date"
    if not plan and f["date"] == "importDay":
        f["date"] = "generated"
    for k, patterns in {
        "arr": [
            ("未到货|没.{0,2}到货|待到货|尚未到", "未到货"),
            ("部分到货", "部分到货"),
            ("已.{0,2}到货|到货了", "已到货"),
        ],
        "pay": [("未付|没.{0,3}付|待付", "未付款"), ("部分付", "部分付款"), ("已.{0,2}付", "已付款")],
        "bill": [
            ("未结|没.{0,2}结|没开|未开|发票待结", "未结"),
            ("部分已结", "部分已结"),
            ("发票已结", "已结"),
        ],
        "order": [("未下单|没.{0,2}下单|待下单", "未下单"), ("已下单", "已下单")],
        "phase": [
            ("进行中", "进行中"),
            ("待审核", "待审核"),
            ("待确认", "待确认"),
            ("已归档", "已归档"),
            ("已取消", "已取消"),
        ],
    }.items():
        for pat, v in patterns:
            if re.search(pat, q):
                f["status"][k] = v
                break
    if re.search("没.{0,2}关联合同|无合同|未关联合同", q):
        f["status"]["contract"] = "未关联合同"
    if (
        re.search("当前|目前|待跟进|未完成|正在执行|还没|还有哪些", q)
        and not plan
        and "phase" not in f["status"]
    ):
        f["status"]["phase"] = "未完成"
    if plan:
        f["status"] = {}
        if re.search("未生成|没.{0,3}生成|未处理|待采购|没处理|待生成|部分生成|生成台账|待分配|未分配", q):
            f["status"]["progress"] = "部分生成" if "部分生成" in q else "待处理"
    if re.search("单价|价格|比价|报价|涨价|多少钱", q):
        f["mode"] = "price"
    elif re.search("合同", q) and not plan:
        f["mode"] = "contract"
    if re.search("按供应商|哪.{0,2}供应商|哪家|供应商分析|供应商汇总|按厂家|在哪里买|在哪.{0,4}买", q):
        f["group"] = "vendor"
    if re.search("按类别|按物料类别|各类别", q):
        f["group"] = "category"
    if re.search("按品名|按物料分", q):
        f["group"] = "name"
    if "按计划" in q:
        f["group"] = "no"
    if "按月" in q:
        f["group"] = "month"
    return f


def ai_parse(q, f):
    # Explicit user opt-in. No file, history, identity, session or DB content in request.
    import requests

    prompt = (
        """你是采购检索解析器，只输出JSON，禁止编造字段。scope=plan(计划需求)或ledger(实际台账)；terms是明确点名的供应商、品名、型号、项目、编码、编号的字符串数组，去掉语气、日期、金额、状态和泛称，不猜同义词；group=vendor/category/name/no/month或空；mode=list/price/contract；date=date计划日期/generated台账生成日期/importDay计划导入/ordered下单/received到货登记/eta预计供货/due计划供货/archived归档。span是开始和结束日期YYYY-MM-DD数组，没要求就[]。今天"""
        + today()
        + """。status是对象，按需使用order=已下单/未下单，arr=已到货/未到货/部分到货，pay=已付款/未付款/部分付款，bill=已结/未结，phase=进行中/已归档/待确认/待审核，progress=待处理/已生成/部分生成。金额、统计、汇总必须交给内网执行，不输出解释。"""
    )
    prompt += (
        "\n"
        + (Path(__file__).resolve().parents[2] / "skills" / "sy-query" / "SKILL.md")
        .read_text()
        .split("---")[-1]
    )
    s = requests.Session()
    s.trust_env = False
    r = s.post(
        "https://api.deepseek.com/chat/completions",
        headers={
            "Authorization": "Bearer "
            + Path("/home/frappe/frappe-bench/sites/.sy-query-provider")
            .read_text(encoding="utf-8-sig")
            .strip()
        },
        json={
            "model": "deepseek-flash",
            "messages": [{"role": "system", "content": prompt}, {"role": "user", "content": q}],
            "temperature": 0,
            "max_tokens": 460,
            "thinking": {"type": "disabled"},
            "response_format": {"type": "json_object"},
        },
        proxies={"https": integration().get("https_proxy")},
        timeout=(4, 18),
        allow_redirects=False,
    )
    r.raise_for_status()
    o = json.loads(r.json()["choices"][0]["message"]["content"])
    for k, choices in [
        ("scope", ["plan", "ledger"]),
        ("date", list(labels)),
        ("group", ["vendor", "category", "name", "month", "no", ""]),
        ("mode", ["list", "price", "contract"]),
    ]:
        if o.get(k) in choices and not (k == "scope" and f["follow"]):
            f[k] = o[k]
    if isinstance(o.get("terms"), list):
        f["terms"] = [
            t.strip()
            for t in o["terms"][:8]
            if isinstance(t, str) and t.strip() and t.strip().lower() in q.lower()
        ]
    if isinstance(o.get("status"), dict):
        for k, v in o["status"].items():
            if k in ["arr", "pay", "bill", "order", "phase", "progress"] and isinstance(v, str) and v:
                f["status"][k] = v[:16]
    if len(o.get("span") or []) == 2:
        f["span"] = [dt.date.fromisoformat(d).isoformat() for d in o["span"]]


def _site_terms():
    """Local search hints may include suppliers or project names. Keep them in the private site."""
    path = Path(frappe.get_site_path("private", "sy-query-terms.json"))
    try:
        entries = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return ["加急", "备货"]
    except (json.JSONDecodeError, UnicodeError):
        frappe.throw("采购检索词文件格式错误，请联系管理员检查。")
    if not isinstance(entries, list) or any(not isinstance(t, str) or not t.strip() for t in entries):
        frappe.throw("采购检索词应为非空字符串组成的列表，请联系管理员检查。")
    return [norm(t) for t in entries if norm(t)]


def local_terms(q, rows):
    q = re.sub(r"(?<![A-Za-z0-9])(?:20\d\d)[-/]\d\d?[-/]\d\d?(?![-\d])", " ", q)
    terms = re.findall(
        r"(?i)\b(?:YY|TZ)-\d+|(?:YY|TZ)-\d+|WG\d{6,}|[a-zA-Z0-9]+[A-Za-z\d/()._-]{3,}|\d{4,}",
        re.sub(r"20\d\d(?:[-/.]\d{1,2}){2}(?![-\d])|20\d\d年|\d+元", " ", q),
    )
    tokens = re.findall('[「“"]([^”」"]+)[”」"]', q)
    q = norm(q)
    for key in ["vendor", "name", "spec", "contract", "drawing", "code", "category"]:
        candidates = {norm(r.get(key)) for r in rows if r.get(key)}
        valid = [
            x
            for x in candidates
            if 2 <= len(x) <= 100
            and x in q
            and x not in ["其他", "备货", "采购", "液压", "合同", "单价", "价格", "计划", "发票", "供应商"]
        ]
        if valid:
            t = max(valid, key=len)
            terms = [z for z in terms if norm(z) not in t]
            terms.append(t)
        elif key == "vendor":
            matches = [
                q[i : i + j]
                for j in range(7, 2, -1)
                for i in range(len(q) - j + 1)
                if any(q[i : i + j] in v for v in candidates)
                and not re.search(r"公司|供应商|采购|台账|合同|计划|液压件", q[i : i + j])
            ]
            if matches and not any(matches[0] in z for z in terms):
                terms.append(matches[0])
    for x in _site_terms():
        if x in q and not any(x in norm(t) for t in terms):
            terms.append(x)
    return list(dict.fromkeys([*tokens, *terms]))[:10]


def matches(r, f):
    if r.get("phase") == "已取消" and not f["include_cancel"]:
        return False
    if f["span"] and not f["span"][0] <= str(r.get(f["date"]) or "")[:10] <= f["span"][1]:
        return False
    for k, v in f["status"].items():
        if v == "未完成":
            if r.get("phase") in ("已归档", "已取消"):
                return False
        elif v == "未关联合同":
            if r.get("contract"):
                return False
        elif v == "待处理":
            if r.get("progress") == "已生成":
                return False
        elif v in ("未到货", "未付款", "未结") and r.get(k) in ("部分到货", "部分付款", "部分已结"):
            continue
        elif r.get(k) != v:
            return False
    return True


def totals(rows):
    amounts = []
    qty = {}
    for r in rows:
        if r.get("num") and r.get("unit"):
            u = r["unit"]
            qty[u] = qty.get(u, D(0)) + D(str(r["num"]))
            if r.get("price") and D(str(r["price"])) > 0:
                amounts.append(D(str(r["num"])) * D(str(r["price"])))
    return dict(
        count=len(rows),
        qty="、".join(a.number(v) + k for k, v in qty.items()),
        valid=len(amounts),
        amount=str(sum(amounts).quantize(D(".01"))) if amounts else "—",
    )


def summarize(rows, f, q):
    groups = {}
    prices = {}
    g = f["group"]
    for r in rows:
        if g:
            k = str(r.get(f.get("date") or "date") or "")[:7] if g == "month" else r.get(g)
            groups.setdefault(k or "未记录", []).append(r)
        if (
            f["mode"] == "price"
            and r.get("price")
            and D(str(r["price"])) > 0
            and r.get("unit")
            and (r.get("spec") or r.get("drawing"))
        ):
            key = " / ".join(str(r.get(k) or "—") for k in ["name", "spec", "code", "drawing", "unit"])
            prices.setdefault(key, []).append(r)
    result = sorted(
        (dict(label=k, **totals(rs)) for k, rs in groups.items()),
        key=lambda x: (-x["count"], x["label"]),
    )
    stats = []
    offer = re.search(r"报价\s*(\d+(?:\.\d+)?)", q)
    for k, v in prices.items():
        vs = [D(str(x["price"])) for x in v]
        last = vs[0]
        stats.append(
            dict(
                label=k,
                n=len(v),
                low=str(min(vs)),
                high=str(max(vs)),
                last=str(last),
                day=v[0]["date"],
                mean=str((sum(vs) / len(vs)).quantize(D(".01"))),
                delta=str(((D(offer[1]) / last - 1) * 100).quantize(D(".01"))) + "%" if offer else "",
            )
        )
    # ledger_rows 按计划日、台账号倒序，价格最近日期相同时按分组名称稳定排序。
    stats.sort(key=lambda x: x["label"])
    stats.sort(key=lambda x: x["day"] or "", reverse=True)
    return dict(
        groups=result,
        groupCount=len(result),
        prices=stats,
        priceCount=len(stats),
        totals=totals(rows),
    )


def ask(data):
    principal()
    d = frappe.parse_json(data)
    q = a.text(d.get("q"))[:260]
    old = None
    if d.get("previous"):
        prev = d["previous"]
        a.require(isinstance(prev, str) and re.fullmatch("[0-9a-f]{36}", prev), "查询编号无效")
        old = frappe.cache.get_value("sy:query:" + principal() + ":" + prev)
        if old is None and d.get("thread") and d.get("savedTurn"):
            from senyuan.chat_history import restore

            old = restore(d["thread"], d["savedTurn"])
        a.require(old is not None, "上次查询已过期，请重新打开该对话或开启新对话")
    if (d.get("page") or d.get("repaginate")) and old:
        f = old["filter"]
        q = old["q"]
    else:
        a.require(q, "请输入采购查询条件")
        try:
            f = parse(q, old)
        except (ValueError, calendar.IllegalMonthError):
            frappe.throw("请核对日期")
        if d.get("ai") is True and not d.get("repaginate") and not d.get("similar"):
            try:
                ai_parse(q, f)
                f["agent"] = "DeepSeek"
            except Exception:
                frappe.throw("语义解析暂不可用，可取消勾选后使用内网查询")
    if d.get("similar") and d.get("basis"):
        original = take("query", d["basis"])
        a.require(original["q"] == q, "请重新查询")
        f = original["filter"]
    pl = f["scope"] == "plan"
    rows = plan_rows() if pl else ledger_rows()
    idkey = "lineId" if pl else "ledger"
    if old and old.get("approx") and f["follow"] and not d.get("repaginate"):
        frappe.throw("相似项不能并入精确统计，请输入完整规格或台账编号重新查询")
    if old and (f["follow"] or d.get("page") or d.get("repaginate")):
        allowed = set(old["ids"])
        rows = [r for r in rows if r[idkey] in allowed]
    if not f["terms"] and not f.get("agent"):
        f["terms"] = local_terms(q, rows)
    if q.strip().upper().startswith("YY-") and "台账" in q and "生成" not in q:
        f["terms"] = local_terms(q, rows)
    if f["mode"] == "contract" and "contract" not in f["status"] and not pl:
        rows = [r for r in rows if r["contract"]]
    if (
        not f["terms"]
        and not f["status"]
        and not f["span"]
        and not f["group"]
        and not re.search(
            "全部|所有|总共|共多少|总数|多少条|多少份|导出|生成台账|所有计划|采购概况|合同列表", q
        )
    ):
        frappe.throw("请补充品名、编号、日期或状态。任意关键词可加中文引号，例如“示例泵业”。")
    filtered = []
    similar = []
    for r in rows:
        if not matches(r, f):
            continue
        fields = [
            norm(r.get(k))
            for k in (
                "no",
                "ledger",
                "name",
                "spec",
                "code",
                "drawing",
                "vendor",
                "contract",
                "note",
                "memo",
                "src",
                "category",
                "oa",
            )
        ]
        vals = [norm(t) for t in f["terms"]]
        if all(t in fields for t in vals):
            filtered.append(r)
        elif all(any(t in v for v in fields) for t in vals):
            similar.append(r)
    approximate = bool(d.get("similar")) or bool(
        (d.get("page") or d.get("repaginate")) and old and old.get("approx")
    )
    chosen = similar if approximate else filtered
    ids = [r[idkey] for r in chosen]
    key = (
        d.get("previous")
        if d.get("page") or d.get("repaginate")
        else token("query", dict(ids=ids, filter=f, q=q, scope=f["scope"], approx=approximate))
    )
    idx = max(0, int(d.get("page") or 0))
    note = ["采购计划明细" if pl else "采购台账", *f["terms"], *f["status"].values()]
    if f["mode"] == "price" and not approximate and not any(x.get("price") for x in chosen):
        note.append("缺少有效单价，无法比价")
    if not pl and f["mode"] == "contract" and any(r["contract"] and not r["file"] for r in chosen):
        note.append("附件为空表示系统未关联合同原件")
    if f["span"]:
        note.append(labels[f["date"]] + " " + " 至 ".join(f["span"]))
    if any(x in ["未到货", "未付款", "未结"] for x in f["status"].values()):
        note.append("含部分完成")
    if f["follow"]:
        note.insert(0, "在上次结果内")
    if not pl and not f["include_cancel"] and "phase" not in f["status"]:
        note.append("含归档，排除取消")
    report = {} if approximate else summarize(chosen, f, q)
    if report:
        # 旧版会话历史只保存固定长度的摘要。当前助手在 native.query 按完整分组分页。
        report["groups"] = report["groups"][:160]
        report["prices"] = report["prices"][:60]
    result = dict(
        key=key,
        scope=f["scope"],
        terms=note,
        agent=f.get("agent", "内网"),
        count=len(ids),
        ids=ids,
        similar=len(similar),
        approx=approximate,
        rows=chosen[idx * 12 : idx * 12 + 12],
        planCount=len(set(r["no"] for r in chosen if r["no"])),
        contracts=len(set(r.get("contract") for r in chosen if r.get("contract"))),
        **report,
    )
    if d.get("remember") is True and not (d.get("repaginate") or d.get("page")):
        from senyuan.chat_history import record

        record(d.get("thread"), result, q)
    return result

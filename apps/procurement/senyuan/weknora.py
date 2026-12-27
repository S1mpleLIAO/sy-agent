"""个人 OAuth 入口。只有内网连接器能提交 WeKnora 已核准的预览。"""
import hmac
import json
from pathlib import Path
import frappe
from .access import check
from .services import common as a
from .wk_review import _review, run
from .services.confirmation import prepare
from .services.plan_import import inspect_plan


def _special():
    r = frappe.request
    return r.path.rstrip("/") == "/api/v2/mcp" and r.headers.get("X-Sy-WK")


def early():
    if not _special():
        from .services.access import guard
        return guard()
    r = frappe.request
    body = r.get_json(silent=True) or {}
    params = body.get("params") or {}
    a.require(r.method == "POST" and not r.headers.get("X-Sy-Member") and not r.cookies.get("sid")
              and body.get("method") == "tools/call" and params.get("name") == "call_method"
              and params.get("arguments", {}).get("method") == "senyuan.weknora.invoke", "无效的工具调用")


def late():
    if not _special():
        return
    check()
    cfg = json.loads(Path(frappe.get_site_path("private", "wk-connector.json")).read_text())
    bearer = frappe.request.headers.get("Authorization", "")
    a.require(hmac.compare_digest(cfg["secret"], frappe.request.headers["X-Sy-WK"])
              and bearer.startswith("Bearer "), "连接器未认证")
    row = frappe.db.get_value("OAuth Bearer Token", {"access_token": bearer[7:]},
                              ["client", "user", "status", "scopes"], as_dict=True)
    a.require(row and row.client == cfg["client"] and row.user == frappe.session.user
              and row.status == "Active" and "mcp" in row.scopes.split(), "请重新授权采购工具")
    frappe.flags.sy_weknora = True


def _review_assignments(entries):
    """Only the local approval panel receives names. Keep them out of MCP responses."""
    from .services.assignment import directory

    buyers = directory()
    return [
        f'{no} 计划分工 · {category or "未分类"} · 负责人 {buyers.get(uid, "账号已停用") if uid else "待分配"}'
        for no, category, uid in entries
    ]


def _imports(data):
    from .services.assignment import resolve

    files, summary, exceptions, full = [], [], [], []
    for item in data["files"]:
        x = inspect_plan(dict(item, batch=True))
        selected = item.get("selection") or {}
        if not x.get("key") or x.get("pending"):
            return dict(blocked=True, file=item["filename"], sheets=x["sheets"], issue=x.get("issue") or
                        ("原件存在无法解析的行，请修正原件" if x.get("pending") else "请指定采购明细工作表"),
                        pending=x.get("pending", [])[:15])
        origin = a.text(selected.get("src") or x.get("src"))
        if not origin or not x.get("no") or not x.get("date") or x.get("warning"):
            return dict(blocked=True, file=item["filename"], sheets=x["sheets"], sheet=x["sheet"],
                        issue="请指定出处" if not origin else "编号或日期不完整或与文件名冲突，请复核原件")
        a.require(0 < len(origin) <= 80 and not any(ch in origin for ch in "<>\n\r"), "请核对出处")
        assignment = resolve({}, origin, x["no"])
        group = assignment["purchase_category"]
        files.append(dict(key=x["key"], no=x["no"], date=x["date"], src=origin,
                          purchaseCategory=group, buyer=assignment["purchaser"]))
        summary.append(f'{x["no"]} {x["date"]} {origin} · {group or "未分类"} 工作表《{x["sheet"]}》 {len(x["lines"])}行')
        for line in x["lines"]:
            full.append([x["no"],line["n"],line["name"],line["spec"],line["code"],line["qty"],line["due"],line["note"],"、".join(line["flags"])])
            if line["flags"] or data.get("show_all"):
                exceptions.append(dict(no=x["no"], **line))
    result = prepare(dict(kind="batch_import", files=files))
    if result["count"] != len(files):
        return dict(blocked=True, issues=[(r['no'],r['reason']) for r in result['rows'] if r['reason']])
    assignments = _review_assignments((f["no"], f["purchaseCategory"], f["buyer"]) for f in files)
    summary.append(f'异常或展开明细{len(exceptions)}行，疑似重复{len(result["warnings"])}项')
    return dict(_review("import",result,f"导入采购计划 {len(files)} 份，共 {len(full)} 行",
                        ["计划","序号","品名","规格","编码","数量","供货","备注","提示"],full,
                        summary+assignments+result["warnings"]),plans=summary,lines=exceptions[:50],line_count=len(full))


def _ledger(data):
    from .dialog import get_plan
    from .services.suppliers import recommend_suppliers
    batches, issues, new, notes, labels = [], [], set(), [], {}
    for spec in data["plans"]:
        plan = get_plan(spec["no"])
        lines = {str(l["n"]): l for l in plan["lines"] if float(l["remaining"]) > 0}
        nums = spec["numbers"]
        a.require(all(str(n) in lines for n in nums),"所选行无余量，请核对原序号")
        if plan.get("warning"):
            notes.append([plan["no"],plan["warning"]])
        if not nums:
            return dict(blocked=True, reason=plan["no"]+" 已全部分配")
        d = dict(no=plan["no"], rev=plan["rev"], numbers=nums, vendors={}, parts={}, links={},
                 acknowledged={}, reviews={}, confirmed=True, add_supplier=bool(spec.get("add_supplier")))
        choices = {str(p["n"]):p for p in spec.get("choices",[])}
        a.require(set(choices) <= {str(n) for n in nums}, "所选行与供应商行号不符")
        for info in recommend_suppliers(d):
            k = str(info["n"])
            l = lines[k]
            c = choices.get(k,{})
            labels[(plan["no"],k)]=[l["spec"],l["code"]]
            if c.get("extension"):
                notes.append([plan["no"],k,"扩展字段",c["extension"]])
            if c.get("reason"):
                notes.append([plan["no"],k,"数量说明",c["reason"]])
            part = d["parts"][k] = dict(rev=l["allocRev"])
            if info["flags"]:
                notes.append([plan["no"], k, [v["reason"] for v in info["flags"]]])
            if info["review"] and c.get("reviewed") is True:
                d["reviews"][k] = info["review"]
            if c.get("link"):
                pick = next((x for x in info["possible"] if x["id"] == c["link"] and not x["blocked"]),None)
                if pick:
                    d["links"][k] = dict(id=pick["id"], rev=pick["rev"], confirmed=True)
            else:
                if c.get("separate") is True:
                    d["acknowledged"][k] = sorted(x["id"] for x in info["possible"])
                rows = c.get("split") or []
                v = rows[0]["vendor"] if rows else c.get("vendor")
                if not v and info["bulkVendor"] and not info["possible"] and not info["review"]:
                    v, part["bulk"] = info["bulkVendor"], True
                if v:
                    d["vendors"][k] = v
                    if part.get("bulk"):
                        # Freeze adopted recommendations across supplier-only edits.
                        if k not in choices:
                            spec["choices"].append(dict(n=int(k),vendor=v))
                        else:
                            c["vendor"]=v
                    if rows:
                        part["rows"] = rows
                    if c.get("reason"):
                        part.update(reason=c["reason"], close=c.get("close") is True, over=c.get("over") is True)
                    part["extension"] = c.get("extension",{})
                    missing = {r["vendor"] for r in (rows or [dict(vendor=v)]) if not frappe.db.exists(a.SUP,r["vendor"])}
                    new.update(missing)
                    if missing and not d["add_supplier"]:
                        d["vendors"].pop(k)
            if ((k not in d["links"] and (k not in d["vendors"] or info["possible"] and k not in d["acknowledged"]))
                or info["review"] and k not in d["reviews"]):
                issues.append(dict(no=plan["no"], n=l["n"], name=l["name"], spec=l["spec"], code=l["code"],
                    remaining=l["remaining"], flags=info["flags"][:5], options=info["options"][:5], possible=info["possible"][:5]))
        batches.append(d)
    if issues:
        return dict(blocked=True, need_choices=issues[:30], count=len(issues), new_suppliers=sorted(new))
    result = prepare(dict(kind="generate",batches=batches))
    # prepare has checked the plan revisions and locked them for this transaction.
    records = frappe.get_list(a.PLAN, filters={"name": ["in", [b["no"] for b in batches]]},
                              fields=["name", "purchase_category", "purchaser"], limit_page_length=0)
    assignments = _review_assignments((p.name, p.purchase_category, p.purchaser) for p in records)
    summary = result["summary"]
    caption = f"生成或关联台账 共 {len(summary)} 项"
    if new:
        notes.insert(0, "新增供应商 "+ "、".join(sorted(new)))
    full=[row[:3]+labels[(row[0],str(row[1]))]+row[3:] for row in summary]
    return dict(_review("ledger",result,caption,["计划","序号","品名","规格","编码","操作","供应商或原因","数量"],
                        full,assignments+notes+result["warnings"]),details=summary[:50],total=len(summary),alerts=notes[:25])


@frappe.whitelist(methods=["POST"])
def invoke(action, data=None):
    """仅处理已授权的森远采购操作。"""
    a.require(_special() and frappe.flags.get("sy_weknora"), "请从个人采购工具进入")
    check()
    d = frappe.parse_json(data or {})
    if action == "who":
        return dict(email=frappe.db.get_value("User",frappe.session.user,"email").lower())
    if action == "query_procurement":
        from .native import query, fields
        return fields() if d.get("scope") == "fields" else query(d)
    return run(action,d,_imports,_ledger)

import re
from collections import Counter, defaultdict

import decisions as dec
import ding
import paper
import review as rv


def people(pages):
    out = []
    for page, p in enumerate(pages, 1):
        for i, name in enumerate(p["names"]):
            out.append(
                dict(
                    n=len(out) + 1,
                    page=page, source=p,
                    row=i + 1,
                    name=name,
                    dept=p["dept"],
                    a=p["a"][i],
                    b=p["b"][i],
                    zoom=p["zoom"][i],
                    proof=p.get("proof",{}),
                )
            )
    return out


def pair(people, records, rules):
    mapping = rules.get("mapping", {})
    used = set()
    result = {}
    for p in people:
        k = str(p["n"])
        if k in mapping:
            choices = [r for r in records if r["line"] == mapping[k]]
        else:
            choices = [r for r in records if p["name"] and p["name"] == r["name"]]
            if len(choices) > 1:
                choices = [r for r in choices if r["dept"] == p["dept"]]
            if sum(x["name"] == p["name"] and x["dept"] == p["dept"] for x in people) > 1:
                choices = []
        if len(choices) == 1:
            if id(choices[0]) in used:
                raise ValueError("同一钉钉行被重复使用，请核对人员")
            result[k] = choices[0]
            used.add(id(choices[0]))
    return result, [r for r in records if id(r) not in used]


def preview(ps, rs, rules):
    matches, rest = pair(ps, rs, rules)
    gaps = []
    different = False
    for p in ps:
        k = str(p["n"])
        r = matches.get(k)
        if not r:
            continue
        different |= r["dept"] != p["dept"]
        start = next((i + 1 for i, d in enumerate(r["days"]) if d["raw"]), 99)
        if start > 1 and k not in rules.get("activation", {}):
            gaps.append([p["n"], r["line"], start if start != 99 else "全月空白"])
    return dict(
        月份=rs[0]["month"],
        纸表人数=len(ps),
        钉钉人数=len(rs),
        姓名匹配=len(matches),
        未匹配纸表行=[p["n"] for p in ps if str(p["n"]) not in matches],
        未匹配钉钉文件和行=[[r["book"], r["line"]] for r in rest],
        部门名称不一致待确认=different and not rules.get("dept_ok", False),
        需确认启用日_纸行_钉行_首日=gaps,
        排班候选=[dict(纸表行=rows,日号=days) for _,rows,days in dec.shifts(ps,matches,rules)],
        说明="只问一次。按纸行和钉行确认，未答可先出待复核报告。",
    )


def update(old, args, ps, rs):
    opts = dict(old)
    n = len(ps)
    days = len(rs[0]["days"])
    for key, v in args.items():
        if key == "dept_ok" and type(v) == bool:
            opts[key] = v
            continue
        if not isinstance(v, str):
            raise ValueError("请按行号提供规则")
        values = [x.strip() for x in v.replace("，", ",").split(",") if x.strip()]
        if key == "normal_rows":
            for v in values:
                if not re.fullmatch(r"[1-9]\d*/[1-9]\d*",v):
                    raise ValueError("请提供纸表行号和日号")
                row,day=map(int,v.split("/"))
                if row>n or day>days:
                    raise ValueError("行号或日期越界")
            opts[key]=sorted(set(values))
        elif key in ("normal_days", "sign_once"):
            if key=="normal_days" and values and (len({p["dept"] for p in ps})>1 or len({r["dept"] for r in rs})>1):
                raise ValueError("跨部门须按行号和日期确认排班")
            vals = [int(x) for x in values]
            if not all(1 <= t <= (days if key == "normal_days" else n) for t in vals):
                raise ValueError("行号或日期越界")
            opts[key] = vals
        elif key in ("mapping", "activation", "corrections"):
            d = dict(old.get(key, {})) if values else {}
            for val in values:
                left, right = val.split("=")
                if not 1 <= int(left.split("/")[0]) <= n:
                    raise ValueError("纸表行号越界")
                if key == "corrections":
                    if (
                        not re.fullmatch(r"\d+/\d+", left)
                        or not 1 <= int(left.split("/")[1]) <= days
                        or not re.fullmatch(
                            r"A|R|X|T|H|G|B|_|[+]([0-9]{1,2}(\.\d+)?)|L(\d+(\.\d+)?)?", right
                        )
                    ):
                        raise ValueError("纸表更正格式不正确")
                    if right.startswith(("+", "L")) and len(right) > 1 and float(right[1:]) > 24:
                        raise ValueError("时长超出单日范围")
                    d[left] = right
                else:
                    if not left.isdigit():
                        raise ValueError("请核实纸表行号")
                    if key == "activation" and not 1 <= int(right) <= days:
                        raise ValueError("请核实启用日期")
                    if key == "mapping" and (
                        max(r["book"] for r in rs) > 1 or not any(r["line"] == int(right) for r in rs)
                    ):
                        raise ValueError("请单独上传一份报表再按钉钉行号对应")
                    d[str(int(left))] = int(right)
            opts[key] = d
        else:
            raise ValueError("未知规则")
    pair(ps, rs, opts)
    return opts


def mark(v):
    if v.startswith("+"):
        return "出勤 加班" + v[1:] + "h"
    if v.startswith("L"):
        return "事假" + (v[1:] + "h" if len(v) > 1 else "")
    return dict(A="出勤", R="休", X="旷工", T="串休", H="婚丧假", B="病假", G="公出", _="空白").get(v, v)


def report(path, ps, rs, rules):
    import io, base64
    from openpyxl.drawing.image import Image
    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Font, PatternFill
    from openpyxl.utils import get_column_letter as col

    wb = Workbook()
    wb.remove(wb.active)
    month = rs[0]["month"]

    def sheet(title, tip, headers, widths):
        s = wb.create_sheet(title)
        s.sheet_view.showGridLines = False
        s.freeze_panes = "C4"
        s.sheet_properties.pageSetUpPr.fitToPage = True
        s.page_setup.orientation = "landscape"
        s.page_setup.fitToWidth = 1
        s.page_setup.fitToHeight = 0
        s.print_title_rows = "1:3"
        s.sheet_properties.tabColor = "D77833" if title == "待复核" else "167C80"
        for j, w in enumerate(widths, 1):
            s.column_dimensions[col(j)].width = w
        for j, txt in enumerate([month + "   /   企业管理部     " + title + "      ·      待复核", tip], 1):
            s.merge_cells(start_row=j, start_column=1, end_row=j, end_column=len(widths))
            c = s.cell(j, 1, txt)
            c.font = Font(
                name="微软雅黑",
                bold=j == 1,
                size=15 if j == 1 else 10,
                color="FFFFFF" if j == 1 else "234764",
            )
            c.fill = PatternFill("solid", fgColor="153553" if j == 1 else "E2F0F5")
            c.alignment = Alignment(vertical="center", indent=1, wrap_text=True)
            s.row_dimensions[j].height = 34
        row(s, headers.split(), head=True)
        return s

    def row(s, vals, alert=False, head=False):
        i = s.max_row + 1
        s.row_dimensions[i].height = (
            30 if head else (62 if s.title in ("逐日核对", "月度对账", "考勤事项", "待复核") else 42)
        )
        for j, v in enumerate(vals, 1):
            c = s.cell(i, j, v)
            if isinstance(v, str):
                c.data_type = "s"
            c.font = Font(
                name="微软雅黑",
                size=10,
                color="FFFFFF" if head else "8C4313" if alert else "163650",
                bold=head or j == 1,
            )
            c.fill = PatternFill(
                "solid",
                fgColor="137779" if head else "FFF1DE" if alert else "F2F7FA" if i % 2 == 0 else "FFFFFF",
            )
            c.alignment = Alignment(
                vertical="center",
                horizontal="center" if not isinstance(v, str) or len(v) < 8 else "left",
                wrap_text=True,
            )

    home = sheet(
        "审核概览",
        "先核对人员及口径，再按待复核清单检查原件。结果为静态快照，修改后请重新生成。",
        "核对项目 结果 依据与处理建议",
        [26, 20, 85],
    )
    queue=rv.Queue(sheet)
    review=queue.ws
    stat = sheet(
        "个人统计",
        "个人待核项不含整组确认。时长按钉钉登记小时汇总，迟到和缺卡按次，日期为日号。请假时段、加班记录详见考勤事项。",
        "姓名 部门 出勤天数 事假时 病假时 丧假时 加班时 缺卡次 缺卡日 迟到＜10分 次数对应日 迟到≥10分 次数对应日 旷工标记 个人待核项",
        [14, 20, 13, 11, 11, 11, 11, 10, 16, 16, 17, 16, 17, 13, 15],
    )
    event = sheet(
        "考勤事项",
        "同一天可有多条事项。以钉钉登记值为依据，跨日、时段与登记值不符时需复核。",
        "姓名 日期 事项 开始或班次 结束 数值 单位 钉钉每日原文 文件和行",
        [14, 16, 21, 18, 18, 11, 10, 62, 14],
    )
    daily = sheet(
        "逐日核对",
        "Qwen4 Max 同一模型整表读取并分段复读。※ 表示原件疑点。纸表行是全批顺序，钉钉行按文件号和原始行号标注。",
        "姓名 日期 纸表行 整表读数 分段复读 核对用纸表 钉钉每日原文 核对依据 处理提示 钉钉行 等级 局部复读",
        [14, 16, 11, 22, 22, 22, 60, 18, 51, 12, 13, 22],
    )
    mon = sheet(
        "月度对账",
        "纸表按出勤勾统计天数，事假仅统计标记格数，不以小时推算天。部分月份或手写涂改需人工确认。",
        "姓名 项目 整表汇总 汇总栏复读 纸表日格小计 钉钉日格小计 钉钉月汇总 说明 局部复读",
        [15, 21, 15, 20, 19, 20, 18, 65, 18],
    )
    matches, extra = pair(ps, rs, rules)
    ct = Counter()
    problems=queue.problems
    levels=queue.levels
    daily_levels = Counter()
    proof_sheet=sheet("原格证据","蓝线之间为目标格。※ 代表存疑。无疑格时本页无图片。",
                     "纸表行 日期或项目 目标格 整表 分段 局部 等级 判断依据",[12,19,26,18,18,18,13,52])

    def evidence(p,key,desc,level,why):
        data=p.get("proof",{}).get(f'{p.get("row",0)-1}/{key}')
        if not data:
            return
        def original(t):
            return t[0]+("※" if t[1] else "")
        z=p.get("zoom",{}).get(key)
        row(proof_sheet,[p["n"],desc,None,original(p["a"][key]),original(p["b"][key]),
                         original(z) if z else "未读清",level,why],level in ("异常","待确认"))
        idx=proof_sheet.max_row
        proof_sheet.row_dimensions[idx].height=89
        image=Image(io.BytesIO(base64.b64decode(data)))
        image.width,image.height=155,106
        proof_sheet.add_image(image,"C"+str(idx))

    persons={p["n"]:p for p in ps}
    departments=defaultdict(list)
    for person in ps:
        record=matches.get(str(person["n"]))
        if record and not rules.get("dept_ok") and person["dept"]!=record["dept"]:
            departments[(person["dept"],record["dept"])].append(person["n"])
    for (left,right),numbers in departments.items():
        queue.add(left,month,"纸表和钉钉的两个部门名称指同一批人吗？",
                  "核对人员名单。相同则本批合并核对，不同请部门提供对应名单。",
                  left,right,rv.SCOPE,"、".join(map(str,numbers)),"核准部门对应",persons[numbers[0]],"dept")
    shifts=dec.shifts(ps,matches,rules)
    for dept,rows,days in shifts:
        first=persons[rows[0]]
        sample=[persons[x].get("row",x) for x in rows if persons[x].get("page")==first.get("page")][:5]
        queue.add(dept,"、".join(map(str,days))+"日",f"这{len(rows)}人是正常排班、调班还是休息日加班？",
                  "查部门排班表。正常出勤可整组确认，另有安排请注明人员和日期。有打卡不直接算加班。",
                  f"出勤勾，共{len(rows)*len(days)}人次。图示前{len(sample)}人、前{min(len(days),4)}天。",
                  "休息并打卡，未登记加班",rv.SCOPE,"、".join(map(str,rows)),"部门排班",first,("shifts",days[:4],sample))
    missing=defaultdict(list)
    for r in rs:
        if r["attendance"] is None or r["ot"] is None:
            missing[r["book"]].append(r["line"])
    for book,numbers in missing.items():
        queue.add("钉钉报表",month,"月度汇总缺失，能否补充完整报表？",
                  "请补导含月计的钉钉原表。先看逐日统计，未提供的合计不按零计算。","无对应纸格",
                  f"第{book}份，{len(numbers)}人缺月汇总或出勤天数。",rv.SCOPE,"—","月汇总缺失")
    daily_bad = summary_bad = 0
    for p in ps + [None] * len(extra):
        k = str(p["n"]) if p else ""
        r = matches.get(k) if p else extra.pop(0)
        name = r["name"] if r else p["name"] or "纸表第" + k + "行"
        src = f"{r['book']} / {r['line']}" if r else ""
        start = len(queue)
        if not p or not r:
            queue.add(name,month,"另一份表里是否有同一名员工？",
                      "按姓名、部门和员工编号核对。重名时先确认对应行，漏报请补表。",
                      f"纸表第{k}行" if p else "未匹配",f"文件和行号 {src}" if r else "未匹配",
                      rv.SCOPE,k,"人员未匹配",p,"name" if p else None)
        if p and r and p["name"] != name:
            queue.add(name,month,"两份表上的姓名不同，是否为同一人？","查员工编号和部门名单，确认后记录对应行。",
                      p["name"],name,rv.SCOPE,k,"核准姓名映射",p,"name")
        activation = rules.get("activation", {}).get(k, 1)
        once = p and p["n"] in rules.get("sign_once", [])
        leading=0
        if p and r and k not in rules.get("activation",{}) and not once:
            leading=next((j for j,d in enumerate(r["days"]) if d["raw"]),len(r["days"]))
            if leading:
                detail=(f"首条记录在{leading+1}日" if leading<len(r["days"]) else "全月无钉钉记录")
                selected=list(range(max(1,leading-4),leading+1))
                queue.add(name,f"1–{leading}日","从哪天开始要求打卡？之前是否只看纸表？",
                          "查入群或启用记录。启用前按纸表核对，不把首条打卡当入职日期。",
                          f"图示{selected[0]}至{leading}日",detail,rv.SCOPE,k,"核实打卡启用日",p,
                          ("period",selected,[p.get("row",1)]))
        hints=dec.month_hint(p,r,rules.get("corrections",{})) if p and r and activation==1 and not once and not leading else {}
        aligned=dec.shifted_days(p) if p and r else {}
        pc = Counter()
        dc = ding.totals(r) if r else Counter()
        ct.update(dc)
        dates = defaultdict(list)
        unclear = 0
        for i in range(1, len(rs[0]["days"]) + 1):
            dt = f"{month}-{i:02}"
            dk = str(i)
            note = []
            raw = ""
            ev = Counter()
            if r:
                d = r["days"][i - 1]
                raw = d["raw"]
                note.extend(d["issues"])
                for typ, v, t, u in d["events"]:
                    dates[typ].append(dk)
                    ev[typ] += v
                    row(
                        event,
                        [
                            name,
                            dt,
                            typ,
                            t,
                            u,
                            v,
                            "分钟" if typ.startswith("迟到") else "小时" if u else "次",
                            raw,
                            src,
                        ],
                    )
            a, b = ["", False], ["", False]
            v = ""
            manual = None
            explained=[]
            zoom=None
            grouped=False
            if p:
                a, b = p["a"][dk], p["b"][dk]
                manual = rules.get("corrections", {}).get(k + "/" + dk)
                zoom=p.get("zoom",{}).get(dk)
                v = manual or a[0]
                if paper.flagged(a, b):
                    daily_bad += 1
                    if not manual:
                        safe=r and i>=activation and not once and not note and raw
                        v=(dec.resolve(a,b,zoom,ev,hints.get(i)) if safe else None) or "?"
                        if (safe and dec.anchored(aligned.get(i),raw,ev)
                                and not ({a[0][:1],b[0][:1]}=={"+","L"})):
                            v=aligned[i]
                            explained.append("整行疑似错列，按日期格局部复读、分段和钉钉一致，建议抽查")
                        elif safe and dec.supported_tick(p,r,i,rules):
                            v="A"
                            explained.append("局部与另一视图出勤勾一致，双卡和月出勤天数支持")
                        if v=="?":
                            note.append("纸表读数待核")
                            unclear+=1
                            candidates=[x[0] for x in (a,b,zoom) if x and dec.valid(x[0])]
                            if any(t.startswith("L") for t in candidates) and any(t.startswith("+") for t in candidates):
                                note.append("加班与事假性质冲突")
                            if ev["事假"] and any(t.startswith("+") for t in candidates):
                                note.append("请假与加班读数冲突")
                            if (ev["加班"] and any(t.startswith("+") for t in candidates)
                                and not any(t.startswith("+") and float(t[1:])==ev["加班"] for t in candidates)):
                                note.append("加班时数不符")
                            if hints.get(i) and a[0]!=b[0]:
                                explained.append("月计候选 "+mark(hints[i])+"，仅供参考")
                        elif not explained and v!="A":
                            explained.append("局部时数与钉钉吻合"+("，加班月计唯一组合" if a[0]!=b[0] and v.startswith("+") else ""))
                    else:
                        explained.append("已按人工核实更正")
                if v == "A" or v.startswith("+"):
                    pc["出勤"] += 1
                if v.startswith("+"):
                    pc["加班"] += float(v[1:])
                if v.startswith("L"):
                    pc["事假"] += 1
            for label in ("缺卡","旷工","早退",dec.LATE):
                if ev[label]:
                    note.append(label)
            if ev["迟到＜10分钟"]:
                explained.append("迟到＜10分钟")
            if not r or not p:
                basis = "单方记录"
            elif i < activation:
                basis = "启用前看纸表"
                if raw:
                    note.append("启用前有钉钉记录")
            elif i<=leading:
                basis="启用日待确认"
                grouped=True
                explained.append("随启用日一起确认，保留纸表")
            elif once:
                basis = "出差每日签到"
                if "签到" not in raw and v not in ["R", "_"]:
                    note.append("需核对签到单")
            else:
                basis = "钉钉"
                if not raw:
                    note.append("钉钉为空，核实适用范围")
                if ev["休息并打卡"] and not ev["加班"]:
                    if dec.shift(p,r,i,rules):
                        grouped=not dec.approved(p,i,rules)
                        explained.append("随部门排班确认" if grouped else "已确认正常出勤")
                    else:
                        note.append("休息日打卡需单独核实")
                if raw and v != "?":
                    ot = float(v[1:]) if v.startswith("+") else 0
                    if abs(ot - ev["加班"]) > 0.001:
                        note.append("加班时数不符")
                    if (
                        v.startswith("L") != bool(ev["事假"])
                        or v.startswith("L")
                        and len(v) > 1
                        and float(v[1:]) != ev["事假"]
                        or (v == "B") != bool(ev["病假"])
                        or (v == "H") != bool(ev["丧假"] or ev["婚假"])
                    ):
                        note.append("假别或请假时数需核实")
                    if v in ("T", "G") or v == "L":
                        note.append("特殊标记或时长待核")
                    if (
                        v in ("R", "_")
                        and not (raw.startswith("休息") and not ev["休息并打卡"])
                        or v == "A"
                        and raw.startswith("休息")
                        and not ev["休息并打卡"]
                        or v == "X"
                        and not ev["旷工"]
                    ):
                        note.append("出勤标记不符")

            def show(t):
                return mark(t[0]) + ("※" if t[1] else "")

            coverage=dec.coverage(d) if r else []
            if coverage:
                explained.extend(coverage+["仅提示，保留登记时长"])
            level="待确认" if grouped else ("提示" if explained else "一致")
            if note or coverage:
                q,advice,left,right,kind=rv.daily_text(note,coverage,d if r else None,v,(a,b,zoom),mark,manual,p is not None)
                if note:
                    level="异常" if kind==rv.RED else "待确认"
                queue.add(name,dt,q,advice,left,right,kind,k,
                          "个人异常" if kind==rv.RED else "纸表辨认" if kind==rv.YELLOW else "个人口径",
                          p,dk if p else None)
            if not note and (not p or not r):
                level="待确认"
            daily_levels[level]+=1
            why="，".join(dict.fromkeys(note+explained)) or "—"
            if p and paper.flagged(a,b):
                evidence(p,dk,dt,level,why)
            row(
                daily,
                [
                    name,
                    dt,
                    k,
                    show(a),
                    show(b),
                    mark(v) + ("（更正）" if p and manual else ""),
                    raw,
                    basis,
                    why,
                    src,level,show(zoom) if zoom else "",
                ],
                bool(note),
            )

        small = "迟到＜10分钟"
        large = "迟到≥10分钟"
        if p and r:
            monthly=[]
            for j, typ, dval, summary in [
                (1, "加班", dc["加班"], r["ot"]),
                (2, "出勤", None, r["attendance"]),
                (3, "事假", None, None),
                (0, "迟到", dc[small] + dc[large], r["late"]),
                (0, "缺卡", dc["缺卡"], r["miss"]),
            ]:
                note = []
                x = y = pv = None
                zoom=None
                if j:
                    key="s"+str(j)
                    a,b=p["a"][key],p["b"][key]
                    x,y=a[0],b[0]
                    zoom=p.get("zoom",{}).get(key)
                    pv=pc[typ]
                    bad=paper.flagged(a,b)
                    picked=x
                    if bad:
                        summary_bad+=1
                        picked=None
                        if zoom and not zoom[1] and zoom[0] in (x,y) and not unclear:
                            z=zoom[0]
                            if (z=="_" and not pv and not summary or
                                re.fullmatch(r"\d+(?:\.\d+)?",z) and float(z)==pv and
                                (summary is None or float(z)==summary)):
                                picked=z
                        if picked is None:
                            note.append("汇总读数存疑")
                            if (summary is not None and not leading and activation==1 and x==y
                                and re.fullmatch(r"\d+(?:\.\d+)?",x) and float(x)!=summary):
                                note.append(f"疑似与钉钉月计不同（钉钉{summary:g}）")
                    if picked=="_":
                        if pv or summary:
                            note.append("纸表汇总未填")
                    elif picked is not None:
                        if not unclear and float(picked)!=pv:
                            note.append("日格与右栏不符")
                        if summary is not None and not leading and activation==1 and float(picked)!=summary:
                            note.append("纸表与钉钉月计不同")
                    if bad:
                        evidence(p,key,typ+"月计","待确认" if note else "提示","、".join(note) or "局部复读和日格小计吻合")
                if dval is not None and summary is not None and abs(dval-summary)>0.001:
                    note.append("钉钉日格与月计不符")
                if note:
                    monthly.append((typ,j,summary,list(note)))
                if summary is None and j!=3:
                    note.append("钉钉月计未提供")
                if j and unclear:
                    note.append(f"{unclear}个疑格未计入纸表小计")
                if leading and j:
                    note.append("启用日待确认，暂不比较整月总数")
                if activation>1 and j:
                    note.append(f"{activation}日起打卡，分段核对")
                if j and bad and picked is not None:
                    note.append("局部和小计吻合")
                row(
                    mon,
                    [
                        name,
                        typ + {1: "（时）", 2: "（天）", 3: "（格 / 天）", 0: "（次）"}[j],
                        x,
                        y,
                        pv,
                        dval,
                        summary,
                        "，".join(note) or "—", (zoom[0]+("※" if zoom[1] else "")) if zoom else "",
                    ],
                    bool(note),
                )
            if monthly:
                q,advice,left,right,kind,target=rv.monthly_text(monthly,p,r,dc,pc,unclear,leading or activation>1)
                queue.add(name,month,q,advice,left,right,kind,k,"月计核对",p,target)
        if r:
            row(
                stat,
                [
                    name,
                    r["dept"],
                    r["attendance"] if r["attendance"] is not None else "未提供",
                    dc["事假"],
                    dc["病假"],
                    dc["丧假"],
                    dc["加班"],
                    dc["缺卡"],
                    "、".join(dates["缺卡"]),
                    dc[small],
                    "、".join(dates[small]),
                    dc[large],
                    "、".join(dates[large]),
                    dc["旷工"],
                    len(queue) - start,
                ],
            )
    queue.draw(row)
    count=len(queue)
    risks=len(queue.pending)-count
    row(home,["需人工确认",count,"打开「待复核」按 C 列问题核实。参照 D 列建议，在绿色区域选择处理方式并填依据和复核人。"],True)
    for label,desc in [(rv.RED,"先查缺卡、迟到、假条和时长差异，钉钉标记须人工核实。"),
                       (rv.SCOPE,"核对部门、排班、人员、报表覆盖和打卡启用范围。"),
                       (rv.YELLOW,"看同一行的纸表原图。读不清请部门补拍，不凭数字猜假别。")]:
        row(home,[label,levels[label],desc])
    row(home,[rv.BLUE,risks,"仅时段与打卡边界不同，无需填表。与其他问题同日的提示跟随该行，不另计。"])
    row(home,["查看全部依据","取消隐藏","右击工作表标签，取消隐藏「逐日核对」「月度对账」「原格证据」。"])
    row(
        home,
        [
            "人员覆盖",
            f"{len(matches)} 人匹配",
            f"纸表 {len(ps)} 人，钉钉 {len(rs)} 人。"
            + ("已按本批部门对应关系核对。" if rules.get("dept_ok") else ("部门差异需核实。" if departments else "部门名称一致。")),
        ],
    )
    for num, day in rules.get("activation", {}).items():
        row(home, ["打卡启用日", f"纸表第{num}行", f"{day}日起核钉钉，此前仅核纸表。"])
    row(
        home,
        [
            "纸表双读疑格",
            daily_bad + summary_bad,
            f"每日 {daily_bad} 格，月计 {summary_bad} 格。疑格保留原值，不用钉钉反推手写内容。",
        ],
    )
    row(home, ["钉钉加班", ct["加班"], "小时，含休息日加班。空白单元格不推断为缺卡。"])
    for typ in ("事假", "病假", "丧假"):
        row(home, [typ, ct[typ], "小时，按登记值。常规时段为周一至周六 08:00–17:00，疑点另列。"])
    for typ in ("缺卡", small, large, "旷工"):
        row(home, [typ, ct[typ], "次，日期和原文见考勤事项。"])
    row(home, ["复核清单", count, "同人同日合并，同人月计合并。相同部门和人员范围的排班集中确认。以下按任务分类。"], True)
    for t, n in problems.most_common():
        row(home, [t, n, "条"])
    row(
        home,
        ["审核状态", "待复核", "管理部劳资专员签字 __________________      日期 ________________"],
        True,
    )
    for s in wb.worksheets[1:]:
        s.auto_filter.ref = f"A3:{col(s.max_column)}{s.max_row}"
    for cells in daily.iter_rows(min_row=4):
        level=cells[10].value
        tone={"提示":"DCECFB","一致":"E0F4EA","异常":"FFD8D4","待确认":"FFF0C8"}[level]
        cells[10].fill=PatternFill("solid",fgColor=tone)
        if level in ("提示","一致"):
            dim=daily.row_dimensions[cells[0].row]
            dim.hidden=True
            dim.outlineLevel=1
    for ws in (daily,mon,proof_sheet):
        ws.sheet_state="hidden"
    wb.move_sheet(stat,offset=-1)
    wb.active=review
    wb.save(path)
    return dict(
        月份=month,
        纸表人数=len(ps),
        钉钉人数=len(rs),
        匹配人数=len(matches),
        每日双读疑格=daily_bad,
        月计双读疑格=summary_bad,
        钉钉登记小时={k: ct[k] for k in ("加班", "事假", "病假", "丧假")},
        钉钉标记次数={k: ct[k] for k in ("缺卡", small, large, "旷工")},
        复核项数=count,风险提示数=risks,
        工作表=wb.sheetnames,
        任务分级=dict(levels),
        逐日分级=dict(daily_levels),
        合并排班任务=len(shifts),
        排班涉及人次=sum(len(rows)*len(days) for _,rows,days in shifts),
        加班边界差异=[dict(行=p["n"],日=i,提示=dec.coverage(d))
                     for p in ps for i,d in enumerate(matches.get(str(p["n"]),{}).get("days",[]),1)
                     if dec.coverage(d)][:30],
        重点复核=[dict(行=vals[11],日期=vals[1],原因=vals[2]) for vals,_,_,_ in queue.pending if vals[7]==rv.RED][:20],
        待核原因=dict(problems),
        已采用规则=rules,
        状态="待管理部劳资专员复核，不能直接结算",
    )

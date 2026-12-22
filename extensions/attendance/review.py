"""Plain-language decisions and local photo excerpts for the HR review queue."""
import base64
import io
import math
import re
import unicodedata
from collections import Counter
from datetime import datetime

from PIL import Image
from openpyxl.drawing.image import Image as ExcelImage
from openpyxl.drawing.spreadsheet_drawing import AnchorMarker, TwoCellAnchor
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.worksheet.datavalidation import DataValidation
from openpyxl.utils.units import pixels_to_EMU as emu

import decisions as dec
import paper

RED, YELLOW, BLUE = "业务冲突", "识别不清", "风险提示"
SCOPE = "口径确认"
COLORS = {RED: ("FFE3E0","9E3027"), YELLOW: ("FFF1C8","88540A"),
          SCOPE: ("EDE7FF","5E4399"), BLUE: ("E0F1FF","19588D")}


def excerpt(p, target, grids):
    if not p or not target:
        return
    if isinstance(target, str) and target.isdigit():
        raw = p.get("proof", {}).get(f'{p.get("row",0)-1}/{target}')
        if raw:
            return Image.open(io.BytesIO(base64.b64decode(raw))).convert("RGB")
    page = p.get("source")
    if not page or not page.get("photo_path"):
        return
    if p["page"] not in grids:
        grids[p["page"]] = paper.local_grid(page)
    grid, xs, ys = grids[p["page"]]
    i = p["row"] + 2
    if target == "dept":
        # Exclude the unused part of the merged department header.
        header = grid.crop((0, 0, int(grid.width*.55), ys[1]+1))
        gray = header.convert("L")
        mid = gray.crop((0,gray.height//5,gray.width,gray.height*4//5))
        box = mid.point(lambda v: 255 if v < 150 else 0).getbbox()
        return header.crop((0,0,min(header.width,box[2]+12),header.height)) if box else header
    if target == "name":
        return grid.crop((0, ys[i], xs[2]+1, ys[i+1]+1))
    if isinstance(target, str):
        j = int(target)+2
        return paper.tile_image(grid,xs[j],xs[j+1],ys[i],ys[i+1])
    # Stack real printed headers above matching cells, including non-contiguous dates.
    kind, keys, rows = target
    cols = ([page["summary_columns"][j-1] for j in keys] if kind == "month"
            else [j+2 for j in keys])
    if not cols:
        return
    if kind == "shifts":
        cols = [0] + cols
    bands = [(ys[1],ys[3] if kind=="month" else ys[2])]
    bands.extend((ys[j+2],ys[j+3]) for j in rows)
    out = Image.new("RGB",(sum(xs[j+1]-xs[j] for j in cols)+1,
                           sum(b-a for a,b in bands)+1),"white")
    top = 0
    for lo, hi in bands:
        left = 0
        for j in cols:
            out.paste(grid.crop((xs[j],lo,xs[j+1]+1,hi+1)), (left,top))
            left += xs[j+1]-xs[j]
        top += hi-lo
    return out


def readings(items, mark):
    values = []
    for item in items:
        if item:
            value = item[0]
            if value=="?" or re.fullmatch(r"[a-zA-Z]+",value) and not dec.valid(value):
                label = "看不清"
            else:
                label = mark(value).replace("出勤 加班","加班").replace("h","小时")
            if label not in values:
                values.append(label)
    return "、".join(values)


def daily_text(notes, coverage, day, v, candidates, mark, manual, have_paper):
    """Separate observed clock issues from uncertainty about handwriting."""
    raw = day["raw"] if day else ""
    events = day["events"] if day else []
    questions, actions = [], []
    def add(q,a):
        if q not in questions:
            questions.append(q)
        if a not in actions:
            actions.append(a)
    codes = [c[0] for c in candidates if c and dec.valid(c[0])]
    unclear = "纸表读数待核" in notes
    ot = sum(h for k,h,*_ in events if k=="加班")
    if not have_paper:
        paper_text = "未匹配纸表"
    elif unclear:
        paper_text = "待辨认\n"+readings(candidates,mark)
    else:
        paper_text = ("已更正为" if manual else "") + readings([[v,False]],mark)
    desc = raw or "无当日记录"
    if desc:
        desc = re.sub(r"(事假|病假|丧假|加班|婚假|年假|调休)(\d\d-\d\d) (\d\d:\d\d)(?:到|至)\2 (\d\d:\d\d) ([\d.]+)小时",
                      r"\1 \5小时\n\3–\4",desc)
        desc = desc.replace("休息并打卡,","休息并打卡\n").replace("正常,","正常\n")
        desc = re.sub(r"\(([-\d:]+),([-\d:]+)\)", r"打卡 \1、\2",desc).replace("(-)","无打卡时间")
    if "旷工" in notes:
        add("钉钉标了旷工，当天有已批准的请假吗？","先查请假单和补卡记录。保留钉钉标记，由劳资专员认定。")
    if "缺卡" in notes:
        which = "、".join((t or "")+"缺卡" for k,h,t,u in events if k=="缺卡")
        add(f"{which}，有没有补卡或外出审批？","查补卡、外出和请假记录。纸表出勤勾不能代替打卡。")
    if dec.LATE in notes:
        mins = "、".join(f"{h:g}" for k,h,*_ in events if k==dec.LATE)
        add(f"迟到{mins}分钟，是否有调班、请假或补签？","核对当天班次和审批。没有变更依据时保留钉钉迟到记录。")
    if "早退" in notes:
        add("早退时段是否有准假记录？","对照下班时间和请假单，保留钉钉记录。")
    for k,h,t,u in events:
        if k!="加班" and u and t[:5]==u[:5] and "登记时数大于实际时段" in notes:
            mins = int((datetime.strptime(u[6:],"%H:%M")-datetime.strptime(t[6:],"%H:%M")).total_seconds()/60)
            if mins < h*60:
                add(f"{k}登记时数为{h:g}小时，{t[6:]}至{u[6:]}相隔{mins}分钟。请假单批了多久？",
                    "查请假审批单和计时规则。先保留登记时长，不自行取整。")
    if unclear:
        kinds = {c[:1] for c in codes}
        if "+" in kinds and ("L" in kinds or "事假" in raw):
            add("原格是加班、请假还是涂改？写了几小时？","核对正负号、倒三角和审批单，不能只凭负号认定事假。")
        elif "L" in kinds or any(c and c[0].startswith("-") for c in candidates):
            leave = sum(h for k,h,*_ in events if k=="事假")
            if leave:
                add(f"纸表倒三角和数字是否表示事假{leave:g}小时？",
                    f"对照假条。确认后按钉钉事假{leave:g}小时记录，只见负号请部门说明。")
            else:
                add("原格是请假、扣时还是其他标记？","核对倒三角、数字和假条，记录假别及小时数。")
        elif ot or "+" in kinds:
            q = f"纸表最后写的是加班{ot:g}小时吗？" if ot else "原格有加班吗？请确认小时数。"
            add(q, (f"对照涂改处和加班单，暂按钉钉{ot:g}小时核对。" if ot else
                    "查原件和加班单。有疑问请部门补充，暂不增加时长。"))
        else:
            add("当天纸表最终标记是什么？","看原格中的勾、休或涂改。仍不清楚请部门补拍。")
    if "加班时数不符" in notes and not unclear:
        add(f"两边加班时长不同，钉钉{ot:g}小时是否有审批依据？","核对加班单。按钉钉登记核算差额，请部门核准纸表。")
    if "假别或请假时数需核实" in notes and "旷工" not in notes:
        add("请假类别、起止时间和小时数是否与假条一致？","对照假条与钉钉审批，确认假别和时长后记录。")
    for key,q,a in [
        ("特殊标记或时长待核","是串休、公出还是请假？时长多少？","查排班或审批单，写明类别及起止时间。"),
        ("出勤标记不符","当天应当出勤还是休息？","查排班表和调休记录，保留打卡原文。"),
        ("启用前有钉钉记录","打卡启用日是否正确？","查入群记录与考勤适用日期，分段核对。"),
        ("需核对签到单","出差当天有签到吗？","核实出差名单和签到单，按确认的签到规则核对。"),
        ("钉钉为空，核实适用范围","当天是否需要打卡？","核实排班、出差及启用日期，空白不直接记缺卡。"),
        ("休息日打卡需单独核实","休息日打卡是调班还是加班？","查排班和加班单，不能仅凭打卡增加加班时长。"),
        ("跨日或超出常规时段，请核准计时","请假跨日或超出班次，实际计几小时？","按班次与审批单分日核对，避免重复计时。"),
        ("钉钉标记需人工解释","钉钉这项标记表示什么？","查原始考勤详情，记录适用规则。"),
    ]:
        if key in notes:
            add(q,a)
    for item in notes:
        if "时段缺失或格式异常" in item:
            add(item+"，实际时段是什么？","查钉钉审批原文，补齐开始、结束和时长。")
    if coverage:
        desc += "\n提示：加班"+"、".join(coverage)
    if not notes and coverage:
        return "仅提示，登记加班"+"、".join(coverage)+"。","无需填写。保留登记时长，不按打卡差额扣减。",paper_text,desc,BLUE
    kind = RED if any(s in notes for s in ("缺卡","旷工","早退",dec.LATE,"登记时数大于实际时段")) else (
        YELLOW if unclear else RED if any("不符" in s or "假别" in s for s in notes) else SCOPE)
    return ("\n".join(questions) or "请核对当天记录与审批是否一致？",
            "\n".join(actions) or "查当日考勤详情与审批记录。",paper_text,desc,kind)


def monthly_text(monthly,p,r,dc,pc,unclear,partial):
    fields, paper_values, ding_values, questions, actions = [], [], [], [], []
    conflict = False
    for typ,j,summary,issues in monthly:
        unit = {1:"小时",2:"天",3:"天",0:"次"}[j]
        if j:
            fields.append(j)
            key = "s"+str(j)
            items = [p["a"][key],p["b"][key],p.get("zoom",{}).get(key)]
            vals = readings(items,lambda v: "空白" if v=="_" else v+unit if j!=3 and re.fullmatch(r"[0-9.]+",v) else v)
            paper_values.append(typ+"栏 "+("待辨认 " if "汇总读数存疑" in issues else "")+vals)
            if "日格与右栏不符" in issues:
                paper_values.append(f"逐日合计 {pc[typ]:g}"+("格" if j==3 else unit))
                questions.append(f"{typ}逐日合计和右栏不同，哪天需更正？")
                conflict = True
            elif "纸表与钉钉月计不同" in issues:
                questions.append(f"{typ}月计两边不同，哪天有差异？")
                conflict = True
            else:
                questions.append(f"右栏{typ}最终写了多少{unit}？" if j!=3 else "事假栏写了几天、几小时？")
            if j==3:
                ding_values.append(f"逐日事假 {dc[typ]:g}小时")
                actions.append("查假条，天和小时分开记。")
            elif summary is not None:
                ding_values.append(f"{typ}月计 {summary:g}{unit}")
            elif j==1:
                ding_values.append(f"逐日加班 {dc[typ]:g}小时")
            else:
                ding_values.append("出勤月计未提供")
        if "钉钉日格与月计不符" in issues:
            daily = dc["迟到＜10分钟"]+dc[dec.LATE] if typ=="迟到" else dc[typ]
            questions.append(f"钉钉{typ}日计和月计不一致，是否有补录？")
            ding_values.append(f"{typ}逐日共{daily:g}{unit}，月计{summary:g}{unit}")
            conflict = True
            actions.append("查钉钉月报与补录记录。")
    if fields:
        actions.insert(0,"先核右栏涂改和每日疑格，再合计。" if unclear else "对照右栏与逐日记录，写明最终数值。")
        if partial:
            actions.append("按打卡启用日分段，勿直接比较整月。")
    return ("\n".join(questions),"".join(dict.fromkeys(actions)),
            "\n".join(paper_values) or "仅钉钉内部对账","\n".join(ding_values),
            RED if conflict else YELLOW, ("month",fields,[p.get("row",1)]) if fields else None)


def lines(value,width):
    return sum(max(1,math.ceil(sum(2 if unicodedata.east_asian_width(ch) in "WFA" else 1
                                   for ch in line)/(width-3))) for line in str(value).split("\n"))


class Queue:
    def __init__(self,sheet):
        self.widths = [15,16,33,37,24,22,32,15,23,25,13,17]
        self.ws = sheet("待复核","先看 C 列问题和 D 列建议，蓝线之间是目标格。请在 I 至 K 列填处理方式、结果和复核人。蓝色提示无需填写。",
                        "姓名或部门 日期或范围 到底要复核啥 智能体建议怎么处理 纸表原图 纸表记录 钉钉记录 分类 人工确认 核实结果或依据 复核人 纸表行号",
                        self.widths)
        self.ws.sheet_view.zoomScale = 90
        self.ws.page_setup.paperSize = self.ws.PAPERSIZE_A3
        self.pending = []
        self.levels = Counter()
        self.problems = Counter()

    def add(self,name,when,question,advice,left,right,kind,number,reason,person=None,target=None):
        self.pending.append(([name,when,question,advice,None,left,right,kind,None,None,None,number],person,target,reason))
        if kind != BLUE:
            self.levels[kind] += 1
            self.problems[reason] += 1

    def __len__(self):
        return sum(self.levels.values())

    def draw(self,write):
        s = self.ws
        grids = {}
        priority = [RED,SCOPE,YELLOW,BLUE]
        self.pending.sort(key=lambda item:priority.index(item[0][7]))
        for vals,p,target,reason in self.pending:
            pic = excerpt(p,target,grids)
            kind = vals[7]
            if pic is None:
                vals[4] = "仅钉钉记录" if not target else "请查看纸表原件"
            write(s,vals)
            idx = s.max_row
            height = max(86, 16*max(lines(t,w) for t,w in zip(vals,self.widths))+14)
            if pic is not None:
                scale = min(146/pic.width,204/pic.height)
                w,h = round(pic.width*scale),round(pic.height*scale)
                height = max(height, (h+16)*.75)
            height = min(400,height)
            s.row_dimensions[idx].height = height
            if pic is not None:
                buf=io.BytesIO()
                pic.save(buf,"PNG")
                image=ExcelImage(buf)
                x,y = (164-w)//2,round((height/.75-h)/2)
                def anchor(dx,dy):
                    return AnchorMarker(col=4,row=idx-1,colOff=emu(dx),rowOff=emu(dy))
                image.anchor = TwoCellAnchor(editAs="twoCell",_from=anchor(x,y),to=anchor(x+w,y+h))
                s.add_image(image)
            fill,ink = COLORS[kind]
            for j,cell in enumerate(s[idx],1):
                if j in (3,8):
                    cell.fill=PatternFill("solid",fgColor=fill)
                    cell.font=Font(name="微软雅黑",size=10,color=ink,bold=True)
                if 9<=j<=11 and kind!=BLUE:
                    cell.fill=PatternFill("solid",fgColor="E7F5EF" if (idx+j)%2 else "D9F0E7")
                    cell.font=Font(name="微软雅黑",size=10,color="154F99")
                if j in (3,4,6,7,10):
                    cell.alignment=Alignment(horizontal="left",vertical="center",wrap_text=True,indent=1)
        if len(self):
            validation=DataValidation(type="list",formula1='"采纳智能体建议,以钉钉为准,以纸表为准,退回部门核实,其他处理"',
                                      allow_blank=True,showErrorMessage=True,error="请从下拉菜单选择，补充说明写在核实结果列。")
            s.add_data_validation(validation)
            validation.add(f"I4:I{3+len(self)}")
        s["A1"]=f"{s['A1'].value[:7]}    /    考勤待复核     ·     需确认 {len(self)} 项     ·     风险提示 {len(self.pending)-len(self)} 项"

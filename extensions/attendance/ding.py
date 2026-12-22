"""DingTalk monthly sheet, exact source values in local memory only."""

import calendar
import re
import zipfile
from collections import Counter
from datetime import date, datetime

from openpyxl import load_workbook

period = re.compile(
    r"(事假|病假|丧假|加班|婚假|年假|调休)\s*(\d\d-\d\d \d\d:\d\d)\s*(?:到|至)\s*(\d\d-\d\d \d\d:\d\d)\s*(\d+(?:\.\d+)?)\s*小时"
)


def day(raw, dt):
    s = str(raw or "").strip()
    events = []
    issues = []

    def event(k, h=0, t="", u=""):
        events.append([k, h, t, u])

    for k, t, u, h in period.findall(s):
        event(k, float(h), t, u)
        if k != "加班":
            if t[:5] != u[:5] or dt.weekday() == 6 or t[6:] < "08:00" or u[6:] > "17:00":
                issues.append("跨日或超出常规时段，请核准计时")
            elif (
                datetime.strptime(u[6:], "%H:%M") - datetime.strptime(t[6:], "%H:%M")
            ).total_seconds() < float(h) * 3600:
                issues.append("登记时数大于实际时段")
    for k in re.findall(r"(上班|下班)?缺卡", s):
        event("缺卡", 1, k)
    for v in re.findall(r"迟到\s*(\d+)\s*分钟", s):
        event("迟到＜10分钟" if int(v) < 10 else "迟到≥10分钟", int(v))
    for k in ["旷工", "早退", "休息并打卡", "出差", "外出", "补卡"]:
        if k in s:
            event(k, 1)
    if "签到" in s:
        event("签到", 1)
    if not events and s and not s.startswith(("正常", "休息")):
        issues.append("钉钉标记需人工解释")
    for kind in ("事假", "病假", "丧假", "加班"):
        if kind in s and not any(e[0] == kind for e in events):
            issues.append(kind + "时段缺失或格式异常")
    return dict(raw=s, events=events, issues=issues)


def parse(path):
    with zipfile.ZipFile(path) as z:
        if len(z.infolist()) > 1500 or sum(x.file_size for x in z.infolist()) > 64000000:
            raise ValueError("请分批导出钉钉月报")
    b = load_workbook(path, read_only=True, data_only=True, keep_links=False)
    try:
        if "月度汇总" not in b:
            raise ValueError("缺少月度汇总工作表")
        sheet = b["月度汇总"]
        if (sheet.max_row or 0) > 5000 or (sheet.max_column or 0) > 250:
            raise ValueError("钉钉文件规模超限")
        rows = iter(sheet.values)
        first = str(next(rows)[0])
        m = re.search(r"(20\d\d-\d\d)-01\s*至\s*(20\d\d-\d\d)-(\d+)", first)
        if not m or m[1] != m[2]:
            raise ValueError("需要单月钉钉月度汇总")
        month = m[1]
        y, mm = map(int, month.split("-"))
        count = calendar.monthrange(y, mm)[1]
        if int(m[3]) != count:
            raise ValueError("请提供整月钉钉报表")
        next(rows)
        head = list(next(rows))
        sub = next(rows)
        required = [
            "考勤结果",
            "姓名",
            "部门",
            "出勤天数",
            "加班总时长",
            "上班缺卡次数",
            "下班缺卡次数",
            "迟到次数",
        ]
        if not all(x in head for x in required):
            raise ValueError("请使用含每日结果及汇总的钉钉原始报表")
        start = head.index("考勤结果")
        dates = [date(y, mm, i + 1) for i in range(count)]
        if any(
            str(sub[start + i]) not in [str(i + 1), "一二三四五六日"[d.weekday()]]
            for i, d in enumerate(dates)
        ):
            raise ValueError("未能对齐日期表头")
        result = []
        for line, r in enumerate(rows, 5):
            get = lambda k: r[head.index(k)]
            if not get("姓名"):
                continue
            no_month = all(get(k) in (None, "") for k in (
                "出勤天数", "加班总时长", "迟到次数", "严重迟到次数", "旷工迟到次数",
                "上班缺卡次数", "下班缺卡次数") if k in head)
            total = lambda k: float(get(k) or 0)
            result.append(
                dict(
                    name=str(get("姓名")).strip(),
                    dept=str(get("部门") or "").split("-")[-1].strip(),
                    line=line,
                    month=month,
                    days=[day(r[start + i], dt) for i, dt in enumerate(dates)],
                    attendance=total("出勤天数") if get("出勤天数") not in (None,"") else None,
                    ot=None if no_month else total("加班总时长"),
                    late=None if no_month else sum(total(k) for k in ["迟到次数", "严重迟到次数", "旷工迟到次数"] if k in head),
                    miss=None if no_month else total("上班缺卡次数") + total("下班缺卡次数"),
                )
            )
        if not result:
            raise ValueError("钉钉报表没有人员")
        return result
    finally:
        b.close()


def totals(r):
    c = Counter()
    for d in r["days"]:
        for k, v, t, u in d["events"]:
            c[k] += 1 if k.startswith("迟到") else v
    return c

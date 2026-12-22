"""Evidence rules independent of the chat model. Never infer leave from a lone minus sign."""
import re
from decimal import Decimal
from collections import defaultdict
from itertools import product
from math import prod

import paper

NUMBER=r"\d{1,2}(?:\.\d+)?"
LATE="迟到≥10分钟"


def valid(v):
    return bool(re.fullmatch(r"(?:A|R|_|B|G|X|T|H|L)",v) or
                re.fullmatch(r"[+L]"+NUMBER,v) and 0<float(v[1:])<=24)


def unique_hours(choices, target):
    if prod(map(len,choices))>4096 or any(not valid(v) for c in choices for v in c):
        return None
    match=None
    for seq in product(*choices):
        if sum(Decimal(v[1:]) for v in seq if v.startswith("+"))==Decimal(str(target)):
            if match is not None:
                return None
            match=list(seq)
    return match


def month_hint(p,r,corrections):
    a,b=p["a"],p["b"]
    if paper.flagged(a["s1"],b["s1"]) or a["s1"][0] in ("_","?"):
        return {}
    target=a["s1"][0]
    if float(target)!=r["ot"]:
        return {}
    choices=[]
    for i in range(1,len(r["days"])+1):
        key=str(i)
        override=corrections.get(str(p["n"])+"/"+key)
        choices.append([override] if override else list(dict.fromkeys([a[key][0],b[key][0]])))
    result=unique_hours(choices,target)
    return dict(enumerate(result,1)) if result else {}


def resolve(a,b,zoom,events,hint):
    """A possible downgrade requires positive local evidence and matching registered time."""
    if not zoom or zoom[1]:
        return
    if (a[0]==b[0] and re.fullmatch(r"L"+NUMBER,a[0]) and zoom[0]=="-"+a[0][1:]):
        # Both wider views found a triangle. The crop corroborates only the deduction.
        zoom=[a[0],False]
    v=zoom[0]
    if not valid(v) or v[0] not in ("+","L") or len(v)<2:
        return
    kind="加班" if v.startswith("+") else "事假"
    if events.get(kind)!=float(v[1:]) or any(
        n and key not in {kind,"休息并打卡"} for key,n in events.items()
    ):
        return
    x,y=a[0],b[0]
    if x==y==v:
        return v
    if v not in (x,y):
        return
    other=y if x==v else x
    # A marked triangle in two independent crops corroborates a shorthand minus.
    if v.startswith("L") and other=="-"+v[1:]:
        return v
    if v.startswith("+") and other.startswith("+") and hint==v:
        return v


def supported_tick(p,r,i,rules):
    """Only rescue a missed check when two views, clock pair and full-month count agree."""
    k=str(p["n"])
    if rules.get("activation",{}).get(k,1)!=1 or p["n"] in rules.get("sign_once",[]):
        return False
    a,b=p["a"],p["b"]
    key=str(i)
    if {a[key][0],b[key][0]}!={"_","A"} or p.get("zoom",{}).get(key)!=["A",False]:
        return False
    if r["attendance"] is None or paper.flagged(a["s2"],b["s2"]) or a["s2"][0]!=str(int(r["attendance"])) or int(r["attendance"])!=r["attendance"]:
        return False
    d=r["days"][i-1]
    if not re.fullmatch(r"(正常|休息并打卡)\s*\(\d{2}:\d{2},\d{2}:\d{2}\)",d["raw"]):
        return False
    maximum=0
    for day in range(1,len(r["days"])+1):
        t=str(day)
        correction=rules.get("corrections",{}).get(f"{k}/{day}")
        candidates=[correction] if correction else [a[t][0],b[t][0]]
        if any(not valid(x) for x in candidates):
            return False
        maximum+=any(x=="A" or x.startswith("+") for x in candidates)
    return maximum==r["attendance"]


def coverage(d):
    """Compare stated intervals to punch boundaries. No inference about payable time."""
    stamps=re.search(r"\((\d\d:\d\d),(\d\d:\d\d)\)",d["raw"])
    if not stamps:
        return []
    def minute(t):
        return int(t[:2])*60+int(t[3:])
    result=[]
    for typ,_,t,u in d["events"]:
        if typ!="加班" or t[:5]!=u[:5]:
            continue
        early=minute(stamps[1])-minute(t[6:])
        late=minute(u[6:])-minute(stamps[2])
        if early>0:
            result.append(f"开始早于打卡{early}分钟")
        if late>0:
            result.append(f"结束晚于打卡{late}分钟")
    return result


def shift(p,r,i,rules):
    k=str(p["n"])
    if i<rules.get("activation",{}).get(k,1) or p["n"] in rules.get("sign_once",[]):
        return False
    d=r["days"][i-1]
    pair=[p[x][str(i)] for x in ("a","b")]
    if d["issues"] or (any(a!=["A",False] for a in pair) and not supported_tick(p,r,i,rules)):
        return False
    if rules.get("corrections",{}).get(f"{k}/{i}","A")!="A":
        return False
    return (set(e[0] for e in d["events"])=={"休息并打卡"} and
            bool(re.search(r"\(\d{2}:\d{2},\d{2}:\d{2}\)",d["raw"])))


def approved(p,i,rules):
    return i in rules.get("normal_days",[]) or f'{p["n"]}/{i}' in rules.get("normal_rows",[])


def shifts(ps,matches,rules):
    by_day=defaultdict(list)
    for p in ps:
        r=matches.get(str(p["n"]))
        if not r:
            continue
        for i in range(1,len(r["days"])+1):
            if shift(p,r,i,rules) and not approved(p,i,rules):
                by_day[(p["dept"],r["dept"],i)].append(p["n"])
    groups=defaultdict(list)
    for (dept,org,i),rows in by_day.items():
        groups[(dept,org,tuple(rows))].append(i)
    return [(dept,rows,sorted(days)) for (dept,org,rows),days in groups.items()]



def shifted_days(p):
    """Detect a one-column drift using distinct, displaced non-tick marks on the same row.
    Never shift raw cells. Only index a candidate supported by both aligned views.
    """
    a,b=p["a"],p["b"]
    days=sorted(int(k) for k in a if k.isdigit())
    candidates=[]
    for delta in (-1,1):
        anchors=[]
        for i in days:
            key=str(i)
            value=b[key][0]
            if (value not in ("A","_","?") and valid(value) and a[key][0]!=value
                    and a.get(str(i+delta),[None])[0]==value):
                anchors.append(i)
        if len(anchors)<3 or len({b[str(i)][0] for i in anchors})<2:
            continue
        start,end=min(anchors+ [i+delta for i in anchors]),max(anchors+[i+delta for i in anchors])
        votes={}
        for i in range(start,end+1):
            k=str(i)
            z=p.get("zoom",{}).get(k)
            if a[k][0]!=b[k][0] and z==[b[k][0],False] and valid(z[0]):
                votes[i]=z[0]
        if len(votes)>=3:
            candidates.append(votes)
    return candidates[0] if len(candidates)==1 else {}


def anchored(value,raw,events):
    """An aligned candidate is a hint only when the independent time record supports it."""
    if not value:
        return False
    if value=="A":
        return bool(re.fullmatch(r"正常\s*\(\d{2}:\d{2},\d{2}:\d{2}\)",raw))
    if value=="R":
        return bool(re.fullmatch(r"休息\s*(?:\(-\))?",raw))
    if len(value)<2 or value[0] not in ("+","L"):
        return False
    kind="加班" if value.startswith("+") else "事假"
    return (events.get(kind)==float(value[1:]) and
            all(not n or key in {kind,"休息并打卡"} for key,n in events.items()))

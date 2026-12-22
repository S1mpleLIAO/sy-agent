"""Local only identity extraction; visual providers see just the calendar and totals."""

import base64
import calendar
import io
import json
import re
import threading
import time
import urllib.request as request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import numpy as np
from sheet_mesh import straighten
from PIL import Image, ImageOps, ImageDraw
from rapidocr_onnxruntime import RapidOCR

Image.MAX_IMAGE_PIXELS = 24000000
lock = threading.Lock()
reader = None


def text(pic):
    found = reader(np.array(pic))[0] or []
    return [(str(t[1]).strip(), float(t[2])) for t in found]


def summary_columns(labels, xs, first):
    required = ("加班", "出勤", "事假")
    slots = {key: set() for key in required}
    for caption, center, confidence in labels:
        if confidence < .83:
            continue
        idx = int(np.searchsorted(xs, center, side="right")) - 1
        if first <= idx < len(xs) - 2:
            for key in required:
                if caption.replace(" ", "").startswith(key):
                    slots[key].add(idx)
    if any(len(c) != 1 for c in slots.values()):
        raise ValueError("请拍清右侧加班、出勤和事假表头，无法定位时不推测")
    result = [next(iter(slots[key])) for key in required]
    if len(set(result)) != 3:
        raise ValueError("月计表头存在重叠，请核实原表")
    return result


def visual_input(grid, xs, ys, days):
    first = days + 3
    header = grid.crop((xs[first], ys[1], xs[-1], ys[3]))
    header = header.resize((header.width * 2, header.height * 2))
    labels = [(s, xs[first] + np.mean(np.array(box)[:, 0]) / 2, c)
              for box, s, c in reader(np.array(header))[0] or []]
    cols = summary_columns(labels, xs, first)
    # Only transmit the date cells and the three specifically recognized totals.
    segments = [(xs[3]+1, xs[first])] + [(xs[j], xs[j+1]) for j in cols]
    cropped = Image.new("RGB", (sum(end-start for start,end in segments), ys[-4]-ys[1]-2), "white")
    offset = 0
    for start,end in segments:
        cropped.paste(grid.crop((start,ys[1]+1,end,ys[-4]-1)), (offset,0))
        offset += end-start
    return cropped, cols


def locate(path):
    global reader
    if reader is None:
        reader = RapidOCR(intra_op_num_threads=2, inter_op_num_threads=1)
    im = ImageOps.exif_transpose(Image.open(path)).convert("RGB")
    im.thumbnail((3200, 3200))
    if im.height > im.width:
        im = im.rotate(90, expand=True)
    for turn in range(2):
        header = "".join(t for t, c in text(im.crop((0, 0, im.width, int(im.height * 0.18)))) if c > 0.82)
        dt = re.search(r"(20\d\d)年(1[012]|0?[1-9])月", header)
        if dt:
            break
        im = im.rotate(180)
    if not dt:
        raise ValueError("年月标题未读清，请补拍完整纸表")
    y, m = map(int, dt.groups())
    days = calendar.monthrange(y, m)[1]
    grid, xs, ys = straighten(im, days)
    w = grid.width
    n = len(ys) - 7
    dept = next(
        (
            s.split("：")[-1]
            for s, c in text(grid.crop((0, 0, int(w * 0.55), ys[1])))
            if s.endswith("部") and len(s) > 2 and c > 0.8
        ),
        "",
    )
    names = [""] * n
    y0 = ys[3]
    roi = np.array(grid.crop((xs[1] - 3, y0 - 2, xs[2] + 5, ys[-4] + 1)))
    for box, s, c in reader(roi)[0] or []:
        i = int(np.searchsorted(ys, np.mean(np.array(box)[:, 1]) + y0 - 2)) - 4
        if 0 <= i < n and c > 0.90 and re.fullmatch("[一-龥]{2,6}", s):
            names[i] = s
    if not dept or sum(bool(s) for s in names) < max(1, n * 0.5):
        raise ValueError("部门或人员区域定位不可靠，请补拍正面全表")
    roi, cols = visual_input(grid, xs, ys, days)
    return (
        dict(month=f"{y}-{m:02}", dept=dept, names=names, days=days, summary_columns=cols, turn=turn, layout="sy-mesh-v3", model="qwen4-max",
             ygrid=[v-ys[1]-1 for v in ys[3:-3]], totals_width=[xs[j+1]-xs[j] for j in cols]),
        roi,
        [i - xs[3] - 1 for i in xs[3 : 4 + days]],
    )


def key(name):
    v = Path("/keys/" + name).read_text().strip()
    if re.match("^(?:export )?[a-zA-Z_][a-zA-Z_0-9]*=", v):
        v = v.split("=", 1)[1]
    return v.strip().strip("\"'")


def read(pic, n, start, end, summary, main):
    prefix = (
        "日期列为" + str(start) + "日至" + str(end) + "日。只读范围内的列，不能把节假日、加班按规律套用。"
        if start
        else "图中只有右侧汇总，无日格，d用空对象。"
    )
    prompt = f"""你是纸质考勤表原件转录员。表中姓名已裁掉，从左到右按日历日号逐格独立抄写。共{n}名员工，从上往下编号1到{n}，整行空白也要输出。{prefix}顶部两行是日期和星期。每格都要识别，特别注意连笔的勾、格子顶端小数字、小数点、红笔和涂改。不要根据合计或其他人的模式推测，严禁作算术补全。
只输出JSON对象，结构为 {{"rows":[{{"i":1,"d":{{"1":"R","2":"A"}},"s":["8","1","_"],"q":["2","s1"]}}]}}。例子仅示范格式。d为日期数字字符串(不要补零)映射到标记；全部可见日期逐个列出。A=单独出勤勾，R=休，_=空白，+数字=出勤有加班(如+8.5)，L数字=倒三角事假含扣时(如L8)，单独倒三角为L，病假B、公出G、婚丧假H、旷工X、串休T，其它原样抄，不清楚用?。有涂抹、红笔、模糊、难以判断、数字挂在两格之间的，即使能猜出也必须把日期字符串列进q，q只列确有疑问的格号。"""
    prompt += (
        "s为右侧加班小时、出勤天数、事假天数，按此顺序抄三格，空白用_，存疑列在q用s1,s2,s3。"
        if summary
        else "本图没有汇总，s填空数组。"
    )
    return query(pic,n,prompt,main)


def query(pic,n,prompt,main=False):
    buf = io.BytesIO()
    pic.save(buf, "PNG")
    data = "data:image/png;base64," + base64.b64encode(buf.getvalue()).decode()
    body = dict(
        model="qwen4-max",
        temperature=0,
        max_tokens=min(16000, 1200 + n * (430 if main else 135)),
        messages=[
            dict(
                role="user",
                content=[dict(type="text", text=prompt), dict(type="image_url", image_url={"url": data})],
            )
        ],
    )
    body.update(enable_thinking=False)
    url = "https://api.modelverse.cn/v1"
    req = request.Request(
        url + "/chat/completions",
        data=json.dumps(body).encode(),
        headers={
            "Content-Type": "application/json",
            "Authorization": "Bearer " + key("ucloud"),
        },
    )
    for tries in range(2):
        try:
            with request.urlopen(req, timeout=85) as r:
                ans = json.load(r)["choices"][0]
            s = ans["message"]["content"]
            rows = json.loads(s[s.index("{") : s.rindex("}") + 1])["rows"]
            if len(rows) != n or [int(row["i"]) for row in rows] != list(range(1, n + 1)):
                raise ValueError()
            return rows
        except Exception:
            if tries:
                raise ValueError("视觉识别返回不完整，请重试或补拍纸表")
            time.sleep(1)


def normalize(v):
    t = str(v).strip().replace("√", "A").replace("休", "R").replace("＋", "+").replace("−", "-").replace("－", "-")
    t = re.sub(r"^(?:▽|▼|事假|L)-?", "L", t)
    t = re.sub(r"^(?:A|加班)\+?", "+", t) if re.fullmatch(r"(?:A|加班)\+?[0-9.]+", t) else t
    if t.endswith(".0"):
        t = t[:-2]
    if t.startswith("+") and t.endswith("A"):
        t = t[:-1]
    return t[:15] or "?"


def paper(path):
    with lock:
        p, pic, xs = locate(path)
    n, d = len(p["names"]), p["days"]

    def bands():
        for i in range(0, d, 5):
            j = min(d, i + 5)
            if j == d - 1:
                j = d
            yield i + 1, j
            if j == d:
                break

    p["a"] = [{} for _ in range(n)]
    p["b"] = [{} for _ in range(n)]
    tasks = []
    with ThreadPoolExecutor(4) as pool:
        for lo, hi in [(1, d), *list(bands()), (0, 0)]:
            main = hi == d and lo == 1
            cut = (
                pic
                if main
                else pic.crop(
                    (
                        max(0, xs[lo - 1] - 4) if lo else xs[-1] - 2,
                        0,
                        xs[hi] + 4 if hi else pic.width,
                        pic.height,
                    )
                )
            )
            if not main:
                cut = cut.resize((cut.width * 2, cut.height * 2))
            tasks.append((lo, hi, main, pool.submit(read, cut, n, lo, hi, not hi or main, main)))
        for lo, hi, main, f in tasks:
            for i, row in enumerate(f.result()):
                t = p["a" if main else "b"][i]
                q = {str(k) for k in row.get("q", [])}

                def add(k, v):
                    val = normalize(v)
                    valid = (
                        r"(?:_|A|R|L(?:\d+(?:\.\d+)?)?|B|G|H|X|T|\+\d+(?:\.\d+)?)"
                        if k.isdigit()
                        else r"(?:_|\d+(?:\.\d+)?)"
                    )
                    t[k] = [val, k in q or not re.fullmatch(valid, val)]

                if lo:
                    for j in range(lo, hi + 1):
                        add(str(j), row["d"].get(str(j), "?"))
                if main or not hi:
                    for j in range(3):
                        add("s" + str(j + 1), row["s"][j] if len(row["s"]) > j else "?")
    inspect_cells(p,pic,xs)
    return p


def inspect_cells(p,pic,xs):
    # Coordinates are relative to the de-identified calendar, not the original photo.
    edges=list(xs)
    for width in p["totals_width"]:
        edges.append(edges[-1]+width)
    ys=p["ygrid"]
    assert len(ys)==len(p["names"])+1
    cells=[]
    for i,(a,b) in enumerate(zip(p["a"],p["b"])):
        for k in a:
            if not flagged(a[k],b[k]):
                continue
            col=int(k)-1 if k.isdigit() else p["days"]+int(k[1:])-1
            x,x2=edges[col:col+2]
            y,y2=ys[i:i+2]
            tile=tile_image(pic,x,x2,y,y2)
            buf=io.BytesIO()
            tile.save(buf,"PNG")
            cells.append((i,k,tile))
            p.setdefault("proof",{})[f"{i}/{k}"]=base64.b64encode(buf.getvalue()).decode()
    p["zoom"]=[{} for _ in p["names"]]
    def examine(group):
        image=Image.new("RGB",(500,160*((len(group)+1)//2)),"white")
        draw=ImageDraw.Draw(image)
        for j,(_,k,tile) in enumerate(group):
            x,y=j%2*250,j//2*160
            draw.text((x+1,y+30),str(j+1),fill="black")
            draw.text((x+1,y+58),"DAY" if k.isdigit() else "SUM",fill="black")
            image.paste(tile,(x+32,y+6))
        prompt="""仅转录图像，不推测。按左侧编号从左到右逐行读蓝色短线之间的一个格，两边是相邻笔画。DAY日格只写 A出勤勾、R休、+数字加班、L数字倒三角事假、B病假、G公出、T串休、X旷工、H婚丧假。注意倒三角和负号不是加号，孤立负号原样抄。SUM汇总只写数字。空白为_。看不清用?，涂抹、覆盖、难辨必须q=true。输出JSON，如 {"rows":[{"i":1,"v":"A","q":false}]}，总格数为"""+str(len(group))
        try:
            rows=query(image,len(group),prompt)
            for (i,k,_),r in zip(group,rows):
                v=normalize(r.get("v","?"))
                p["zoom"][i][k]=[v,r.get("q") is not False or v=="?"]
        except (ValueError,TypeError,KeyError,AttributeError):
            # No local vote on failure, retain the underlying uncertainty.
            return
    with ThreadPoolExecutor(3) as pool:
        list(pool.map(examine,[cells[i:i+10] for i in range(0,min(100,len(cells)),10)]))


def flagged(a, b):
    return a[1] or b[1] or a[0] != b[0]


def tile_image(pic,x,x2,y,y2):
    # Include neighboring strokes. Mark the target outside its ink.
    pad=max(4,(x2-x)//2)
    box=(x-pad,y-4,x2+pad,y2+4)
    tile=pic.crop(box).resize((210,144),Image.Resampling.LANCZOS)
    pen=ImageDraw.Draw(tile)
    for at in (pad, x2-x+pad):
        u=round(at*210/(x2-x+2*pad))
        pen.line((u,0,u,9),fill="#0879d0",width=3)
        pen.line((u,135,u,143),fill="#0879d0",width=3)
    return tile


def local_grid(page):
    """Reopen just this batch's source for local report crops, including old v3 caches."""
    im = ImageOps.exif_transpose(Image.open(page["photo_path"])).convert("RGB")
    im.thumbnail((3200, 3200))
    if im.height > im.width:
        im = im.rotate(90, expand=True)
    for turn in ([page["turn"]] if "turn" in page else [0, 1]):
        try:
            grid, xs, ys = straighten(im.rotate(180) if turn else im, page["days"])
        except ValueError:
            continue
        if ([v-ys[1]-1 for v in ys[3:-3]] == page["ygrid"] and
                [xs[j+1]-xs[j] for j in page["summary_columns"]] == page["totals_width"]):
            return grid, xs, ys
    raise ValueError("原图与识别行列无法对齐，请重新上传原件")

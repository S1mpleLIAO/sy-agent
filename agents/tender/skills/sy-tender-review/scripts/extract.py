"""Structure and transport only. No business categories or relevance heuristics."""
from dataclasses import dataclass
from hashlib import sha256
import re
from word import W


@dataclass
class Section:
    start: int
    stop: int
    parent: int | None


def sections(doc):
    nums = '一二三四五六七八九十百零〇'
    chapter = re.compile(r'^第['+nums+r'\d]+(?:章|部分|篇|卷)')
    decimal = re.compile(r'^\d{1,3}\.\d{1,3}(?![\d.])')
    enum = re.compile(r'^(?:['+nums+r']+、|\d{1,3}、|第['+nums+r'\d]+[节条])')
    result = []
    start, parent, family = 0, None, ''
    for i,n in enumerate(doc.nodes):
        if n.tag != W+'p':
            continue
        s = re.sub(r'\s+', '', doc.text[i]).replace('．','.')
        if not s:
            continue
        heading = len(s)<=64 and not re.search('[。；;，]',s)
        root = False
        level,toc = doc.style(n)
        if s in ('目录','目錄') and parent is None:
            root = True
        elif toc or re.search(r'\s\d{1,4}$',doc.text[i]) and not level:
            continue
        elif chapter.match(s) and heading:
            root = True
        elif level==2 and heading and (family!='styled' or enum.match(s) or
                                      (i and not doc.text[i-1] and not re.search('[：:（）()]',s))) and not re.match(r'^[\d(（]',s):
            family = 'styled'
        elif family=='styled' and level not in (1,2) and not s.startswith('第'):
            continue
        elif enum.match(s) and (family!='decimal' or s.startswith('第')):
            family = 'styled' if level==2 else 'list'
        elif decimal.match(s) and family not in ('list','styled') and heading:
            family = 'decimal'
        elif (not family or level==1) and level in (1,2) and heading and not re.match(r'^[\d(（]',s):
            root = level==1
        else:
            continue
        if i>start:
            result.append(Section(start,i,parent))
        if root:
            parent, family = i, ''
        start = i
    if start<len(doc.nodes):
        result.append(Section(start,len(doc.nodes),parent))
    return result


def preview(doc, s):
    nodes = doc.nodes[s.start:s.stop]
    drawings = sum(1 for n in nodes for t in n.iter() if t.tag in (W+'pict',W+'drawing',W+'object'))
    tables = sum(1 for n in nodes for _ in n.iter(W+'tbl'))
    hints = ('[含图形或对象]' if drawings else '')+(f'[原表 {tables} 张]' if tables else '')
    text = '\n'.join(t for t in doc.text[s.start:s.stop] if t)
    return (hints+'\n'+text).strip() or '[空白段]'


def pages(doc, spans, size=13000):
    """Read every section in sequence, even if a long table spans transport pages."""
    current = ''
    for i,s in enumerate(spans):
        text = preview(doc, s)
        if i==len(spans)-1 and doc.context:
            text += '\n【页眉页脚、脚注尾注补充，不属此节】\n'+'\n'.join(doc.context)
        label = f'【ID={i}】'
        while text:
            room = size-len(current)-len(label)-2
            if current and (room<600 or len(text)>room and len(text)<size-60):
                yield current
                current = ''
                continue
            end = len(text)
            if end>room:
                end = text.rfind('\n',room//2,room)
                if end<0:
                    end = room
            current += label+'\n'+text[:end]+'\n'
            text = text[end:]
            label = f'【续ID={i}】'
            if text:
                yield current
                current = ''
    if current:
        yield current


def receipt(doc, index, page):
    return sha256((doc.key+'@'+str(index)+'@'+page).encode()).hexdigest()[:8]


def selection(spec, count):
    out = set()
    for atom in spec.split(','):
        if not re.fullmatch(r'\d{1,5}(-\d{1,5})?',atom):
            raise ValueError('请按 0,3-6,9 格式给出完整原节 ID')
        bounds = [int(x) for x in atom.split('-')]
        if not 0<=bounds[0]<=bounds[-1]<count:
            raise ValueError('原节 ID 超出范围或区间颠倒')
        out.update(range(bounds[0], bounds[-1]+1))
    return sorted(out)


def table_inventory(doc, spans):
    """Report shape and literal values of short columns, never infer their meaning."""
    from collections import Counter
    from word import visible
    for i,s in enumerate(spans):
        sizes = []
        columns = {}
        for table in doc.nodes[s.start:s.stop]:
            if table.tag!=W+'tbl':
                continue
            rows = table.findall(W+'tr')
            if len(rows)<2:
                continue
            sizes.append(len(rows)-1)
            cells = [row.findall(W+'tc') for row in rows]
            if any(len(row)!=len(cells[0]) for row in cells[1:]):
                continue
            for col in zip(*cells):
                header = visible(col[0]).strip()
                if not header or len(header)>16:
                    continue
                values = [visible(c).strip() for c in col[1:]]
                if max(map(len,values))!=1 or any(x.isdigit() for x in values):
                    continue
                counts = Counter(v or '空白' for v in values)
                if len(counts)>6:
                    continue
                columns.setdefault(header,[]).append((len(sizes),counts))
        if sizes:
            yield f'ID={i} 各表首行之后的物理行数 {sizes}，共 {sum(sizes)}。'
        for header,group in columns.items():
            total = Counter()
            for _,counts in group:
                total.update(counts)
            yield f'ID={i} 表{[k for k,_ in group]} 首行列名「{header}」，原单字符计数 {dict(total)}，共 {sum(total.values())}。'

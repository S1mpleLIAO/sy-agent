"""Local, offline handling of reviewed Word bids. Nothing here sends data to a model."""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from collections import defaultdict
import hashlib
import re
import zipfile

from bid_sections import DOC, W, parse, text, value, xml, extract, ET

NUMBER = re.compile(r'^([1-9]\d*(?:[.．]\d+)*)(?:[.．、\s]+|(?=[\u4e00-\u9fff]))')
CONFIG = dict(strategy="heading", enable_parent_child=True, chunk_size=1250,
              chunk_overlap=130, parent_chunk_size=4096, child_chunk_size=900,
              separators=["\n\n", "\n", "。", "；"])


@dataclass(frozen=True)
class Heading:
    index: int
    level: int
    number: str
    label: str
    list_id: str
    checked: bool


def toc(body):
    result = {}
    for top in body:
        for p in top.iter(W+'p'):
            anchors = [a.get(W+'anchor','') for a in p.iter(W+'hyperlink')]
            anchors += re.findall(r'_Toc\d+', ''.join(f.text or '' for f in p.iter(W+'instrText')))
            m = NUMBER.match(text(p)) if anchors else None
            if m:
                for anchor in anchors:
                    if anchor.startswith('_Toc'):
                        result[anchor] = m[1].replace('．','.')
    return result


def outline(body, styles, numbering):
    """Resolve direct and inherited levels. Only accept unambiguous decimal lists."""
    sty = {s.get(W+'styleId'): s for s in styles.findall(W+'style')}
    lists = {s.get(W+'numId'): s for s in numbering.findall(W+'num')}
    abstract = {s.get(W+'abstractNumId'): s for s in numbering.findall(W+'abstractNum')}
    paths = defaultdict(list)
    anchors = toc(body)
    result = []
    for i,p in enumerate(body):
        if p.tag != W+'p' or not text(p):
            continue
        props = [p]
        s = value(p,W+'pPr/'+W+'pStyle')
        while s in sty and sty[s] not in props:
            props.append(sty[s])
            s = value(sty[s],W+'basedOn')
        def prop(path):
            return next((v for item in props if (v:=value(item,W+'pPr/'+W+path)) is not None),None)
        depth = int(prop('outlineLvl') or '9')+1
        if depth > 9:
            continue
        raw = text(p)
        num = prop('numPr/'+W+'numId')
        if num and num != '0':
            item = lists[num]
            definition = abstract[value(item,W+'abstractNumId')]
            lvl = int(prop('numPr/'+W+'ilvl') or (depth-1))
            rule = definition.find(f"{W}lvl[@{W}ilvl='{lvl}']")
            expected = '.'.join('%'+str(n+1) for n in range(depth))
            if (lvl != depth-1 or rule is None or value(rule,W+'numFmt')!='decimal'
                or (value(rule,W+'lvlText') or '').rstrip('.')!=expected
                or rule.find(W+'lvlRestart') is not None):
                raise ValueError(f'请核对非标准编号，段落 {i}')
            override = item.find(f"{W}lvlOverride[@{W}ilvl='{lvl}']")
            start = int((value(override,W+'startOverride') if override is not None else None)
                        or value(rule,W+'start') or 1)
            seq = paths[num]
            if len(seq)<lvl:
                ref = {anchors[k.get(W+"name")] for k in p.iter(W+"bookmarkStart") if k.get(W+"name") in anchors}
                if len(ref)!=1 or len(next(iter(ref)).split("."))!=depth:
                    raise ValueError(f"编号缺少上级，段落 {i}")
                seq[:] = list(map(int,next(iter(ref)).split(".")[:-1]))
            seq[lvl:] = [seq[lvl]+1 if len(seq)>lvl else start]
            number = '.'.join(map(str,seq))
            label = raw
        else:
            found = NUMBER.match(raw)
            if not found:
                raise ValueError(f'标题缺少可验证的编号，段落 {i}')
            number,label,num = found[1].replace('．','.'),raw[found.end():].strip(),''
        actual = {anchors[x.get(W+'name')] for x in p.iter(W+'bookmarkStart') if x.get(W+'name') in anchors}
        if actual and actual!={number}:
            raise ValueError(f'目录编号不一致，段落 {i}，正文 {number}，目录 {actual}')
        result.append(Heading(i,depth,number,label,num,bool(actual)))
    return result


def spans(body, headings, depth=3):
    end = len(body) - int(body[-1].tag==W+'sectPr')
    seen=set()
    for n,h in enumerate(headings):
        if not 2<=h.level<=depth:
            continue
        if h.number in seen or h.level!=len(h.number.split('.')):
            raise ValueError(f'请复核重复或错层标题 {h.number}')
        seen.add(h.number)
        stop=next((k.index for k in headings[n+1:] if k.level<=h.level),end)
        yield h,stop


def rewrite(source, target, changes):
    with zipfile.ZipFile(source) as src, zipfile.ZipFile(target,'x',zipfile.ZIP_DEFLATED) as dst:
        for part in src.namelist():
            dst.writestr(part,changes[part] if part in changes else src.read(part))



def trim_edges(dest):
    """Discard page breaks for the omitted neighbour, not the ones inside tables."""
    with zipfile.ZipFile(dest) as z:
        root=parse(z.read(DOC))
    body=root.find(W+'body')
    if body[0].tag==W+'p':
        for item in list(body[0].iter()):
            if item.tag in (W+'t',W+'drawing',W+'pict',W+'object'):
                break
            if item.tag==W+'br' and item.get(W+'type')=='page':
                item.getparent().remove(item)
    if body[-1].tag!=W+'sectPr':
        raise ValueError("需复核页面设置")
    i=len(body)-2
    while i>0:
        p=body[i]
        i-=1
        if p.tag in (W+'bookmarkEnd',W+'bookmarkStart'):
            continue
        if p.tag!=W+'p':
            break
        sect=p.find(W+'pPr/'+W+'sectPr')
        if sect is not None:
            # This paragraph ends the excerpt; keep its page geometry.
            body.remove(body[-1])
            body.append(sect)
        if any(t.text for t in p.iter(W+'t')) or any(n.tag in {W+k for k in ('drawing','bookmarkStart','bookmarkEnd',
                'pict','object','fldChar','fldSimple','instrText','footnoteReference')} for n in p.iter()):
            break
        body.remove(p)
    temp=dest.with_suffix('.edges')
    rewrite(dest,temp,{DOC:xml(root)})
    temp.replace(dest)


def export(src, doc, h, end, dest):
    """Preserve the source runs, styles, image links and list definitions.
    Start each ancestor at the original value when the excerpt begins mid-list.
    """
    stats = extract(src,doc,h.index,end,dest)
    trim_edges(dest)
    if h.list_id:
        numbering=parse(src.read('word/numbering.xml'))
        n=numbering.find(f"{W}num[@{W}numId='{h.list_id}']")
        for depth,num in enumerate(h.number.split('.')):
            o=n.find(f"{W}lvlOverride[@{W}ilvl='{depth}']")
            if o is None:
                o=ET.SubElement(n,W+'lvlOverride',{W+'ilvl':str(depth)})
            start=o.find(W+'startOverride')
            if start is None:
                start=ET.Element(W+'startOverride')
                o.insert(0,start)
            start.set(W+'val',num)
        # Missing ancestors would be reset to 1 by LibreOffice and some Word viewers.
        # Freeze only the absent prefix and keep the in-excerpt counters live.
        definition=numbering.find(f"{W}abstractNum[@{W}abstractNumId='{value(n,W+'abstractNumId')}']")
        for level in definition.findall(W+'lvl'):
            if int(level.get(W+'ilvl')) < h.level-1:
                continue
            fmt=level.find(W+'lvlText')
            if fmt is None:
                continue
            label=fmt.get(W+'val','')
            for i,numeric in enumerate(h.number.split('.')[:-1],1):
                label=label.replace('%'+str(i),numeric)
            fmt.set(W+'val',label)
        temp=dest.with_suffix('.pending')
        rewrite(dest,temp,{'word/numbering.xml':xml(numbering)})
        temp.replace(dest)
    return stats


def digest(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def verify_excerpt(src,original,head,end,exported):
    """Compare content, media bytes, drawings, table geometry and styles with source."""
    with zipfile.ZipFile(exported) as part:
        if part.testzip() or part.read('word/styles.xml')!=src.read('word/styles.xml'):
            raise ValueError('包或样式不匹配')
        selected=original.find(W+'body')[head.index:end]
        body=parse(part.read(DOC)).find(W+'body')
        def elements(items,tag):
            if tag in ('pStyle','rFonts'):
                # Ignore formatting on otherwise empty trailing section breaks.
                items=[p for p in items if text(p) or p.tag==W+'tbl' or any(True for _ in p.iter(W+'drawing'))]
            return [e for item in items for e in item.iter(W+tag)]
        def values(items):
            return [e.text for e in elements(items,'t') if e.text]
        if values(selected)!=values(body):
            raise ValueError('章节文字不一致')
        def comparable(e):
            return ET.tostring(e,method='c14n',exclusive=True)
        stats={}
        for tag in ('drawing','pict','tblPr','tblGrid','tcPr','pStyle','rFonts'):
            before,after=elements(selected,tag),elements(body,tag)
            if list(map(comparable,before))!=list(map(comparable,after)):
                raise ValueError(f'{exported} 章节排版不一致 {tag} {len(before)} {len(after)}')
            stats[tag]=len(after)
        for path in part.namelist():
            if path.startswith('word/media/') and src.read(path)!=part.read(path):
                raise ValueError('图片不一致')
        stats['tables']=len(elements(body,'tbl'))
        return stats


def reading_text(body, headings, offset):
    """Plain text for local reading only. Do not put the result into the index."""
    result=[]
    for i,item in enumerate(body,offset):
        if item.tag==W+'tbl':
            rows=[[text(cell) for cell in row.findall(W+'tc')] for row in item.findall(W+'tr')]
            result.append(['table',rows])
        elif item.tag==W+'p' and text(item):
            h=headings.get(i)
            result.append(['h' if h else 'p', h.number+' '+h.label if h else text(item)])
    return result


def index_copy(reviewed, output, project, section, positions, insertions=()):
    """Add approved heading paths to an existing scrubbed DOCX.

    positions maps paragraph offsets in the scrubbed body to verified Heading
    objects. Never imports source body runs, footnotes, relationships or images.
    A title removed by redaction requires a separately approved insertion.
    """
    with zipfile.ZipFile(reviewed) as src:
        for part in src.namelist():
            if part.startswith(('word/media/', 'word/embeddings/', 'word/comments')) or (
                part.endswith('.rels') and any(link.get('TargetMode')=='External' for link in parse(src.read(part)))
            ):
                raise ValueError('查阅副本含未核对的附件、批注或外链')
        doc=parse(src.read(DOC))
    body=doc.find(W+'body')
    paras=list(body)
    def title(p, label, level):
        if p.tag!=W+'p':
            raise ValueError('标题位置不是段落')
        p.clear()
        ET.SubElement(ET.SubElement(p,W+'pPr'),W+'pStyle',{W+'val':'Heading'+str(level)})
        ET.SubElement(ET.SubElement(p,W+'r'),W+'t').text=label
    if text(paras[1])!=section.number+' '+section.label or text(paras[4])!='原文摘录':
        raise ValueError('请核对脱敏模板')
    title(paras[1],project+' · '+section.number+' '+section.label,1)
    title(paras[4],section.number+' '+section.label+' · 脱敏原文',2)
    for idx,p in enumerate(paras[5:],5):
        if idx in positions:
            h=positions[idx]
            if not h.number.startswith(section.number+'.') or not text(p).endswith(h.label):
                raise ValueError('章节版本与标题不符')
            title(p,h.number+' '+h.label,min(6,len(h.number.split('.'))))
        elif value(p,W+'pPr/'+W+'pStyle')=='Heading3':
            p.remove(p.find(W+'pPr'))
    for idx,h in insertions:
        if idx<5 or not h.number.startswith(section.number+'.'):
            raise ValueError('核准标题不在本节')
        p=ET.Element(W+'p')
        paras[idx].addprevious(p)
        title(p,h.number+' '+h.label,h.level)
    rewrite(reviewed,output,{DOC:xml(doc)})


def section_tree(body, headings, reviewed=None):
    """Read the physical Word tree. Never infer a missing parent from a number."""
    reviewed = reviewed or {}
    end = len(body) - int(body[-1].tag == W+'sectPr')
    stack, seen = [], set()
    for idx,h in enumerate(headings):
        while stack and stack[-1].level >= h.level:
            stack.pop()
        if h.level >= 2:
            if h.number in seen or not re.fullmatch(r'[1-9]\d*(?:\.\d+){1,8}',h.number):
                raise ValueError('重复或无效的章节编号 '+h.number)
            seen.add(h.number)
            parent = stack[-1].number if h.level > 2 and stack else ''
            if h.level > 2 and (not parent or stack[-1].level < 2):
                raise ValueError('缺少上级章节 '+h.number)
            irregular = (h.level != len(h.number.split('.')) or not h.label
                         or (h.level > 2 and (parent != h.number.rsplit('.',1)[0]
                                             or stack[-1].level+1 != h.level)))
            if irregular and (h.list_id or reviewed.get(h.number) != parent):
                raise ValueError('请复核原件标题和上级章节 '+h.number)
            stop = next((item.index for item in headings[idx+1:] if item.level <= h.level),end)
            yield h,stop,parent
        stack.append(h)

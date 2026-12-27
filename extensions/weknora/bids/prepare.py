"""Intranet only. Build an explicit text allow-list; never transform a source package in place."""
import hashlib
import io
import json
import re
import zipfile

from bid_library import DOC,W,ET,Heading,NUMBER,outline,parse,section_tree,text,value

MAX_BYTES=150*1024*1024
DENY=re.compile(r'身份证|复印件|营业执照|信用中国|查询截图|资质证书|证件|法人证书|证书扫描|签章|签字|盖章|简历|人员名单|人员证明|社保|授权委托|委托代理|报价|价格表|银行|业绩证明|业绩情况|纳税|缴税|合同扫描|财务报表|审计报告|开户许可|法人授权|护照|登记证|开标一览')
FLAG=re.compile(r'[\w.+-]+@|https?://|www[.]|(?:\d[ -]?){9}|[\dX]{17,}|[¥￥]|人民币|单价|总价|小写金额|报价|开户行|银行账|户名|保函编号|纳税人识别|信用代码|身份证|手机号|邮编|邮箱|电话|微信|联系人|授权代表|被授权|法定代表|法人代表|签字|盖章|签名|公章|印章|经办人|[签印]章|签署|代理人|地址[:：]|先生|女士|出生|人员简历|性别|姓名|住址|学历|户籍|籍贯|个人信息|简历|证书|证件|负责人[:：]|负责人[一-龥]{2,4}[，。、]|保密标记|账号|帐号|[电传]话|传真|(?:\d{1,3}\.){3}\d{1,3}|<[^>]+>|!\[|javascript:',re.I)
TECH=re.compile(r'技术|实施|施工|运维|交付|集成|安装|售后|调试|测试|培训|服务方案|建设方案|配置要求|参数|软件|硬件|网络|部署|设计方案|系统架构|供货方案|保障方案|质量控制|验收方案|系统方案')
CONTROL=re.compile(r'[\x00-\x08\x0b-\x1f\x7f\u200b-\u200f\u202a-\u202e\u2066-\u2069\ufeff]')


def sensitive(s):
    return bool(FLAG.search(re.sub(r'\s+','',s)) or re.search(r'(?i)(?:^|[^a-z0-9])[0-9a-z]{18}(?:[^a-z0-9]|$)',s) or CONTROL.search(s))


def unsafe_unit(unit):
    # Only skip the number inserted by our own outline parser. Four levels look like an IP.
    raw=unit['text']
    if unit.get('level'):
        no=unit['no']
        if not re.fullmatch(r'\d+(?:\.\d+)+',no) or not raw.startswith(no+' '):
            return True
        raw=raw[len(no)+1:]
    return sensitive(raw)


def digest_json(data):
    return hashlib.sha256(json.dumps(data,ensure_ascii=False,sort_keys=True,separators=(',',':')).encode()).hexdigest()


def checked_zip(src):
    items=src.infolist()
    if not 1<=len(items)<=6500 or len({x.filename for x in items})!=len(items) or sum(x.file_size for x in items)>700*1024**2:
        raise ValueError('Word 包过大或存在重复条目')
    for x in items:
        name=x.filename
        if (name.startswith('/') or '..' in name.split('/') or '\\' in name or x.flag_bits&1
            or x.file_size>120*1024**2 or re.search(r'vbaProject|activeX/|embeddings/|customUI/',name,re.I)):
            raise ValueError('请另存为无宏、无嵌入附件的标准 docx')
        if name.endswith(('.xml','.rels')):
            buf=src.read(name)
            if len(buf)>40*1024**2 or b'<!DOCTYPE' in buf or b'<!ENTITY' in buf or b'\x00' in buf:
                raise ValueError('不支持的 XML 类型')
            if name.endswith('.rels'):
                for r in parse(buf):
                    if r.get('TargetMode')=='External' and not r.get('Type','').endswith('/hyperlink'):
                        raise ValueError('请移除外链图片或外部模板后重新上传')
    if DOC not in src.namelist() or 'word/styles.xml' not in src.namelist():
        raise ValueError('请提供可打开的 .docx 标书')


def read_outline(src):
    checked_zip(src)
    doc=parse(src.read(DOC))
    body=doc.find(W+'body')
    if body is None or len(body)>45000:raise ValueError('无法识别正文或段落过多')
    if any(re.search(r'\b(DDEAUTO|DDE|INCLUDEPICTURE|INCLUDETEXT|LINK)\b',f.text or '',re.I) for f in doc.iter(W+'instrText')):
        raise ValueError('请移除外部动态域')
    sty=parse(src.read('word/styles.xml'))
    num=parse(src.read('word/numbering.xml')) if 'word/numbering.xml' in src.namelist() else ET.Element('none')
    fallback=False
    try:
        heads=outline(body,sty,num)
    except (ValueError,KeyError,TypeError):
        # Plain Heading 1/2 styles without numbers. Synthetic numbers are shown for review.
        heads=[]
    if not any(h.level==2 for h in heads):
        fallback=True
        heads=[]
        styles={s.get(W+'styleId'):s for s in sty.findall(W+'style')}
        seq=[]
        for i,p in enumerate(body):
            raw=text(p)
            if p.tag!=W+'p' or not raw or len(raw)>140 or any(True for _ in p.iter(W+'instrText')):continue
            style=value(p,W+'pPr/'+W+'pStyle') or ''
            if re.search('toc|目录',style,re.I) or any(True for t in p.iter(W+'hyperlink')):continue
            depth=value(p,W+'pPr/'+W+'outlineLvl')
            if depth is None and style in styles:depth=value(styles[style],W+'pPr/'+W+'outlineLvl')
            match=NUMBER.match(raw)
            if depth is None and not match:continue
            number=match[1].replace('．','.') if match else ''
            lvl=int(depth)+1 if depth is not None else len(number.split('.'))
            if not 1<=lvl<=8:continue
            if not number:
                if len(seq)<lvl-1:raise ValueError('标题缺上级，请检查 Word 大纲')
                seq[lvl-1:]=[(seq[lvl-1]+1) if len(seq)>=lvl else 1]
                number='.'.join(map(str,seq))
            else:seq=list(map(int,number.split('.')))
            heads.append(Heading(i,lvl,number,raw[match.end():] if match else raw,'',False))
    if not 1<=sum(h.level==2 for h in heads)<=200 or len(heads)>900:
        raise ValueError('需 1 至 200 个二级标题。请核对 Word 标题样式、自动编号和目录后重新上传')
    return doc,body,heads,fallback


def safe_text(p):
    # Ignore comments, field instructions, annotations, deleted text and text boxes.
    if any(e.tag in {W+'vanish',W+'webHidden',W+'del',W+'ins',W+'moveFrom',W+'moveTo',
                     W+'txbxContent',W+'fldChar',W+'instrText',W+'fldSimple',W+'object'} for e in p.iter()):
        return ''
    return ' '.join(text(p).split())


def inspect(path):
    with zipfile.ZipFile(path) as z:
        doc,body,heads,guessed=read_outline(z)
    cover=[text(p) for p in body[:min(heads[0].index,45)] if text(p)]
    code=next((m[1] for l in cover if (m:=re.search(r'(?:采购|招标|项目|标段)(?:文件)?(?:编?号|编号)[：:\s]*([A-Za-z0-9_./()（）\-]{3,70})',l))), '')
    title=next((re.sub(r'^(?:项目名称|采购项目名称)[：:\s]*','',l) for l in cover if 6<len(l)<111
                and ('项目名称' in l or '项目' in l or '采购' in l) and not sensitive(l) and '编号' not in l),'')
    if sensitive(code):code=''
    # Keep names learned from explicitly labelled fields inside this file only.
    private=set()
    for para in body.iter(W+'p'):
        line=text(para)
        m=re.match(r'^(?:姓\s*名|联系人|(?:项目)?负责人|投标人代表|授权代表|法定代表人|签字人|经办人|项目经理)[：:\s]+([\u4e00-\u9fa5]{2,4})(?:$|[，、；,;\s])',line)
        if m:private.add(m[1])
    def flagged(s):
        return sensitive(s) or any(n in s for n in private)
    if flagged(title):title=''
    notes=[]
    stack=[]
    approved={}
    for h in heads:
        while stack and stack[-1].level>=h.level:stack.pop()
        if h.level>1:
            par=stack[-1].number if h.level>2 and stack else ''
            if not h.label or h.level!=len(h.number.split('.')) or (h.level>2 and (h.number.rpartition('.')[0]!=par or stack[-1].level+1!=h.level)):
                approved[h.number]=par
                notes.append(h.number+' 上级 '+(par or '二级章节'))
        stack.append(h)
    ranges=list(section_tree(body,heads,approved))
    byindex={h.index:h for h in heads}
    sections=[]
    for head,end,parent in ranges:
        if head.level!=2:continue
        top=next((p for p in reversed(heads) if p.index<head.index and p.level==1),None)
        chapter=(top.number+' '+top.label if top else head.number.split('.')[0]+' 未命名章')
        restricted_chapter=flagged(chapter) or DENY.search(chapter)
        if flagged(chapter):chapter=head.number.split('.')[0]+' 章节'
        title2=head.label if not flagged(head.label) else '受限材料'
        force=bool(restricted_chapter or DENY.search(title2) or flagged(head.label))
        tech=bool(TECH.search(chapter+title2)) and not force
        flags=[]; units=[];images=redacted=0
        current=head.number
        blocked_level=None
        for i in range(head.index+1,end):
            p=body[i]
            images+=sum(1 for x in p.iter() if x.tag in (W+'drawing',W+'pict'))
            h=byindex.get(i)
            if h:
                current=h.number
                if blocked_level and h.level>blocked_level:continue
                blocked_level=None
                if flagged(h.label) or DENY.search(h.label):
                    blocked_level=h.level
                    redacted+=1
                    continue
                if not force:
                    units.append(dict(no=current,text=h.number+' '+h.label,level=h.level))
                continue
            if force or blocked_level:continue
            if p.tag not in (W+'p',W+'tbl'):continue
            raw=safe_text(p)
            if p.tag==W+'tbl' and raw:
                raw=' | '.join(safe_text(c) for c in p.iter(W+'tc'))
            if (not raw and text(p)) or flagged(raw) or DENY.search(raw):
                redacted+=1
                continue
            if p.tag==W+'tbl':
                # Exclude whole tables on a flagged header, including unlabelled rows underneath.
                for row in p.findall(W+'tr'):
                    line=' | '.join(safe_text(c) for c in row.findall(W+'tc'))
                    if line.strip(' |') and not sensitive(line):units.append(dict(no=current,text=line))
            elif raw:units.append(dict(no=current,text=raw))
        if not any('level' not in u for u in units):force=True
        if force:units=[]
        if force:flags.append('受限材料或无可用正文，只存目录')
        if redacted:flags.append(f'已排除 {redacted} 个段落或表格')
        if not tech and not force:flags.append('非技术章节默认仅目录')
        if not top or head.number.partition('.')[0]!=top.number:flags.append('请核对一级归属')
        if any(x.startswith(head.number+'.') or x==head.number for x in approved):flags.append('请核对下级编号')
        sections.append(dict(no=head.number,name=title2 or '未命名章节',chapter=chapter,photos=images,
            flags=flags,units=units,locked=force,mode='technical' if tech and not force else 'outline'))
    return dict(code=code,title=title,sections=sections,exceptions=notes,guessed=guessed,approved=approved)


def reviewed(draft,edit):
    if edit.get('revision')!=digest_json(draft):raise ValueError('预览已更新，请刷新')
    code=str(edit.get('code','')).strip()
    title=str(edit.get('title','')).strip()
    if not re.fullmatch(r'[\w.()（）/－ -]{2,80}',code) or sensitive(code) or len(title)>125 or not title or sensitive(title) or re.search(r'[/\\<>\[\]#|]',title):
        raise ValueError('请填写正确的项目名称、采购编号，勿填写个人信息')
    edits=edit.get('sections')
    if not isinstance(edits,list) or len(edits)!=len(draft['sections']):raise ValueError('需核对全部二级标题')
    result=[]
    for s,e in zip(draft['sections'],edits):
        mode=e.get('mode')
        if e.get('no')!=s['no'] or mode not in ('outline','technical','excerpt') or (mode!='outline' and s['locked']):
            raise ValueError('请核对章节顺序和受限材料')
        omit=e.get('omit',[])
        if not isinstance(omit,list) or any(type(i)!=int or i<0 or i>=len(s['units']) for i in omit):
            raise ValueError('无效的脱敏范围')
        units=[u for i,u in enumerate(s['units']) if i not in omit] if mode!='outline' else []
        if mode!='outline' and not any(not u.get('level') for u in units):raise ValueError('无正文时请选择仅目录')
        if any(unsafe_unit(u) for u in units):raise ValueError('请重新核对脱敏内容')
        result.append(dict(s,units=units,mode=mode))
    return dict(draft,sections=result,code=code,title=title)


def make_copy(info,s,caption):
    """Write a new text-only package, without source metadata, fields, drawings or links."""
    from docx import Document
    doc=Document()
    doc.add_heading(caption+' · '+s['no']+' '+s['name'],1)
    doc.add_paragraph(info['code']+' / '+s['chapter'])
    if s['mode']=='outline':
        doc.add_paragraph('仅目录，正文未入库。')
    else:
        doc.add_heading(s['no']+' '+s['name']+' · 脱敏原文',2)
        for unit in s['units']:
            if unsafe_unit(unit):raise ValueError('请重新核对脱敏内容')
            if unit.get('level'):doc.add_heading(unit['text'],min(6,unit['level']))
            else:doc.add_paragraph(unit['text'])
    b=io.BytesIO()
    doc.save(b)
    with zipfile.ZipFile(b) as src,io.BytesIO() as clean:
        with zipfile.ZipFile(clean,'w',zipfile.ZIP_DEFLATED) as dst:
            for name in src.namelist():
                if name=='docProps/thumbnail.jpeg':continue
                data=src.read(name)
                if name=='_rels/.rels':
                    rels=parse(data)
                    for link in list(rels):
                        if link.get('Target')=='docProps/thumbnail.jpeg':rels.remove(link)
                    data=ET.tostring(rels,xml_declaration=True,encoding='UTF-8')
                if name.startswith(('word/media','word/embeddings','word/comments')) or (name.endswith('.rels') and b'TargetMode="External"' in data):
                    raise ValueError('检索副本附件检查失败')
                dst.writestr(name,data)
        return clean.getvalue()


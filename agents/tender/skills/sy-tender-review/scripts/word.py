"""Read-only structural Word adapter. The source OOXML is also the export template."""
from hashlib import sha256
from io import BytesIO
import os
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory
from zipfile import ZipFile

from lxml import etree as ET

W = '{http://schemas.openxmlformats.org/wordprocessingml/2006/main}'
MC = '{http://schemas.openxmlformats.org/markup-compatibility/2006}'
M = '{http://schemas.openxmlformats.org/officeDocument/2006/math}'
MiB = 1024*1024


def parse(data):
    tree = ET.fromstring(data, ET.XMLParser(resolve_entities=False, no_network=True, load_dtd=False))
    if tree.getroottree().docinfo.doctype:
        raise ValueError('不支持附带 DTD 的 XML')
    return tree


def convert(data):
    with TemporaryDirectory(prefix='office-') as tmp:
        path = Path(tmp)
        source = path/'source.doc'
        source.write_bytes(data)
        profile = path/'profile'
        (profile/'user').mkdir(parents=True)
        (profile/'user/registrymodifications.xcu').write_text(
            '<oor:items xmlns:oor="http://openoffice.org/2001/registry">'
            '<item oor:path="/org.openoffice.Office.Common/Security/Scripting">'
            '<prop oor:name="MacroSecurityLevel" oor:op="fuse"><value>3</value></prop></item></oor:items>')
        subprocess.run(['soffice', '-env:UserInstallation='+profile.as_uri(), '--headless',
                        '--norestore', '--convert-to', 'docx', '--outdir', tmp, str(source)],
                       env={**os.environ, 'HOME': tmp}, timeout=65, check=True,
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        result = path/'source.docx'
        if not result.exists() or result.stat().st_size > 128*MiB:
            raise ValueError('旧版 DOC 转换失败，请另存为标准 DOCX')
        return result.read_bytes()


def visible(n):
    if n.tag in (W+'del', W+'moveFrom', W+'instrText', W+'delText'):
        return ''
    if n.tag in (W+'t', M+'t'):
        return n.text or ''
    if n.tag == MC+'AlternateContent':
        return visible(n[0]) if len(n) else ''
    if n.tag == W+'r' and n.find(W+'rPr/'+W+'vanish') is not None:
        return ''
    if n.tag in (W+'tab', W+'br', W+'cr'):
        return ' '
    if n.tag == W+'sym':
        return '[符号 '+n.get(W+'char','')+']'
    parts = [visible(c) for c in n]
    if n.tag == W+'tr':
        return ' | '.join(s.strip() for s in parts if s)
    if n.tag == W+'tc':
        return '\n'.join(s for s in parts if s) or ' '
    if n.tag == W+'tbl':
        return '【原表】\n'+'\n'.join(s for s in parts if s)+'\n【表止】'
    if n.tag in (W+'sdtContent', W+'txbxContent', W+'hdr', W+'ftr', W+'footnote', W+'endnote'):
        return '\n'.join(s for s in parts if s)
    return ''.join(parts)


def outline(n):
    val = n.find(W+'pPr/'+W+'outlineLvl')
    value = val.get(W+'val','') if val is not None else ''
    return int(value)+1 if value in '012345678' and len(value)==1 else None


class Word:
    def __init__(self, path):
        if path.stat().st_size > 128*MiB:
            raise ValueError('原件过大，请分册审读')
        data = path.read_bytes()
        self.key = sha256(data).hexdigest()
        self.legacy = data.startswith(b'\xd0\xcf\x11\xe0')
        self.data = convert(data) if self.legacy else data
        self.notes = ['DOC 已离线转为 DOCX，请核对字体、分页与浮动对象'] if self.legacy else []
        self.context = []
        self.styles = {}
        with ZipFile(BytesIO(self.data)) as z:
            if (len(z.infolist())>6000 or sum(i.file_size for i in z.infolist())>384*MiB
                    or z.getinfo('word/document.xml').file_size>32*MiB or
                    any(i.flag_bits&1 or i.filename.lower().endswith('vbaproject.bin') for i in z.infolist())):
                raise ValueError('包含宏、加密或包过大，请换用标准 DOCX')
            self.root = parse(z.read('word/document.xml'))
            self.body = self.root.find(W+'body')
            if self.body is None:
                raise ValueError('无法定位正文，请另存为普通 DOCX')
            for name in z.namelist():
                if name == 'word/styles.xml':
                    for item in parse(z.read(name)).findall(W+'style'):
                        title = item.find(W+'name')
                        title = title.get(W+'val','').lower() if title is not None else ''
                        self.styles[item.get(W+'styleId')] = (outline(item), title.startswith(('toc ', '目录 ')))
                if name.endswith('.xml') and name.startswith(('word/header','word/footer','word/footnotes','word/endnotes')):
                    text = visible(parse(z.read(name))).strip()
                    if text:
                        self.context.append(name+' '+text)
        self.nodes = [c for c in self.body if c.tag!=W+'sectPr']
        self.text = [visible(c).strip() for c in self.nodes]
        if not any(self.text):
            raise ValueError('无可读正文，请提供可检索的 Word')
        if any(t.tag in (W+'drawing', W+'object', W+'pict', W+'sym', W+'altChunk') for t in self.body.iter()):
            self.notes.append('含图形、特殊符号或对象，未做 OCR，图内条款请复查')
        if any(t.tag in (W+'del',W+'ins',W+'moveFrom',W+'moveTo') for t in self.body.iter()):
            self.notes.append('有修订，按显示新增内容审读，导出保留原修订')

    def style(self, n):
        st = n.find(W+'pPr/'+W+'pStyle')
        level,toc = self.styles.get(st.get(W+'val') if st is not None else '', (None,False))
        return outline(n) or level, toc or any('TOC ' in (v.text or '') for v in n.iter(W+'instrText'))


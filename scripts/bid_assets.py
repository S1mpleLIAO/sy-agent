"""Offline publisher. Inputs are local reviewed exports, never an incoming upload."""
import json
from pathlib import Path
import os
import zipfile
import hashlib
from bid_library import DOC, W, digest, outline, section_tree, parse, verify_excerpt, reading_text


def publish(archive, kb, documents, keys, sources, artifacts, notes, reviewed=None):
    archive=Path(archive)
    archive.mkdir(exist_ok=True,mode=0o750)
    if archive.is_symlink():
        raise ValueError('不允许符号链接')
    def write(name,data):
        path=archive/name
        tmp=archive/('.'+name+'.tmp')
        with tmp.open('xb') as out:
            out.write(data)
            os.fchmod(out.fileno(),0o640)
        tmp.replace(path)
    def asset(blob,suffix):
        name=hashlib.sha256(blob).hexdigest()+suffix
        write(name,blob)
        return {'file':name}
    rows={}
    for project,path in sources.items():
        source=digest(path)
        with zipfile.ZipFile(path) as src:
            doc=parse(src.read(DOC))
            body=doc.find(W+'body')
            hs=outline(body,parse(src.read('word/styles.xml')),parse(src.read('word/numbering.xml')))
            approvals=(reviewed or {}).get(project,{})
            for h,stop,parent in section_tree(body,hs,approvals):
                number=h.number
                key=project+'-'+number
                excerpt=artifacts/(key+'.docx')
                if h.level>=3 and not excerpt.exists():
                    continue
                outer=project+'-'+'.'.join(number.split('.')[:2])
                uid=keys[outer]
                current=documents[uid]
                meta=current['metadata']
                if (current['knowledge_base_id']!=kb or meta['source_digest']!=source
                        or meta['section_id']!=outer):
                    raise ValueError('源文件版本不匹配')
                stats=verify_excerpt(src,doc,h,stop,excerpt)
                pdf=excerpt.with_suffix('.pdf').read_bytes()
                if not pdf.startswith(b'%PDF-'):
                    raise ValueError('缺少预览文件')
                title=current['title'].removesuffix('.docx')
                row=rows.setdefault(uid,dict(hash=current['file_hash'],key=outer,source=source,
                    title=title,project=project+' '+meta['project_id'],items={}))
                view=reading_text(body[h.index:stop],{x.index:x for x in hs},h.index)
                if parent and parent not in row['items']:
                    raise ValueError('上级原文缺失 '+key)
                note=notes.get(key,'')
                if number in approvals:
                    note=note or '原标书的编号与大纲层级不完全一致。这里保留原编号，按已核对的 Word 大纲定位。'
                row['items'][number]=dict(
                    info=dict(name=number+' '+(h.label or '（原文未命名）'),number=number,parent=parent,photos=stats['drawing']+stats['pict'],
                              tables=stats['tables'],note=note),
                    word=asset(excerpt.read_bytes(),'.docx'),pdf=asset(pdf,'.pdf'),
                    text=asset(json.dumps(view,ensure_ascii=False).encode(),'.json'))
    if not rows or len({x['title'] for x in rows.values()})!=len(rows):
        raise ValueError('缺少章节或标题存在歧义')
    write('index.json',json.dumps(dict(kb=kb,docs=rows),ensure_ascii=False).encode())
    return rows

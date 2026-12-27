"""Durable staged ingestion. No raw file goes to the native upload route."""
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor
import hashlib
import json
import os
import re
import shutil
import subprocess
import tempfile
import time
import zipfile

from bid_library import W,export,section_tree,verify_excerpt,reading_text,digest
from prepare import inspect,read_outline,make_copy,digest_json
from native import topics
from insights import analyse,unique,norm

ROOT=Path(os.getenv('BID_ROOT','/jobs'))
EXPORT=Path(os.getenv('BID_EXPORT','/exports'))
INDEX=ROOT/'index.json'
QUEUE=ThreadPoolExecutor(max_workers=1)
INFLIGHT=set()


def read(path):
    return json.loads(path.read_bytes())


def write(path,data,mode=0o600):
    if not isinstance(data,bytes):
        data=json.dumps(data,ensure_ascii=False).encode()
    with tempfile.NamedTemporaryFile(dir=path.parent,delete=False) as f:
        os.fchmod(f.fileno(),mode)
        f.write(data)
        f.flush()
        os.fsync(f.fileno())
    os.replace(f.name,path)


def status(job,phase,note,**extra):
    value=read(job/'status.json') if (job/'status.json').exists() else {}
    value.update(phase=phase,note=note,updated=int(time.time()),**extra)
    write(job/'status.json',value)


def asset(buf,ext):
    name=hashlib.sha256(buf).hexdigest()+ext
    if not (EXPORT/name).is_file():write(EXPORT/name,buf,0o640)
    return {'file':name}


def generate(job,info):
    source=job/'original.docx'
    stage=job/'render'
    stage.mkdir(exist_ok=True)
    with zipfile.ZipFile(source) as z:
        doc,body,hs,_=read_outline(z)
        tree=list(section_tree(body,hs,info['approved']))
        byindex={h.index:h for h in hs}
        rows={}
        for i,(h,stop,parent) in enumerate(tree):
            filename=stage/(h.number+'.docx')
            if not filename.exists():
                with tempfile.TemporaryDirectory(dir=stage) as scratch:
                    temp=Path(scratch)/filename.name
                    export(z,doc,h,stop,temp)
                    temp.replace(filename)
            counts=verify_excerpt(z,doc,h,stop,filename)
            content=reading_text(body[h.index:stop],byindex,h.index)
            note='保留原编号，上级按 Word 大纲定位。' if h.number in info['approved'] or info['guessed'] else ''
            if h.level==2:
                group=rows[h.number]={}
            group[h.number]=dict(info=dict(name=h.number+' '+(h.label or '（原文未命名）'),
                number=h.number,parent=parent,note=note,tables=counts['tables'],photos=counts['drawing']+counts['pict']),
                word=asset(filename.read_bytes(),'.docx'),
                text=asset(json.dumps(content,ensure_ascii=False).encode(),'.json'))
            if i%10==0:status(job,'publishing',f'核对 Word 图文 {i+1}/{len(tree)}')
    todo=[p for p in stage.glob('*.docx') if not p.with_suffix('.pdf').is_file()]
    with tempfile.TemporaryDirectory() as profile:
        for i in range(0,len(todo),12):
            status(job,'publishing',f'生成内网预览 {i+1}/{len(todo)}')
            subprocess.run(['libreoffice','-env:UserInstallation='+Path(profile).as_uri(),'--headless',
                '--nologo','--norestore','--convert-to','pdf','--outdir',str(stage),*map(str,todo[i:i+12])],
                stdin=subprocess.DEVNULL,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,
                env={'HOME':profile,'PATH':'/usr/bin:/bin','LANG':'C.UTF-8'},timeout=240,check=True)
    for items in rows.values():
        for no,v in items.items():
            buf=(stage/(no+'.pdf')).read_bytes()
            if not buf.startswith(b'%PDF-'):raise ValueError('PDF 生成失败')
            v['pdf']=asset(buf,'.pdf')
    write(job/'assets.json',rows)
    shutil.rmtree(stage)
    return rows


def previous(db,code):
    return [(sha,p) for sha,p in db['projects'].items() if norm(p['code'])==norm(code) and p['active']]


def version_for(db,code):
    return 1+max((p['version'] for p in db['projects'].values() if norm(p['code'])==norm(code)),default=0)


def publish(job,api):
    approval=read(job/'approval.json')
    info=approval['data']
    sha=approval['sha']
    if digest(job/'original.docx')!=sha or approval['digest']!=digest_json(info):
        raise ValueError('原件或审核范围变更')
    db=read(INDEX)
    archive=read(EXPORT/'index.json')
    if api.kb!=db['kb'] or archive['kb']!=api.kb:raise ValueError('目标库不匹配')
    if sha in db['projects']:
        status(job,'completed','相同原件已入库，未重复创建')
        return
    version=version_for(db,info['code'])
    if approval['version']!=version:raise ValueError('项目版本已变化，请重新上传核对')
    assets=read(job/'assets.json') if (job/'assets.json').exists() else generate(job,info)
    pool=api.tags()
    live=api.docs()
    prefix='bid-'+sha[:15]
    labels=[x['name']for x in pool.values()]
    caption=info['code'].replace('/','-')+' v'+str(version)
    project=caption+'　'+info['title'][:72]
    mappings={}
    newdocs={}
    sections=info['sections']
    for i,s in enumerate(sections,1):
        no=s['no']
        status(job,'publishing',f'分析与上传 {i}/{len(sections)} · {no}')
        tech=s['mode']=='technical'
        path=job/(no+'.json')
        if not path.exists():
            if s['mode']=='outline':
                result=dict(tags=['仅目录'],summary='',terms={},evidence={})
            else:
                result=analyse(s['units'],labels)
                result['tags']=topics(s['name'],result,tech)
                result['terms']={no:list(unique(words)) for no,words in result['terms'].items() if no in assets[s['no']]}
            write(path,result)
        result=read(path)
        tags=api.bind(result['tags'],pool)
        title=no+' '+s['name'].replace('/','／').replace('\\','＼')[:96]+'（'+caption+'）'
        section=prefix+'-'+no
        meta=dict(section_id=section,source_digest=sha,project=info['title'],project_id=info['code'],
                  level1=s['chapter'],level2=no,content_kind=s['mode'],bid_version=str(version))
        prior=[d for d in live.values() if (d.get('metadata') or {}).get('section_id')==section]
        if len(prior)>1:raise ValueError('同一版本出现重复章节')
        if prior:
            d=prior[0]
        else:
            data=make_copy(info,s,caption)
            conf=dict(graph_enabled=tech,summary_enabled=tech,image_attrs_enabled=False,image_vector_enabled=False,
                      enable_multimodel=False,question_generation_config={'enabled':tech,'question_count':1})
            chapter=s['chapter'].replace('/','／').replace('\\','＼')[:94]
            fields=dict(fileName=project+'/'+chapter+'/'+title+'.docx',enable_multimodel='false',
                metadata=json.dumps(meta,ensure_ascii=False),process_config=json.dumps(conf),tag_ids=','.join(tags))
            d=api.call(api.base+'/knowledge/file',data=fields,files={'file':(title+'.docx',data,
                 'application/vnd.openxmlformats-officedocument.wordprocessingml.document')})
        if (d.get('metadata') or {}).get('source_digest')!=sha or d['metadata']['section_id']!=section or d['knowledge_base_id']!=api.kb:
            raise ValueError('文档已存在或关联不一致')
        uid=d['id']
        mappings[no]=uid
        newdocs[uid]=dict(result,sha=sha,code=info['code'],number=no,title=title,version=version,active=True)
        write(job/'published.json',mappings)
    for i,s in enumerate(sections,1):
        no=s['no']
        uid=mappings[no]
        status(job,'publishing',f'核验原生分块和索引 {i}/{len(sections)} · {no}')
        d=api.wait(uid)
        if not set(api.bind(newdocs[uid]['tags'],pool)).issubset({t['id'] for t in d['tags'] or []}):
            raise ValueError('原生标签未绑定')
        if s['mode']=='technical':
            api.questions(uid,newdocs[uid],[v['info'] for v in assets[no].values()])
        archive['docs'][uid]=dict(hash=d['file_hash'],key=prefix+'-'+no,source=sha,
            title=d['title'].removesuffix('.docx'),project=caption,items=assets[no])
    status(job,'publishing','生成项目 Wiki 目录，核对版本')
    lines=[info['title'],caption+' · 共 '+str(len(sections))+' 节。点击来源查看章节。']
    last=None
    for s in sections:
        if last!=s['chapter']:
            lines.append('## '+s['chapter'])
            last=s['chapter']
        lines.append(s['no']+' '+s['name']+' · '+'、'.join(newdocs[mappings[s['no']]]['tags']))
    api.notice(prefix,caption+' 章节目录',lines,list(mappings.values()))
    api.wiki_aliases(set(newdocs))
    # Keep the prior version until ALL new native documents, navigation and assets are ready.
    old=[x for x,_ in previous(db,info['code'])]
    if old:
        disabled=[]
        try:
            for uid,r in db['docs'].items():
                if r['sha'] not in old or uid not in live:continue
                if (live[uid].get('metadata') or {}).get('source_digest')!=r['sha']:raise ValueError('旧版来源不一致')
                for c in api.chunks(uid):
                    if c['is_enabled']:
                        path='chunks/'+uid+'/'+c['id']
                        rev=c.get('content_revision',0)
                        api.call(path,dict(expected_revision=rev,is_enabled=False),'PUT')
                        disabled.append([path,rev])
                r['active']=False
            write(job/'superseded.json',disabled)
        except Exception:
            for path,rev in reversed(disabled):
                api.call(path,dict(expected_revision=rev,is_enabled=True),'PUT')
            raise
        for x in old:db['projects'][x]['active']=False
    saved=ROOT/'archive'/sha
    saved.mkdir(parents=True,exist_ok=True)
    for f in ['original.docx','approval.json','published.json']:
        if not (saved/f).exists():os.link(job/f,saved/f)
    db['projects'][sha]=dict(code=info['code'],title=info['title'],active=True,version=version)
    db['docs'].update(newdocs)
    write(EXPORT/'index.json',archive,0o640)
    write(INDEX,db)
    status(job,'completed',f'已入库 {len(mappings)} 节 · v{version}，Wiki 后台任务可在原生页面查看')


def submit(job,api=None):
    INFLIGHT.add(job.name)
    def go():
        try:
            if api:
                publish(job,api)
            else:
                draft=inspect(job/'original.docx')
                write(job/'draft.json',draft)
                status(job,'review','请核对项目、章节和允许发送的内容')
        except Exception as exc:
            # Do not expose paths, credentials, transport exceptions or source text.
            note=str(exc)[:135] if type(exc) in (ValueError,RuntimeError) else '处理未完成，请检查文档格式或服务状态'
            print('bid job',job.name,'stage',('publish' if api else 'parse'),type(exc).__name__,flush=True)
            status(job,'retry' if api else 'invalid',note)
        finally:INFLIGHT.discard(job.name)
    QUEUE.submit(go)


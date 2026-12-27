"""Read-only local excerpts. Never offer unredacted assets through /files, RAG or MCP."""
from pathlib import Path
import hashlib
import json
import re
from urllib.parse import quote
import requests
import portal

ROOT = Path('/srv/bid-exports')
PREFIX = '/api/v1/sy-bid/'
DOCUMENT = 'application/vnd.openxmlformats-officedocument.wordprocessingml.document'
UUID = r'[0-9a-f]{8}-(?:[0-9a-f]{4}-){3}[0-9a-f]{12}'
ROUTE = re.compile(f'({UUID})/(?:catalog|({UUID})/(?:sections|navigation|([0-9]+(?:[.][0-9]+){{1,8}})/(word|pdf|text)))')


def native(env, path):
    response=portal.call('GET',portal.APP+path,headers={
        'Authorization':env['HTTP_AUTHORIZATION'],'X-Tenant-ID':str(portal.WORKSPACE)})
    if response.status_code!=200:
        return {}
    obj=response.json()
    return obj.get('data',obj)


def content(start, asset, kind, name):
    filename=asset['file']
    if not re.fullmatch(r'[a-f0-9]{64}[.](?:docx|pdf|json)', filename):
        raise ValueError('file')
    file=ROOT/filename
    if file.is_symlink():
        raise ValueError('link')
    buf=file.read_bytes()
    if hashlib.sha256(buf).hexdigest()!=filename.split('.')[0]:
        raise ValueError('digest')
    mime={'word':DOCUMENT,'pdf':'application/pdf','text':'application/json'}[kind]
    headers=[('Content-Type',mime),('Content-Length',str(len(buf))),
             ('Cache-Control','private, no-store'),('X-Content-Type-Options','nosniff'),
             ('Cross-Origin-Resource-Policy','same-origin')]
    if kind=='word':
        headers.append(('Content-Disposition',"attachment; filename*=UTF-8''"+quote(name+'.docx',safe='')))
    start('200 OK',headers)
    return [buf]


# Word numbers are local to the reviewed document. A Markdown heading must
# match both number and title. Body mentions are not navigation boundaries.
HEADING = re.compile(r'^#{1,6}[ \t]+([1-9]\d*(?:\.\d+){1,8})\.?[ \t]*(.*)$',re.MULTILINE)


def navigation(env, kb, uid, items):
    """Map native chunks to registered headings in original character order.

    The native list does not expose context_header. Two adjacent parent
    windows can repeat a heading or move backwards, even across pages.
    """
    from bisect import bisect_right
    if not items:
        raise ValueError('missing outline')
    root = next(iter(items))
    boundaries = {}
    spans = []
    for page in range(1,101):
        rows = native(env, f'chunks/{uid}?page={page}&page_size=100')
        if not isinstance(rows,list):
            raise ValueError('unavailable chunks')
        for c in rows:
            if c['knowledge_id']!=uid or c['knowledge_base_id']!=kb or c['chunk_type']!='text':
                raise ValueError('foreign chunk')
            start,end=c['start_at'],c['end_at']
            if start < 0 or end<=start:
                raise ValueError('invalid range')
            # Repeated table headers may be prepended outside the source range.
            source=c['content'][-(end-start):]
            spans.append((start,end,source,c))
            for match in HEADING.finditer(source):
                number=match[1]
                label=items.get(number,{}).get('info',{}).get('name','')
                expected=label.removeprefix(number).strip()
                known=label and (match[2].strip()==expected or (
                    not match[2].strip() and expected=='（原文未命名）'))
                offset=start+match.start()
                if known:
                    boundaries[offset]=number
                else:
                    boundaries.setdefault(offset,root)
        if len(rows)<100:
            break
    else:
        raise ValueError('too many pages')
    if len({c['id'] for _,_,_,c in spans})!=len(spans):
        raise ValueError('unstable page sequence')
    offsets=sorted(boundaries)
    output=[]
    for start,end,source,c in spans:
        pos=bisect_right(offsets,start)
        numbers=[]
        if pos==len(offsets) or offsets[pos]>=end or source[:offsets[pos]-start].strip():
            numbers.append(boundaries[offsets[pos-1]] if pos else root)
        for idx in range(pos,len(offsets)):
            if offsets[idx]>=end:
                break
            number=boundaries[offsets[idx]]
            if number not in numbers:
                numbers.append(number)
        output.append(dict(id=c['id'],numbers=numbers or [root],
                           anchor=re.sub(r'[\W_]+','',c['content'])[:26]))
    return output


def handle(env,start,ret):
    m=ROUTE.fullmatch(env['PATH_INFO'][len(PREFIX):])
    if not m or env['REQUEST_METHOD']!='GET':
        return ret({},404)
    kb,uid,number,kind=m.groups()
    try:
        # A chat-only viewer or an expired Frappe session must never see an original.
        if not portal.authorize(dict(env,PATH_INFO='/portal/manager')):
            return ret({},403)
        if not (ROOT/'index.json').is_file():
            return ret({},404)
        index=json.loads((ROOT/'index.json').read_text())
        if kb!=index['kb']:
            return ret({},404)
        if uid is None:
            if native(env,'knowledge-bases/'+kb).get('id')!=kb:
                return ret({},403)
            return ret([{'id':k,'title':row['title']} for k,row in index['docs'].items()])
        row=index['docs'].get(uid)
        if not row:
            return ret({},404)
        live=native(env,'knowledge/'+uid)
        meta=live.get('metadata') or {}
        if (live.get('id')!=uid or live.get('knowledge_base_id')!=kb
            or live.get('tenant_id')!=portal.WORKSPACE or live.get('deleted_at')
            or live.get('file_hash')!=row['hash'] or meta.get('source_digest')!=row['source']
            or meta.get('section_id')!=row['key']):
            return ret({},403)
        if not kind:
            listing={'title':row['title'],'project':row['project'],
                     'sections':[entry['info'] for entry in row['items'].values()]}
            if env['PATH_INFO'].endswith('/navigation'):
                listing['chunks']=navigation(env,kb,uid,row['items'])
            return ret(listing)
        entry=row['items'].get(number)
        if not entry:
            return ret({},404)
        return content(start,entry[kind],kind,row['project']+' '+entry['info']['name'])
    except (requests.RequestException,KeyError,TypeError,ValueError,OSError):
        return ret({},503)

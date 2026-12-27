"""A read-time projection. No node/edge mutation, shared vocabulary or change to RAG."""
import re
from insights import key,variants,canonical


def group_graph(payloads,docs,needle):
    group={}
    seen=set()
    for data in payloads:
        for n in data.get('entities') or []:
            name=n['name']
            doc=n['knowledge_id']
            if doc not in docs or n['id'] in seen or key(needle) not in key(name):continue
            seen.add(n['id'])
            row=group.setdefault(key(name),dict(name=canonical(name),labels=[],sources=[],count=0))
            row['count']+=1
            if name not in row['labels']:row['labels'].append(name)
            if doc not in row['sources']:row['sources'].append(doc)
    return sorted(group.values(),key=lambda r:(-len(r['sources']),-r['count'],len(r['name'])))


def wiki_results(pages,docs,needle):
    # Do not group different part numbers on an LLM-supplied alias alone.
    rows={}
    names={key(p['title']):{key(v) for v in p.get('aliases') or []} for p in pages}
    for p in pages:
        if p['page_type'] not in ('entity','concept'):continue
        refs=[uid for uid in p.get('source_refs') or [] if uid in docs]
        if not refs:continue
        name=p['title']
        aliases=p.get('aliases') or []
        if not any(key(needle) in key(v) for v in [name]+aliases):continue
        primary=key(name)
        # Only collapse reciprocally attested variants. Never remove model/role qualifiers.
        short=re.sub(r'(质量控制|质量管理)体系$', r'\1', primary)
        if short!=primary and short in names.get(primary,set()) and primary in names.get(short,set()):
            primary=short
        row=rows.setdefault(primary,dict(name=canonical(name),labels=[],sources=[],count=0))
        row['count']+=1
        for a in [name]+aliases:
            if a not in row['labels']:row['labels'].append(a)
        row['sources']=list(dict.fromkeys(row['sources']+refs))
    return sorted(rows.values(),key=lambda r:(-len(r['sources']),len(r['name'])))


def search(api,index,q):
    live=api.docs()
    docs={uid:d for uid,d in index['docs'].items() if d['active'] and uid in live and (live[uid].get('metadata') or {}).get('content_kind')!='outline'
          and (live[uid].get('metadata') or {}).get('source_digest')==d['sha']}
    aliases=variants(q)
    # Probe the main equipment identifier as well, since native graph lookup is case sensitive.
    for word in re.findall(r'[a-zA-Z]+[0-9-]*\d+|[A-Za-z]{3,}',q):
        if len(aliases)<5:aliases.extend([word,word.upper()])
    aliases=list(dict.fromkeys(aliases))[:6]
    payloads=[api.call(api.base+'/graph-search',{'query':word,'max_nodes':100,'max_source_chunks':50})
              for word in aliases]
    graph=group_graph(payloads,docs,q)
    wiki=wiki_results(api.pages(api.wiki+'/pages','pages'),docs,q)
    hits=api.call(api.base+'/hybrid-search',dict(query_text=' '.join(dict.fromkeys([q,canonical(q)])),match_count=35)) or []
    results={}
    code=bool(re.fullmatch(r'(?=.*[a-zA-Z])(?=.*[0-9])[a-zA-Z0-9 _.-]+',q))
    for rank,h in enumerate(hits):
        uid=h['knowledge_id']
        if uid not in docs or uid in results:continue
        excerpt=h.get('content') or ''
        if code and key(q) not in key(excerpt):continue
        results[uid]=dict(uid=uid,rank=rank,excerpt=excerpt[:235],keywords=[])
    for uid,d in docs.items():
        section_hits=[]
        for no,words in d['terms'].items():
            found=[w for w in words if key(q) in key(w)]
            if found:section_hits.append([no,found[:5]])
        tagged=[t['name'] for t in live[uid].get('tags') or [] if key(q) in key(t['name'])]
        if section_hits or tagged:
            row=results.setdefault(uid,dict(uid=uid,rank=100,excerpt='',keywords=[]))
            row['keywords']=section_hits[:6]
            row['matched_tags']=tagged
    # One best hit from each project first. Only rank actual native or literal section hits.
    queue=sorted(results.values(),key=lambda r:(not r['keywords'],r['rank']))
    first={}
    for r in queue:first.setdefault(docs[r['uid']]['code'],r)
    ordered=list(first.values())+[r for r in queue if r not in first.values()]
    return dict(results=ordered[:16],graph=graph[:20],wiki=wiki[:20],
        clipped=any((p.get('meta') or {}).get('truncated') for p in payloads) or len(graph)>20 or len(wiki)>20,
        titles={uid:d['code']+' · '+d['title'] for uid,d in docs.items()})


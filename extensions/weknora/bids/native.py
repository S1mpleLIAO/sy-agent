"""WeKnora adapters. Changes stay inside the configured library. No chat or DB writes."""
import json
import os
import re
import time
from urllib.parse import quote

import requests
from insights import canonical,key,norm,unique,variants,cleanlabel

WIKI_RULE = '术语去重：统一中英文空格、大小写。IB 作为网络技术使用时写 InfiniBand，K8s 写 Kubernetes，CX-7 写 ConnectX-7。简称写入 aliases，主标题复用库内同名页。设备型号、部件号、设备角色、带宽和服务时限不同请分开记录，不凭别名推断等价。'
GRAPH_RULE = '节点命名统一大小写，中英文边界不留空格，型号内部连字符原样保留。网络中的 IB 使用 InfiniBand，K8s 使用 Kubernetes，CX-7 使用 ConnectX-7。数量、部署位置和响应条件放入属性或关系，保留原文项目和具体型号，不合并不同规格。'


class Native:
    def __init__(self,kb,bearer,origin='http://app:8080'):
        self.kb=kb
        self.base='knowledge-bases/'+kb
        self.wiki='knowledgebase/'+kb+'/wiki'
        self.session=requests.Session()
        self.session.trust_env=False
        self.session.headers.update({'Authorization':bearer,'X-Tenant-ID':os.getenv('WORKSPACE','10000')})
        self.url=origin+'/api/v1/'

    def call(self,path,body=None,method=None,**kwargs):
        r=self.session.request(method or ('POST' if body is not None or 'files' in kwargs else 'GET'),
             self.url+path,json=body,timeout=(6,120),allow_redirects=False,**kwargs)
        if r.status_code>=300:
            raise RuntimeError('WeKnora '+path.split('/')[0]+' 请求失败 '+str(r.status_code))
        response=r.json() if r.content else {}
        return response.get('data',response) if isinstance(response,dict) else response

    def pages(self,path,field=None):
        rows=[]
        for i in range(1,201):
            result=self.call(path+'?page='+str(i)+'&page_size=100')
            batch=(result[field] if field else result) or []
            if not isinstance(batch,list):raise ValueError('分页格式异常')
            rows.extend(batch)
            if (not field and len(batch)<100) or (field and len(rows)>=result['total']) or not batch:return rows
        raise ValueError('文档数量超过本批处理范围')

    def docs(self):
        return {d['id']:d for d in self.pages(self.base+'/knowledge') if d['knowledge_base_id']==self.kb}

    def tags(self):
        return {key(t['name']):t for t in self.pages(self.base+'/tags','data')}

    def bind(self,labels,pool):
        out=[]
        for name in unique(labels):
            if name!='仅目录' and not cleanlabel(name):continue
            k=key(name)
            if k not in pool:
                pool[k]=self.call(self.base+'/tags',dict(name=name,color='#218764',sort_order=len(pool)))
            out.append(pool[k]['id'])
        if not out:raise ValueError('没有可用的章节标签')
        return out

    def configure(self):
        cfg=self.call(self.base)
        if cfg['id']!=self.kb:raise ValueError('库标识不匹配')
        patch={}
        for col,attr,suffix in [('wiki_config','extraction_instructions',WIKI_RULE),
                                ('extract_config','custom_instructions',GRAPH_RULE)]:
            part=dict(cfg[col])
            if suffix not in part.get(attr,''):
                part[attr]=(part.get(attr,'')+' '+suffix).strip()
                patch[col]=part
        if patch:
            self.call(self.base,patch,'PATCH')
            now=self.call(self.base)
            for col in ('wiki_config','extract_config','chunking_config','indexing_strategy','auto_tag_config'):
                if now[col]!=patch.get(col,cfg[col]):raise ValueError('请检查知识库处理设置 '+col)

    def chunks(self,uid):
        rows=self.pages('chunks/'+uid)
        if not rows or any(r['knowledge_id']!=uid or r['knowledge_base_id']!=self.kb for r in rows):
            raise ValueError('原生片段校验失败')
        return sorted(rows,key=lambda x:x['chunk_index'])

    def questions(self,uid,analysis,sections):
        """Link grounded section keywords to native question vectors, leaving source unchanged."""
        rows=self.chunks(uid)
        from collections import defaultdict
        matches=defaultdict(list)
        byno={s['number']:s for s in sections}
        # Reconstruct real character intervals across overlapping child chunks.
        root=sections[0]['number']
        starts={0:root}
        for r in rows:
            if r.get('content_revision'):continue
            start,end=r['start_at'],r['end_at']
            for m in re.finditer(r'^#{2,6}\s+(\d+(?:\.\d+)+)\.?\s*([^\n]*)',r['content'][-(end-start):],re.M):
                if m[1] in byno:
                    starts[start+m.start()]=m[1]
        points=sorted(starts)
        bounds={starts[i]:(i,j)for i,j in zip(points,points[1:]+[10**9])}
        for no,words in analysis['terms'].items():
            if no not in bounds:continue
            left,right=bounds[no]
            for w in words:
                for r in rows:
                    i,j=r['start_at'],r['end_at']
                    if j<=left or i>=right or not r['is_enabled'] or r.get('content_revision'):continue
                    part=r['content'][-(j-i):][max(left-i,0):right-i]
                    if norm(w) in norm(part):
                        matches[r['id']].append((no,w))
                        break
        touched=0
        for r in rows:
            pairs=matches.get(r['id'])
            if not pairs:continue
            words=list(unique(w for no,w in pairs))[:9]
            phrases=[' / '.join(variants(w)) for w in words]
            prompt='本节涉及的技术或服务有哪些？'+'、'.join(phrases)[:380]
            old=next((q for q in (r['metadata'] or {}).get('generated_questions',[]) if q['question'].startswith('本节涉及的技术或服务有哪些？')),None)
            if old and old['question']==prompt:continue
            self.call('chunks/by-id/'+r['id']+'/questions',
                      dict(question_id=old['id'] if old else '',question=prompt),'PUT')
            touched+=1
        return touched

    def wiki_aliases(self,permitted):
        rows=self.pages(self.wiki+'/pages','pages')
        count=0
        for r in rows:
            if (r['page_type'] not in ('concept','entity') or not set(r.get('source_refs') or []) & permitted
                or r.get('last_edit_source')=='user'):continue
            aliases=list(r.get('aliases') or [])
            for val in variants(r['title']):
                if val!=r['title'] and val not in aliases and len(val)<=100: aliases.append(val)
            if aliases!=(r.get('aliases') or []):
                self.call(self.wiki+'/pages/'+quote(r['slug'],safe='/'),
                          {'aliases':aliases,'version':r['version']},'PUT')
                count+=1
        return count

    def notice(self,slug,title,lines,refs):
        body={'slug':slug,'title':title,'content':'\n\n'.join(lines),
              'source_refs':refs,'page_type':'synthesis'}
        existing=next((p for p in self.pages(self.wiki+'/pages','pages') if p['slug']==slug),None)
        if not existing:return self.call(self.wiki+'/pages',body)
        if existing['title']!=title:raise ValueError('Wiki 目录名称冲突')
        return existing

    def wait(self,uid):
        for _ in range(240):
            d=self.call('knowledge/'+uid)
            if d['knowledge_base_id']!=self.kb or d['parse_status']=='failed':
                raise RuntimeError('原生文档处理失败')
            if d['parse_status']=='completed' and not d.get('pending_subtasks_count'):return d
            time.sleep(4)
        raise RuntimeError('后台仍在处理，待完成后重试')


def topics(title,analysis,technical):
    """Prefer concrete purposes over generic response labels. Only infer from evidence."""
    raw=' '.join(w for group in analysis['terms'].values() for w in group)
    basis=title+' '+raw+' '+' '.join(analysis['evidence'].values())
    picked=[]
    if technical:
        for pattern,name in [('InfiniBand|IB[ 交网平]|IB高速','InfiniBand组网'),('GPU服务器','GPU服务器'),
            ('GPU加速模组','GPU加速模组'),('ConnectX|CX-7','高速网卡'),('交换机','高速交换机'),('NVMe','NVMe存储'),('售后|质保服务','售后保障'),
            ('安装调试|系统集成','安装调试'),('巡检','运维巡检'),('算力测试|算力验收|性能压力','性能测试'),
            ('备件先行','备件先行服务'),('培训','技术培训')]:
            if re.search(pattern,basis,re.I):picked.append(name)
        if '服务要求' in title or '服务方案' in title:
            picked=[t for t in picked if t not in ('GPU服务器','GPU加速模组','NVMe存储','高速网卡','高速交换机')]
        if '总体配置' in title:
            picked=['硬件配置清单']+picked
        if '技术要求' in title:
            picked=[t for t in picked if t not in ('售后保障','技术培训')]
        selected=list(unique(picked[:4]+analysis['tags']+picked[4:]))
        # Suppress generic or equivalent suggestions if a more precise tag is already present.
        for broad,specific in [('高速网络','InfiniBand组网'),('集群组网设计','InfiniBand组网'),
             ('硬件清单','硬件配置清单'),('高速网络设备','InfiniBand组网'),('安装调试实施','安装调试'),
             ('存储设备','NVMe存储'),('售后服务','售后保障'),('培训方案','技术培训')]:
            if specific in selected and broad in selected:selected.remove(broad)
        if '技术要求' in title:
            selected=[t for t in selected if t not in ('售后保障','硬件清单','硬件配置清单') and
                      (t!='GPU加速模组' or 'GPU加速模组' in basis)]
        if selected:return selected[:6]
    else:
        for pattern,name in [('资格|供应商|投标人基本','资格响应'),('报价','报价文件'),('合同','合同条款'),
             ('中小企业','中小企业声明'),('本国|国产','国产化'),('业绩','项目业绩'),('制造商','制造商'),
             ('偏离','偏离响应'),('质量保证','质量保证')]:
            if re.search(pattern,title):picked.append(name)
        if picked:return list(unique(picked+[t for t in analysis['tags'] if t in ('资格响应','商务响应')]))[:3]
    return analysis['tags'][:4] or ['技术响应' if technical else '商务响应']


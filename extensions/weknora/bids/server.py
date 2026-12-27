"""Private service on the WeKnora network. Every request must pass the existing manager gate."""
from http.server import BaseHTTPRequestHandler,ThreadingHTTPServer
from pathlib import Path
import hashlib
import json
import os
import re
import secrets
import shutil
import threading
import time
import tempfile
import requests

from lookup import search
from native import Native
from prepare import MAX_BYTES,reviewed,digest_json,sensitive
from pipeline import INDEX,ROOT,INFLIGHT,read,write,status,submit,version_for

LOCK=threading.RLock()
KB=os.environ['BID_KB']
STAGE=ROOT/'stage'
STAGE.mkdir(exist_ok=True)
BASE='/api/v1/sy-bid-intake/'+KB+'/'


class Handler(BaseHTTPRequestHandler):
    def log_message(self,*args):pass

    def reply(self,body,code=200):
        buf=json.dumps(body,ensure_ascii=False).encode()
        self.send_response(code)
        self.send_header('Content-Type','application/json; charset=utf-8')
        self.send_header('Cache-Control','private, no-store')
        self.send_header('Content-Length',str(len(buf)))
        self.end_headers()
        self.wfile.write(buf)

    def do_GET(self):
        try:
            if self.path=='/health':return self.reply({'ok':read(INDEX)['kb']==KB})
            if not self.path.startswith(BASE):return self.reply({},404)
            token=self.headers.get('Authorization','')
            if not token.startswith('Bearer '):return self.reply({},403)
            api=Native(KB,token)
            access=api.session.get('http://wk-procure:9001/portal/manager',timeout=12,allow_redirects=False,
                headers={'X-Sy-Sid':self.headers.get('X-Sy-Sid','')})
            if access.status_code!=200 or not access.json().get('allowed'):return self.reply({},403)
            me=api.call('auth/me')['user']['id']
            if api.call(api.base).get('id')!=KB or read(INDEX)['kb']!=KB:return self.reply({},403)
            action=self.path[len(BASE):]
            length=int(self.headers.get('Content-Length','0'))
            post=self.command=='POST'
            if post and self.headers.get('X-Bid-Action')!='review-v1':return self.reply({},403)
            if action=='upload' and post:return self.upload(length,me)
            if length<0 or length>1024*1024:return self.reply({},413)
            body=json.loads(self.rfile.read(length)) if post and length else {}
            if not isinstance(body,dict):return self.reply({},400)
            if not post and re.fullmatch(r'detail/[a-f0-9-]{36}',action):
                uid=action.split('/')[1]
                item=read(INDEX)['docs'].get(uid)
                if not item:return self.reply({},404)
                live=api.call('knowledge/'+uid)
                if (live.get('knowledge_base_id')!=KB or (live.get('metadata') or {}).get('source_digest')!=item['sha']
                        or live.get('deleted_at')):return self.reply({},403)
                return self.reply(dict(terms=item['terms'],summary=item.get('summary',''),
                    tags=[t['name']for t in live.get('tags') or []],active=item['active']))
            if action=='lookup' and post:
                q=body.get('query','').strip()
                if not 2<=len(q)<=100 or sensitive(q):raise ValueError('请输入 2 至 100 字公开技术词或检索需求')
                return self.reply(search(api,read(INDEX),q))
            if action=='jobs' and not post:
                data=[]
                for path in STAGE.glob('*/status.json'):
                    r=read(path)
                    if r['owner']==me:
                        data.append(r)
                return self.reply(sorted(data,key=lambda r:-r['updated'])[:50])
            m=re.fullmatch(r'([0-9a-f]{32})(?:/(confirm|discard|retry))?',action)
            if not m:return self.reply({},404)
            job=STAGE/m[1]
            with LOCK:
                st=read(job/'status.json')
                if st['owner']!=me:return self.reply({},403)
                if not post and not m[2]:
                    if st['phase']=='review':
                        d=read(job/'draft.json')
                        st.update(draft=d,revision=digest_json(d),version=version_for(read(INDEX),d['code']))
                    return self.reply(st)
                if not post or not m[2] or job.name in INFLIGHT:return self.reply({},409)
                if m[2]=='discard' and st['phase'] in ('review','invalid'):
                    shutil.rmtree(job)
                    return self.reply({'ok':True})
                if m[2]=='confirm' and st['phase']=='review':
                    data=reviewed(read(job/'draft.json'),body)
                    state=read(INDEX)
                    v=version_for(state,data['code'])
                    if body.get('checked') is not True or v!=body.get('version'):
                        return self.reply({'error':'请确认最新项目版本和脱敏范围','version':v},409)
                    if any(read(p).get('sha')==st['sha'] and p.parent!=job and read(p)['phase'] in ('retry','publishing')
                           for p in STAGE.glob('*/status.json')):raise ValueError('相同文件已有任务')
                    write(job/'approval.json',dict(data=data,version=v,digest=digest_json(data),sha=st['sha'],
                                                  approver=me,time=int(time.time())))
                elif m[2]!='retry' or st['phase']!='retry':return self.reply({},409)
                status(job,'publishing','已确认，正在准备原始章节')
                submit(job,api)
                return self.reply(read(job/'status.json'))
        except FileNotFoundError:self.reply({},404)
        except (ValueError,RuntimeError) as ex:self.reply({'error':str(ex)[:130]},400)
        except Exception as ex:
            print('request error',type(ex).__name__,flush=True)
            self.reply({'error':'处理失败，请重新登录或检查服务'},503)

    do_POST=do_GET

    def upload(self,length,owner):
        if not 1<=length<=MAX_BYTES:return self.reply({'error':'请选择 150 MB 以内的 docx 文件'},413)
        with tempfile.NamedTemporaryFile(dir=STAGE) as f:
            sha=hashlib.sha256()
            while length:
                b=self.rfile.read(min(length,1024*1024))
                if not b:raise ValueError('上传未完成')
                f.write(b)
                sha.update(b)
                length-=len(b)
            f.flush()
            code=sha.hexdigest()
            with LOCK:
                db=read(INDEX)
                if code in db['projects']:return self.reply(dict(duplicate=True,**db['projects'][code]))
                for p in STAGE.glob('*/status.json'):
                    row=read(p)
                    if row['sha']==code and row['owner']==owner and row['phase']!='completed':
                        return self.reply(row)
                job=STAGE/secrets.token_hex(16)
                job.mkdir()
                os.link(f.name,job/'original.docx')
                status(job,'parsing','内网解析中，尚未提交到模型',sha=code,owner=owner,id=job.name)
                submit(job)
                return self.reply(read(job/'status.json'))


if __name__=='__main__':
    os.umask(0o077)
    for path in STAGE.glob('*/status.json'):
        r=read(path)
        if r['phase']=='publishing':status(path.parent,'retry','上次任务中断，请登录后继续')
        if r['phase']=='parsing':submit(path.parent)
    ThreadingHTTPServer(('0.0.0.0',9014),Handler).serve_forever()


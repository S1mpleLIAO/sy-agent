"""Narrow Docker endpoint for WeKnora's offline skills. No TCP listener."""
import socket,socketserver,os,sys,http.client,select,re,json
from http.server import BaseHTTPRequestHandler
from urllib.parse import urlsplit,unquote,parse_qs,urlencode
from pathlib import Path
SOCK='/run/wkgate/docker.sock'
BASE='wechatopenai/weknora-sandbox:v0.9.1'
LABEL='com.senyuan.offline-skill'
OWNER=os.getenv('SY_GATE_INSTANCE','1')
ID=r'[a-f0-9]{64}'
SNAP=r'(?:docker.io/)?weknora-skill/[a-z0-9-]+(?::latest)?'
def engine():
    s=socket.socket(socket.AF_UNIX)
    s.settimeout(100)
    s.connect('/var/run/docker.sock')
    return s
def check(b):
    if not b:raise PermissionError
def get(path):
    conn=http.client.HTTPConnection('localhost',timeout=12)
    conn.sock=engine()
    try:
        conn.request('GET',path)
        r=conn.getresponse()
        check(r.status==200)
        return json.load(r)
    finally:conn.close()
def owned(cid):
    check(re.fullmatch(ID,cid))
    check(get('/containers/'+cid+'/json')['Config']['Labels'].get(LABEL)==OWNER)
def base(s):
    if s.removeprefix('docker.io/') in (BASE,'sy-local/tender-office:v1'):return True
    if not re.fullmatch(SNAP,s):return False
    return OWNER=='1' or get('/images/'+s+'/json')['Config']['Labels'].get(LABEL)==OWNER
def params(q,keys):
    return {k:v[0] for k,v in q.items() if k in keys}
def policy(method,path,q,body):
    m=method
    if m in ('HEAD','GET') and path in ('/_ping','/version'):return {},b''
    if m=='GET' and path in ('/containers/json','/images/json'):
        k=LABEL+'='+OWNER if OWNER!='1' or path.startswith('/containers') else 'com.weknora.sandbox.skill-snapshot=true'
        filters=json.loads(q.get('filters',['{}'])[0])
        labels=list(filters.get('label',[]))
        check(all(isinstance(v,str) for v in labels))
        return {'all':'1','filters':json.dumps({'label':labels+[k]})},b''
    if m=='GET' and path.startswith('/images/') and path.endswith('/json') and base(path[8:-5]):return {},b''
    if m=='DELETE' and path.startswith('/images/') and re.fullmatch(SNAP,path[8:]):
        check(base(path[8:]))
        return {'force':'0','noprune':'1'},b''
    if m=='POST' and path=='/containers/create':
        b=json.loads(body);check(base(b['Image']))
        h=b.get('HostConfig') or {}
        check(not (h.get('Privileged') or h.get('Binds') or h.get('Mounts') or h.get('NetworkMode') not in ('none',None)))
        labels=b['Labels'];check(labels.get('com.weknora.sandbox.managed')=='true')
        labels[LABEL]=OWNER
        b={k:v for k,v in b.items() if k in ['Image','Entrypoint','Cmd','WorkingDir','Env','Labels','User']}
        b['HostConfig']=dict(NetworkMode='none',Init=True,CapDrop=['ALL'],CapAdd=['CHOWN','DAC_OVERRIDE','FOWNER','FSETID','SETGID','SETUID','KILL'],
            SecurityOpt=['no-new-privileges'],PidsLimit=128,NanoCpus=1000000000,Memory=1024**3,MemorySwap=1024**3,LogConfig=dict(Type='local',Config={'max-size':'5m','max-file':'2'}))
        return {},json.dumps(b).encode()
    if m=='POST' and path=='/commit':
        c=q['container'][0];owned(c)
        repo=q['repo'][0];check(re.fullmatch(SNAP,repo))
        changes=['LABEL '+LABEL+'='+OWNER,'LABEL com.weknora.sandbox.skill-snapshot=true','LABEL com.weknora.sandbox.skill-snapshot-source='+c]
        return {'repo':repo,'tag':'latest','container':c,'changes':changes},b'{}'
    a=re.fullmatch('/containers/('+ID+')(?:/(json|start|stop|kill|exec|archive|pause|unpause|wait))?',path)
    if a:
        cid,op=a.groups();owned(cid)
        if (m,op) in [('GET','json'),('POST','start'),('POST','pause'),('POST','unpause'),('POST','stop'),('POST','kill'),('POST','wait'),('DELETE',None)]:
            return params(q,{'force','v','t','signal','condition'}),b''
        if op=='archive' and m in ['GET','HEAD','PUT']:return params(q,{'path','copyUIDGID','noOverwriteDirNonDir'}),body
        if op=='exec' and m=='POST':
            b=json.loads(body);check(not b.get('Privileged'))
            return {},json.dumps({k:v for k,v in b.items() if k in ('AttachStdout','AttachStdin','AttachStderr','Tty','Cmd','User','WorkingDir','Env')}).encode()
    ex=re.fullmatch('/exec/('+ID+')/(json|start|resize)',path)
    if ex and (m,ex[2]) in [('GET','json'),('POST','start'),('POST','resize')]:
        owned(get('/exec/'+ex[1]+'/json')['ContainerID'])
        return params(q,{'h','w'}),body
    raise PermissionError
class Gate(BaseHTTPRequestHandler):
    protocol_version='HTTP/1.1'
    def log_message(self,*args):pass
    def run_request(self):
        self.close_connection=True
        target=urlsplit(self.path)
        v,path=re.fullmatch(r'(/v\d+\.\d+)?(/.*)',unquote(target.path)).groups()
        m=self.command
        try:
            n=int(self.headers.get('Content-Length',0));check(0<=n<=40*1024*1024)
            body=self.rfile.read(n)
            if self.headers.get('Transfer-Encoding','').lower()=='chunked':
                parts=[];n=0
                while True:
                    size=int(self.rfile.readline(128).strip(),16)
                    if not size:break
                    n+=size;check(0<size and n<=40*1024*1024)
                    parts.append(self.rfile.read(size));check(self.rfile.read(2)==b'\r\n')
                body=b''.join(parts)
            query,body=policy(m,path,parse_qs(target.query),body)
        except Exception as e:
            print('blocked',m,path[:115],type(e).__name__,flush=True)
            self.send_error(403);return
        full=(v or '')+path+('?'+urlencode(query,doseq=True) if query else '')
        upgrade=path.startswith('/exec/') and path.endswith('/start')
        header='Connection: Upgrade\r\nUpgrade: tcp' if upgrade else 'Connection: close'
        mime='application/x-tar' if path.endswith('/archive') else 'application/json'
        with engine() as dest:
            dest.sendall(f'{m} {full} HTTP/1.1\r\nHost: localhost\r\n{header}\r\nContent-Type: {mime}\r\nContent-Length: {len(body)}\r\n\r\n'.encode()+body)
            peers=[dest,self.connection] if upgrade else [dest]
            while True:
                ready=select.select(peers,[],[],100)[0]
                if not ready:return
                for src in ready:
                    block=src.recv(65536)
                    if not block:
                        if src==dest:return
                        dest.shutdown(socket.SHUT_WR);peers.remove(src)
                    else:(self.connection if src==dest else dest).sendall(block)
    do_HEAD=do_GET=do_POST=do_PUT=do_DELETE=run_request
class Server(socketserver.ThreadingUnixStreamServer):
    daemon_threads=True
Path(SOCK).unlink(missing_ok=True)
with Server(SOCK,Gate) as srv:
    os.chmod(SOCK,0o660)
    srv.serve_forever()

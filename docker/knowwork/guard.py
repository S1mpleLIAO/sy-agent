"""Unix socket adapter for KnowWork. Rebuild every create request from a trusted profile.
No generic forwarding to the engine. No HTTP or published port on the network.
"""
import base64, json, os, re, socket, socketserver, threading
from http.server import BaseHTTPRequestHandler
from urllib.parse import urlsplit, parse_qs, unquote
from types import SimpleNamespace
import docker
from knowwork_server.sandbox.config import SandboxSettings, ContainerPosture
from knowwork_server.sandbox.containers import SandboxKey, container_config
from knowwork_server.sandbox.docker_backend import docker_options
from knowwork_server.hosts.docker_launcher import DockerLauncher, HostPosture, container_name, LABEL
from knowwork_server.hosts.assembly import host_env

OWNER = 'io.senyuan.kw.managed'
SPACE = os.environ['SY_WORKSPACE']
HOST = os.environ['KNOWWORK_PLUGIN_HOST_IMAGE']
NET = os.environ['KNOWWORK_PLUGIN_HOST_NETWORK']
S = SandboxSettings()
POSTURE = ContainerPosture.of(S)
if POSTURE.network_mode != 'none' or POSTURE.egress_network or POSTURE.ssh:
    raise RuntimeError('This policy requires an offline conversation sandbox')
SETTINGS = SimpleNamespace(plugin_host_callback_url='http://api:8001',internal_url='http://api:8001',
                           plugin_host_model_base_url='http://model-gateway:8002/internal/model/v1',
                           host_model_alias=os.environ.get('KNOWWORK_HOST_MODEL_ALIAS','default'))
HOSTS = DockerLauncher(None,HostPosture(image=HOST,network=NET),env=host_env(SETTINGS))
SOCK='/run/sy/engine.sock'
ID=r'[0-9a-f]{64}'
REF=rf'(?:{ID}|kw-sbx-[a-f0-9]{{32}}|kw-plugin-trial-[a-f0-9]{{24}})'
def require(value):
    if not value: raise PermissionError()
def spec(name,body):
    labels=body.get('Labels') or {}
    if body.get('Image')==S.image:
        key=SandboxKey.from_labels(labels)
        require(key and key.workspace_id==SPACE and name==key.name)
        options=docker_options(container_config(key,POSTURE,idle_ttl_seconds=S.idle_ttl_seconds),service_network=None)
        require(labels==options['labels'])
        kind='session'
    elif body.get('Image')==HOST:
        label=labels.get(LABEL+'.label','')
        require(re.fullmatch('[a-zA-Z0-9_-]{1,64}',label) and container_name(label)==name)
        env=dict(i.split('=',1) for i in body['Env'])
        token=env.get('KNOWWORK_HOST_TOKEN','')
        require(re.fullmatch('[a-f0-9]{64}',token))
        options=HOSTS._options(label,token)
        require(labels==options['labels'])
        kind='trial'
    else: raise PermissionError()
    options['labels'][OWNER]=kind
    return options

def stream(source,dest):
    try:
        while buf:=source.recv(65536):dest.sendall(buf)
    except OSError:pass
    finally:
        try:dest.shutdown(socket.SHUT_WR)
        except OSError:pass

class Handler(BaseHTTPRequestHandler):
    protocol_version='HTTP/1.1'
    def log_message(self,*args):pass
    def reply(self,status=204,data=None):
        payload=b'' if data is None else json.dumps(data).encode()
        self.send_response(status)
        self.send_header('Content-Length',str(len(payload)))
        self.send_header('Content-Type','application/json')
        self.send_header('Connection','close')
        self.end_headers()
        if payload:self.wfile.write(payload)
    def owned(self,ref):
        require(re.fullmatch(REF,ref))
        info=self.api.inspect_container(ref)
        require(info['Config']['Labels'].get(OWNER) in ('session','trial'))
        return info
    def dispatch(self):
        self.close_connection=True
        self.connection.settimeout(50)
        parts=urlsplit(self.path)
        path=re.sub(r'^/v\d+[.]\d+/','/',parts.path)
        verb=self.command
        args=parse_qs(parts.query)
        def arg(k):return args.get(k,[''])[0]
        size=int(self.headers.get('Content-Length','0'))
        require(0<=size<=64*1024**2 and not self.headers.get('Transfer-Encoding'))
        raw=self.rfile.read(size)
        def body():return json.loads(raw)
        self.client=docker.DockerClient(base_url='unix:///engine.sock',version='auto',timeout=35)
        self.api=self.client.api
        if (verb,path)==('GET','/version'):return self.reply(200,self.api.version())
        if (verb,path)==('GET','/containers/json'):
            filters=json.loads(arg('filters') or '{}')
            labels=filters.get('label',[])
            require(isinstance(labels,list) and all(isinstance(v,str) and v.startswith('io.knowwork.') for v in labels))
            return self.reply(200,self.api.containers(all=True,filters={'label':[OWNER,*labels]}))
        if (verb,path)==('POST','/containers/create'):
            opts=spec(arg('name'),body())
            ctr=self.client.containers.create(name=arg('name'),**opts)
            return self.reply(201,dict(Id=ctr.id,Warnings=[]))
        m=re.fullmatch(r'/images/(.+)/json',path)
        if verb=='GET' and m:
            image=unquote(m[1])
            require(image in (S.image,HOST))
            return self.reply(200,self.api.inspect_image(image))
        m=re.fullmatch(rf'/containers/({REF})(?:/(json|start|unpause|stop|logs|exec|archive))?',path)
        if m:
            info=self.owned(m[1])
            cid=info['Id']
            action=(verb,m[2])
            trial=info['Config']['Labels'][OWNER]=='trial'
            if action==('GET','json'):return self.reply(200,info)
            if action==('POST','start'):self.api.start(cid);return self.reply()
            if action==('POST','unpause'):self.api.unpause(cid);return self.reply()
            if action==('POST','stop'):self.api.stop(cid,timeout=3);return self.reply()
            if action==('DELETE',None):self.api.remove_container(cid,v=True,force=True);return self.reply()
            if action==('GET','logs'):
                data=self.api.logs(cid,tail=200)[-16384:]
                self.send_response(200)
                self.send_header('Content-Type','application/vnd.docker.raw-stream')
                self.end_headers()
                return self.wfile.write(b'\x01\x00\x00\x00'+len(data).to_bytes(4,'big')+data)
            if action==('PUT','archive'):
                require(not trial or arg('path')=='/plugins')
                self.api.put_archive(cid,arg('path'),raw)
                return self.reply(200,{})
            require(not trial)
            if action==('GET','archive'):
                items,stat=self.api.get_archive(cid,arg('path'))
                self.send_response(200)
                self.send_header('Content-Type','application/x-tar')
                self.send_header('X-Docker-Container-Path-Stat',base64.b64encode(json.dumps(stat).encode()).decode())
                self.send_header('Connection','close')
                self.end_headers()
                for item in items:self.wfile.write(item)
                return
            if action==('POST','exec'):
                cfg=body()
                result=self.api.exec_create(cid,cfg['Cmd'],stdin=bool(cfg.get('AttachStdin')),stdout=True,stderr=True,
                      user=cfg.get('User') or '',workdir=cfg.get('WorkingDir'),environment=cfg.get('Env'))
                return self.reply(201,result)
        m=re.fullmatch(rf'/exec/({ID})/(json|start)',path)
        if m:
            item=self.api.exec_inspect(m[1])
            require(self.owned(item['ContainerID'])['Config']['Labels'][OWNER]=='session')
            if (verb,m[2])==('GET','json'):return self.reply(200,item)
            if (verb,m[2])==('POST','start'):
                upstream=self.api.exec_start(m[1],socket=True)
                sock=getattr(upstream,'_sock',upstream)
                try:
                    self.send_response(101)
                    self.send_header('Connection','Upgrade')
                    self.send_header('Upgrade','tcp')
                    self.send_header('Content-Type','application/vnd.docker.raw-stream')
                    self.end_headers()
                    self.connection.settimeout(None)
                    sock.settimeout(None)
                    threading.Thread(target=stream,args=(self.connection,sock),daemon=True).start()
                    stream(sock,self.connection)
                finally:upstream.close()
                return
        raise PermissionError()
    def request_api(self):
        try:self.dispatch()
        except docker.errors.NotFound:self.reply(404,{'message':'not found'})
        except (OSError,docker.errors.DockerException,ValueError,KeyError,TypeError) as exc:
            code=403 if isinstance(exc,PermissionError) else getattr(exc,'status_code',None) or 400
            print(self.command,type(exc).__name__,code,flush=True)
            self.reply(code,{'message':'operation unavailable'})
        finally:
            if hasattr(self,'client'):self.client.close()
    do_GET=do_POST=do_DELETE=do_PUT=request_api

if __name__=='__main__':
    if os.path.exists(SOCK):os.unlink(SOCK)
    os.umask(0o077)
    with socketserver.ThreadingUnixStreamServer(SOCK,Handler) as server:server.serve_forever()

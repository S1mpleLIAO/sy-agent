import requests,base64,json,sys,os
from pathlib import Path as P
from urllib.parse import parse_qs,urlsplit,urljoin
b=os.environ.get('SY_WK_ORIGIN','http://127.0.0.1:18386')+'/api/v1/'

admin=P('../admin')
def session():
 s=requests.Session();s.trust_env=False;return s
def req(path,data=None,token=None,method=None,raw=False,**kw):
 r=session().request(method or ('POST' if data is not None or 'files' in kw else 'GET'),b+path,json=data,headers={'Authorization':'Bearer '+token} if token else {},timeout=150,**kw)
 if raw:return r
 if not r.ok:
  (admin/'last-fail').write_bytes(r.content)
  raise RuntimeError((path,r.status_code))
 d=r.json() if r.content else {}
 return d.get('data',d) if isinstance(d,dict) else d
def login():
 e,p=(admin/'login.txt').read_text().strip().splitlines()[:2]
 d=req('auth/login',dict(email=e,password=p))
 return d['token']

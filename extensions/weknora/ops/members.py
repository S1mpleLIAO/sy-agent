"""Reconcile explicitly mapped buyers. Never demote/remove manually managed members."""
import json,os,sys,subprocess,hashlib,fcntl,time,tempfile
from pathlib import Path
from member_api import admin,login,req
os.umask(0o077)
cfg=json.loads(Path('roles/procurement/role.json').read_text())
if cfg['member_role'] != 'viewer' or cfg['tenant'] != 10000 or cfg['role'] != '森远采购员':
    raise ValueError('Unknown procurement mapping')
statefile=admin/'managed-viewers.json'
lock=(admin/'sync.lock').open('a')
fcntl.flock(lock,fcntl.LOCK_EX)
def roster():
    src="""import frappe,json
frappe.init(site='procurement.localhost')
frappe.connect()
names=frappe.get_all("Has Role",filters={"parenttype":"User","role":%r},pluck="parent")
print(json.dumps([u.email.lower() for u in frappe.get_all('User',filters={'enabled':1,'name':['in',names]},fields=['name','email']) if u.name not in ('Administrator','Guest') and u.email] if names else []))"""%cfg['role']
    r=subprocess.run(['docker','exec','-i','-w','/home/frappe/frappe-bench/sites','sy-agent-backend-1','/home/frappe/frappe-bench/env/bin/python'],input=src,text=True,capture_output=True,timeout=20,check=True)
    return set(json.loads(r.stdout.strip().splitlines()[-1]))
def persist():
    tmp=statefile.with_suffix('.new')
    tmp.write_text(json.dumps(managed))
    os.replace(tmp,statefile)
managed=json.loads(statefile.read_text()) if statefile.exists() else {}
wanted=roster()
if not wanted and not managed:sys.exit()
# Keep a short-lived service session only in root-owned volatile storage.
cache=Path('/run/sy-wk-members.token')
def new_session():
    t=login()
    with tempfile.NamedTemporaryFile('w',dir=cache.parent,delete=False) as tmp:
        tmp.write(t)
    os.replace(tmp.name,cache)
    return t
owner=cache.read_text() if cache.exists() and 0<=time.time()-cache.stat().st_mtime<1800 else new_session()
url='tenants/%s/members'%cfg['tenant']
people={}
for page in range(1,501):
    path=url+'?page='+str(page)+'&page_size=100'
    response=req(path,token=owner,raw=True)
    if response.status_code in (401,403):
        owner=new_session()
        response=req(path,token=owner,raw=True)
    response.raise_for_status()
    d=response.json()['data']
    for u in d['members']:people[u['email'].lower()]=u
    if len(people)>=d['total']:break
else:raise RuntimeError('incomplete member list')
failed=False
for email,uid in list(managed.items()):
    if email in wanted:continue
    m=people.get(email)
    if m and m['role']=='viewer' and m['user_id']==uid:
        r=req(url+'/'+uid,token=owner,method='DELETE',raw=True)
        if not r.ok:
            failed=True;continue
    del managed[email];persist()
for email in sorted(wanted):
    if email in people:continue
    r=None
    try:
        body=dict(email=email,role=cfg['member_role'])
        r=req(url,body,owner,raw=True)
        if r.status_code==404:
            name='sy-'+hashlib.sha256(email.encode()).hexdigest()[:16]
            create=req('system/admin/users/create',dict(email=email,username=name),owner,raw=True)
            if not create.ok:raise ValueError('provision failed')
            r=req(url,body,owner,raw=True)
        if not r.ok:raise ValueError('assign failed')
        row=r.json()['data']
        managed[email]=row['user_id']
        persist()
    except Exception as e:
        print('membership failed',type(e).__name__,getattr(r,'status_code',None),flush=True)
        failed=True
if failed:sys.exit(1)

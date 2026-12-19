"""整批锁定、核对版本及条件，在同一事务里记录每一行。"""
import frappe
from frappe.utils import now
from senyuan.lifecycle import phase

def archive_group(revisions, *, reasons=None, note=''):
    if not isinstance(revisions,dict) or not 1<=len(revisions)<=5000 or any(not isinstance(k,str) or not k or len(k)>140 for k in revisions):
        frappe.throw('请勾选 1 至 5000 条记录。')
    # Only the server-side cutoff migration supplies reasons; the API cannot set them.
    cutoff=reasons is not None
    actor=frappe.session.user
    action='历史归档' if cutoff else '批量审核归档'
    ids=sorted(revisions)
    batch=frappe.generate_hash(length=20)
    locked=[]
    for start in range(0,len(ids),300):
        locked.extend(frappe.db.sql("""select name,modified,ledger_status,order_state,arrival_state,payment_state,invoice_state,
            approved_by,approved_at,archive_method,archived_at from `tabSY Ledger` where name in %s order by name for update""",
            (tuple(ids[start:start+300]),),as_dict=True))
    if len(locked)!=len(ids):frappe.throw('部分台账不存在，请刷新后重新核对。')
    ts=now()
    updates={}
    logs=[]
    for d in locked:
        if str(d.modified)!=revisions[d.name] or d.ledger_status=='已归档' or phase(d)!=d.ledger_status:
            frappe.throw('台账 '+d.name+' 已变更或已归档，本批未提交，请刷新。')
        if not cutoff and d.ledger_status!='待审核':
            frappe.throw('台账 '+d.name+' 尚未满足审核要求，本批未提交。')
        reason=reasons[d.name] if cutoff else note
        values=dict(ledger_status='已归档',prior_status=d.ledger_status,archive_method=action,archive_basis=reason,archived_at=ts,archived_by=actor)
        if not cutoff:values.update(approved_by=actor,approved_at=ts)
        updates[d.name]=values
        logs.append((frappe.generate_hash(length=26),actor,ts,ts,actor,0,0,d.name,actor,action,'台账状态',d.ledger_status,'已归档',reason,batch))
    frappe.db.bulk_update('SY Ledger',updates,chunk_size=150,modified=ts,modified_by=actor)
    frappe.db.bulk_insert('SY Ledger Change',fields=['name','owner','creation','modified','modified_by','docstatus','idx','ledger','operator_id','action_type','field_label','before_value','after_value','reason','event_id'],values=logs,chunk_size=250)
    if frappe.db.count('SY Ledger Change',{'event_id':batch})!=len(ids):
        frappe.throw('归档日志校验失败，本批未提交。')
    return dict(count=len(ids),batch=batch)


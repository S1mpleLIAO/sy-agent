"""Executed over stdin in the backend container. Credentials never appear on the CLI."""
import json
from pathlib import Path
import sys
import os
import hashlib

import frappe

site='procurement.localhost'
cfg=json.load(sys.stdin)
op=cfg['op']
if op=='install':
    from frappe.commands.site import new_site
    new_site.main(args=['--mariadb-user-host-login-scope','%','--db-root-password',cfg['root'],
                    '--admin-password',cfg['password'],'--db-type','mariadb','--set-default',site],
                  prog_name='new-site')
    raise SystemExit(0)

frappe.init(site=site)
frappe.connect()
frappe.set_user('Administrator')
try:
    if op=='localize':
        from frappe.desk.page.setup_wizard.setup_wizard import setup_complete
        if not frappe.is_setup_complete():
            setup_complete(dict(country='China',currency='CNY',timezone='Asia/Shanghai',language='中文',
                                enable_telemetry=0,allow_recording_first_session=0))
        frappe.db.set_value('Language','zh','enabled',1)
        for name in ('Administrator','Guest'):
            frappe.db.set_value('User',name,'language','zh')
        for k,v in (('language','zh'),('time_zone','Asia/Shanghai'),('enable_telemetry',0)):
            frappe.db.set_single_value('System Settings',k,v)
        if frappe.get_meta('Website Settings').has_field('disable_signup'):
            frappe.db.set_single_value('Website Settings','disable_signup',1)
        frappe.clear_cache()
    elif op=='client':
        app='森远 KnowWork 管理后台'
        name=frappe.db.exists('OAuth Client',{'app_name':app})
        if not name:
            doc=frappe.get_doc(dict(doctype='OAuth Client',app_name=app,scopes='sy_knowwork_login',
                grant_type='Authorization Code',response_type='Code',allowed_roles=[{'role':'System Manager'}],
                skip_authorization=1,default_redirect_uri=cfg['callback'],redirect_uris=cfg['callback'],
                token_endpoint_auth_method='Client Secret Post',client_secret=cfg['secret']))
            doc.insert(ignore_permissions=True)
            name=doc.name
        client=frappe.get_doc('OAuth Client',name)
        if client.client_secret!=cfg['secret'] or client.default_redirect_uri!=cfg['callback'] or not client.user_has_allowed_role('Administrator'):
            raise ValueError('OAuth 客户端冲突')
        print('SY_RESULT '+json.dumps({'client':name}))
    elif op=='discovery':
        tag=hashlib.sha256(cfg['token'].encode()).hexdigest()
        if cfg['enable']:
            frappe.cache.set_value('sy:discovery:'+tag,1,expires_in_sec=120)
        else:
            frappe.cache.delete_value('sy:discovery:'+tag)
    elif op=='verify':
        if not set(cfg['apps'])<=set(frappe.get_installed_apps()) or not frappe.is_setup_complete():
            raise ValueError('站点或应用初始化未完成')
        if not frappe.db.exists('Role','森远采购员'):
            raise ValueError('采购角色缺失')
        print('SY_RESULT '+json.dumps({n:frappe.db.count(n) for n in ['SY Plan','SY Ledger','SY Ledger Change']}))
    else:
        raise ValueError('未知初始化步骤')
    frappe.db.commit()
finally:
    frappe.destroy()

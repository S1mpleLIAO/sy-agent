"""Executed over stdin in the backend container. Credentials never appear on the CLI."""
import json
from pathlib import Path
import sys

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
    if op=='portal':
        from senyuan.wk_portal import install_role
        install_role()
    elif op=='localize':
        from senyuan.wk_portal import install_role
        install_role()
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
    elif op=='clients':
        import secrets
        t={}
        callbacks=[('WeKnora 登录','openid','/api/v1/auth/oidc/callback'),
                   ('WeKnora 采购工具','mcp','/api/v1/mcp-oauth/callback')]
        for title,scope,path in callbacks:
            cb=cfg['origin']+path
            allowed=['森远采购员','System Manager']
            if scope=='openid':allowed.append('森远智能体管理员')
            name=frappe.db.exists('OAuth Client',{'app_name':title})
            if name:
                doc=frappe.get_doc('OAuth Client',name)
            else:
                doc=frappe.get_doc(dict(doctype='OAuth Client',app_name=title,scopes=scope,
                    grant_type='Authorization Code',response_type='Code',
                    allowed_roles=[dict(role=k) for k in allowed],
                    skip_authorization=1,default_redirect_uri=cb,redirect_uris=cb,
                    token_endpoint_auth_method='Client Secret Post',client_secret=secrets.token_hex(28)))
                doc.insert(ignore_permissions=True)
            if doc.scopes!=scope or doc.default_redirect_uri!=cb or not doc.user_has_allowed_role('Administrator'):
                raise ValueError('OAuth 客户端配置冲突')
            t[scope]=[doc.client_id,doc.client_secret]
        p=Path(frappe.get_site_path('private','wk-connector.json'))
        if not p.exists():
         p.write_text(json.dumps(dict(secret=secrets.token_hex(34),client=t['mcp'][0])))
         p.chmod(0o600)
        connector=json.loads(p.read_text())
        assert connector['client']==t['mcp'][0]
        print('SY_RESULT '+json.dumps(dict(t,shared=connector['secret'],email=frappe.db.get_value('User','Administrator','email'))))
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

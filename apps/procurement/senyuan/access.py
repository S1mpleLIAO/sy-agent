import frappe

def permitted(*args, **kwargs):
    return frappe.session.user != 'Guest' and (frappe.session.user == 'Administrator' or '森远采购员' in frappe.get_roles())

def check():
    if not permitted():
        frappe.throw('此账号没有采购权限，请联系管理员。', frappe.PermissionError)

def install_role():
    from .wk_portal import install_role as install_manager_role
    install_manager_role()
    if not frappe.db.exists('Role','森远采购员'):
        frappe.get_doc(dict(doctype='Role',role_name='森远采购员',desk_access=1)).insert(ignore_permissions=True)


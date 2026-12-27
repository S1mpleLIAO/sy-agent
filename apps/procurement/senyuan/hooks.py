app_name = 'senyuan'
app_title = '森远采购'
app_publisher = '森远'
app_description = '采购计划和采购台账'
app_email = 'admin@senyuan.local'
app_license = 'Proprietary'
app_home = '/procurement'
after_install = 'senyuan.services.assignment.seed'
before_install = 'senyuan.access.install_role'
add_to_apps_screen = [dict(name=app_name,title=app_title,logo='/assets/senyuan/logo.svg',route=app_home,has_permission='senyuan.access.permitted',sequence_id=1)]

extend_bootinfo = ['senyuan.wk_portal.extend_bootinfo']
on_logout = 'senyuan.wk_portal.on_logout'
after_migrate = ['senyuan.wk_portal.install_role']

before_request = ['senyuan.weknora.early']
auth_hooks = ['senyuan.weknora.late']

doc_events = {
    "User": {
        "on_update": "senyuan.wk_membership.on_user_change",
        "on_trash": "senyuan.wk_membership.on_user_change",
        "after_rename": "senyuan.wk_membership.on_user_change",
    }
}

# Keep user selections across bench clear-cache. Never retain approvals or original files here.
persistent_cache_keys = ["sy:wk:draft:*"]

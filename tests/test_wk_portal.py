"""Regression tests for the Frappe Desk + WeKnora session boundary."""
import importlib.util
import os
from pathlib import Path
import sys
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

ROOT = Path(__file__).resolve().parents[1]


def module(path):
    spec = importlib.util.spec_from_file_location("test_target", ROOT/path)
    target = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(target)
    return target


class DeskTest(unittest.TestCase):
    def setUp(self):
        self.f = f = Mock()
        f.whitelist = lambda **kw: lambda fn: fn
        f.conf = {"sy_weknora_origin": "https://wk.example.org"}
        f.session.user = "person"
        f.db.get_value.return_value = SimpleNamespace(enabled=True, email="test@example.org")
        f.get_all.return_value = []
        with patch.dict(sys.modules, {"frappe": f}):
            self.desk = module("apps/procurement/senyuan/wk_portal.py")

    def test_tile_idempotent_and_removed_on_downgrade(self):
        boot = {"app_data": [{"app_name": "senyuan"}]}
        self.f.get_all.return_value = [self.desk.MANAGER]
        self.desk.extend_bootinfo(boot)
        self.desk.extend_bootinfo(boot)
        self.assertEqual(len(boot["app_data"]), 2)
        self.assertEqual(boot["app_data"][1]["app_route"], "https://wk.example.org/sy-console")
        self.assertFalse(self.desk.permissions()["buyer"])
        self.f.get_all.return_value = [self.desk.BUYER]
        self.desk.extend_bootinfo(boot)
        self.assertEqual(boot["app_data"], [{"app_name": "senyuan"}])

    def test_admin_and_disabled_account(self):
        self.f.session.user = "Administrator"
        self.assertTrue(self.desk.permissions()["manager"])
        self.assertTrue(self.desk.permissions()["buyer"])
        self.f.db.get_value.return_value.enabled = False
        self.assertIsNone(self.desk.permissions())
        self.f.session.user = "Guest"
        self.assertIsNone(self.desk.permissions())

    def test_only_login_client_receives_role_once(self):
        f, desk = self.f, self.desk
        f.db.exists.side_effect = lambda doctype, filters: (
            True if doctype == "Role" else "login" if filters["scopes"] == "openid" else None)
        client = f.get_doc.return_value
        client.allowed_roles = [SimpleNamespace(role=desk.BUYER)]
        client.append.side_effect = lambda _, row: client.allowed_roles.append(SimpleNamespace(**row))
        desk.install_role()
        desk.install_role()
        client.save.assert_called_once()
        self.assertEqual([x.role for x in client.allowed_roles], [desk.BUYER, desk.MANAGER])
        for call in f.db.exists.call_args_list:
            if call.args[0] == "OAuth Client":
                self.assertEqual(call.args[1]["scopes"], "openid")
                self.assertEqual(call.args[1]["app_name"], "WeKnora 登录")

    def test_malformed_origin_not_in_desk(self):
        self.f.session.user = "Administrator"
        self.f.conf["sy_weknora_origin"] = "https://wk.example.org/unexpected"
        boot = {"app_data": []}
        self.desk.extend_bootinfo(boot)
        self.assertEqual(boot["app_data"], [])


class GateTest(unittest.TestCase):
    def setUp(self):
        with patch.dict(os.environ, WK_SY_KEY="test", SY_FRAPPE_ORIGIN="https://desk.example.org"):
            self.p = p = module("extensions/weknora/portal.py")
        self.user = {"is_active": True, "email": "test@example.org"}
        self.member = {"tenant_id": 10000, "role": "admin"}
        self.access = dict(manager=True, buyer=False, email=self.user["email"])
        p.frappe_grant = Mock(return_value=self.access)
        p.call = Mock()
        p.call.return_value.status_code = 200
        p.call.return_value.json.return_value = {"data": {"user": self.user, "memberships": [self.member]}}
        self.env = {"PATH_INFO": "/portal/manager", "HTTP_AUTHORIZATION": "Bearer test"}

    def test_management_requires_both_roles_and_same_person(self):
        self.assertTrue(self.p.authorize(self.env))
        self.access["email"] = "other@example.org"
        self.assertFalse(self.p.authorize(self.env))
        self.access["email"] = self.user["email"]
        self.member["role"] = "viewer"
        self.assertFalse(self.p.authorize(self.env))
        self.member["role"] = "admin"
        self.access["manager"] = False
        self.assertFalse(self.p.authorize(self.env))
        self.access["manager"] = True
        self.member["tenant_id"] += 1
        self.assertFalse(self.p.authorize(self.env))

    def test_supports_chat_and_personal_mcp_only(self):
        self.access.update(manager=False, buyer=True)
        self.member["role"] = "viewer"
        for path in ("entry", "page", "manager"):
            self.env.update(PATH_INFO="/portal/" + path, HTTP_X_SY_SID="test")
            self.assertFalse(self.p.authorize(self.env))
        for route, method, allowed in [
            ("agents", "GET", True), ("mcp-services/one/oauth/status", "GET", True),
            ("mcp-services/one/metadata/refresh", "POST", True), ("agents/a", "PATCH", False),
            ("skills/catalog", "GET", False), ("mcp-services/one/tool-approvals", "GET", False),
            ("tenants/10000/members", "GET", False), ("models", "POST", False)
        ]:
            self.env.update(PATH_INFO="/portal/api", HTTP_X_SY_RESOURCE="/api/v1/"+route,
                            HTTP_X_SY_METHOD=method)
            self.assertEqual(self.p.authorize(self.env), allowed, route)

    def test_only_reserved_native_owner_can_log_in_independently(self):
        self.p.frappe_grant.return_value = None
        self.assertFalse(self.p.authorize(self.env))
        self.member["role"] = "owner"
        self.p.reserved = Mock(return_value=True)
        self.assertFalse(self.p.authorize(self.env))
        self.user["is_system_admin"] = True
        self.assertTrue(self.p.authorize(self.env))
        self.p.reserved.return_value = False
        self.assertFalse(self.p.authorize(self.env))

    def test_invalid_expired_and_unavailable_sessions(self):
        response = lambda _, status: status
        self.p.call.return_value.status_code = 401
        self.assertEqual(self.p.handle(self.env, response), 401)
        self.p.call.side_effect = self.p.requests.Timeout()
        self.assertEqual(self.p.handle(self.env, response), 403)
        self.env.pop("HTTP_AUTHORIZATION")
        self.assertEqual(self.p.handle(self.env, response), 403)
        self.env.update(PATH_INFO="/portal/logout", REQUEST_METHOD="POST")
        self.assertEqual(self.p.handle(self.env, response), 403)

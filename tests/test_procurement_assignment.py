"""Business assignment, independent of Frappe access rules."""
import sys
from types import SimpleNamespace as Obj
from unittest import TestCase
from unittest.mock import patch

import test_procurement as fixture

with patch.dict(sys.modules, {"frappe":fixture.frappe,"frappe.sessions":fixture.frappe.sessions}):
    from senyuan.services import assignment


class AssignmentTests(TestCase):
    def setUp(self):
        self.groups = [
            Obj(name="液压类", source_label="液压", plan_prefix="YY"),
            Obj(name="模拟组", source_label="模拟", plan_prefix="TEST"),
        ]

    def test_no_guessing_when_two_signals_disagree(self):
        self.assertEqual(assignment.infer("液压", "", self.groups), "液压类")
        self.assertEqual(assignment.infer("", "yy-5", self.groups), "液压类")
        self.assertEqual(assignment.infer("模拟", "YY-5", self.groups), "")
        self.assertEqual(assignment.infer("不明确", "YY1-5", self.groups), "")
        self.assertEqual(assignment.infer("液压类", "YY-5", self.groups), "液压类")

    def test_default_can_be_overridden_and_existing_rows_stay_put(self):
        active = Obj(enabled=1, default_purchaser="buyer1")
        with patch.object(assignment, "categories", return_value=self.groups), \
             patch.object(assignment.frappe, "db", Obj(get_value=lambda *a, **k: active), create=True), \
             patch.object(assignment, "eligible", side_effect=lambda user: user in {"buyer1", "buyer2"}):
            initial = assignment.resolve({}, "液压", "YY-1")
            self.assertEqual(initial, {"purchase_category":"液压类", "purchaser":"buyer1"})
            active.default_purchaser = "buyer2"
            self.assertEqual(assignment.resolve({}, current=initial), initial)
            self.assertEqual(assignment.resolve({}, "液压")["purchaser"], "buyer2")
            self.assertIsNone(assignment.resolve({"buyer":""}, "液压")["purchaser"])
            self.assertIsNone(assignment.resolve({"purchaseCategory":""}, "液压")["purchase_category"])
            with self.assertRaises(ValueError):
                assignment.resolve({"buyer":"Guest"}, "液压")
            active.enabled = 0
            with self.assertRaises(ValueError):
                assignment.resolve({"purchaseCategory":"液压类"})

    def test_link_keeps_previous_owner(self):
        plan = Obj(purchase_category="液压类", purchaser="buyer1")
        prior = Obj(purchase_category="", purchaser="buyer2")
        with patch.object(assignment.frappe, "db", Obj(get_value=lambda *a: True), create=True):
            changes = assignment.inherit(plan, prior, fill_only=True)
        self.assertEqual(changes, [("采购类别", None, "液压类")])
        self.assertEqual(prior.purchaser, "buyer2")

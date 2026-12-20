"""Exercise real MCP proposals, balances and supplier matching against an offline Frappe boundary."""

import sys
import unittest
from pathlib import Path
from types import ModuleType, SimpleNamespace as Record
from unittest.mock import patch


class AssistantScope(unittest.TestCase):
    def setUp(self):
        self.offers = {}
        self.ledger = []
        self.plan = Record(
            name="YY-900001", modified="v1", plan_date="2026-01-01", check_permission=lambda p: None,
            items=[
                Record(
                    name=f"ROW-{n}", line_number=n, item_title=f"样件{n}", request_qty=10,
                    unit_label="件", specification="A", product_code=f"QA{n}", plan_note="",
                    planned_date="2026-01-02",
                )
                for n in [1, 2, 7]
            ],
        )

        def reject(msg):
            raise ValueError(msg)

        frappe = ModuleType("frappe")
        frappe.whitelist = lambda **kw: lambda fn: fn
        frappe.session = Record(user="Administrator", sid="offline")
        frappe.sessions = ModuleType("frappe.sessions")
        frappe.utils = ModuleType("frappe.utils")
        frappe.utils.today = frappe.utils.now = lambda: "2026-01-01"
        frappe.utils.file_manager = Record(save_file=lambda *a, **kw: self.fail("unexpected write"))
        frappe.throw = reject
        frappe.parse_json = lambda d: d
        frappe.has_permission = lambda *args, **kw: True
        frappe.db = Record(get_value=lambda *args: True)
        frappe.get_doc = lambda dt, no: {("SY Plan", self.plan.name): self.plan}[dt, no]
        frappe.get_list = lambda dt, **kw: self.ledger if "source_line" in kw["fields"] else []
        frappe.cache = Record(set_value=lambda k, v, **kw: self.offers.update({k: v}))
        self.enterContext(patch.object(sys, "path", [str(Path(__file__).resolve().parents[1] / "apps/procurement"), *sys.path]))
        self.enterContext(patch.dict(sys.modules, {
            "frappe": frappe, "frappe.sessions": frappe.sessions,
            "frappe.utils": frappe.utils, "frappe.utils.file_manager": frappe.utils.file_manager,
        }))
        from senyuan import dialog, native, sourcing

        self.generate = native.build_ledger
        self.dialog = dialog
        self.candidates = self.enterContext(patch.object(sourcing, "candidates", wraps=sourcing.candidates))
        self.pick = {"line": 2, "rows": [{"vendor": "样例甲"}]}

    def offer(self, response):
        self.assertIs(response["submitted"], False)
        self.assertIn("card", response)
        return self.offers[self.dialog.cache_name("offer", response["card"].removeprefix("SYD-"))]

    def allocate(self, qty):
        self.ledger.append(Record(
            source_line="ROW-2", sy_parent_line=None, purchased_qty=qty, sy_waived=0,
            name="DEMO", plan=self.plan.name, modified="v2", order_state="已下单", ledger_status="进行中",
        ))

    def test_assignment_alone_limits_candidates_model_and_initial_card(self):
        self.allocate(3)
        result = self.generate(dict(no=self.plan.name, assignments=[self.pick]))
        self.assertEqual([l.line_number for l in self.candidates.call_args.args[1]], [2])
        self.assertEqual(result["count"], 1)
        self.assertEqual([(r["line"], r["remaining"]) for r in result["first"]], [(2, "7")])
        offer = self.offer(result)
        self.assertEqual(offer["numbers"], [2])
        self.assertTrue(offer.get("adjustOnly"))
        self.assertEqual(offer.get("rev"), "v1")
        self.assertEqual(offer["picks"], [dict(line="2", rows=[dict(vendor="样例甲", qty="")], link="")])

    def test_explicit_scope_can_include_other_rows_and_a_link(self):
        result = self.generate(dict(no=self.plan.name, numbers=[2, "7"], assignments=[dict(line=7, link="TZ-D")]))
        self.assertEqual([r["line"] for r in result["first"]], [2, 7])
        offer = self.offer(result)
        self.assertEqual(offer["numbers"], [2, 7])
        self.assertFalse(offer.get("adjustOnly"))
        self.assertEqual(offer["picks"], [dict(line="7", rows=[], link="TZ-D")])

    def test_unscoped_request_keeps_all_remaining_lines(self):
        self.allocate(10)
        result = self.generate(dict(no=self.plan.name))
        self.assertEqual([r["line"] for r in result["first"]], [1, 7])
        self.assertFalse(self.offer(result)["picks"])

    def test_completed_assignment_never_falls_back_to_other_lines(self):
        self.allocate(10)
        result = self.generate(dict(no=self.plan.name, assignments=[self.pick]))
        self.assertEqual(result["count"], 0)
        self.assertEqual(self.offer(result)["kind"], "allocated")
        self.candidates.assert_not_called()

    def test_completed_scope_replaces_any_previous_approval_with_a_stop_card(self):
        previous = self.generate(dict(no=self.plan.name))
        self.allocate(10)
        result = self.generate(dict(no=self.plan.name, numbers=[2]))
        self.assertEqual(result["count"], 0)
        self.assertIn("card", result, "a chat review needs a signal to disable the previous ticket")
        self.assertNotEqual(result["card"], previous["card"])
        stop = self.offer(result)
        self.assertEqual((stop["kind"], stop["no"]), ("allocated", self.plan.name))
        self.assertNotIn("ticket", stop)

    def test_quantity_must_be_omitted_or_positive(self):
        for qty in [0, False, True, None, "", "0", "0.000000", -1, "1.0000001", "3件"]:
            with self.subTest(qty=qty), self.assertRaises(ValueError):
                self.generate(dict(no=self.plan.name, assignments=[
                    dict(line=2, rows=[dict(vendor="样例甲", qty=qty)])
                ]))
        self.assertFalse(self.offers)
        self.candidates.assert_not_called()

    def test_accepted_positive_quantities_preserve_the_number(self):
        for qty, expected in [(1, "1"), (0.000001, "0.000001"), ("0.000001", "0.000001")]:
            with self.subTest(qty=qty):
                result = self.generate(dict(no=self.plan.name, assignments=[
                    dict(line=2, rows=[dict(vendor="样例甲", qty=qty)])
                ]))
                self.assertEqual(self.offer(result)["picks"][0]["rows"][0]["qty"], expected)

    def test_mixed_completed_and_pending_assignments_require_a_new_scope(self):
        self.allocate(10)
        with self.assertRaises(ValueError):
            self.generate(dict(no=self.plan.name, assignments=[self.pick, dict(line=7, link="TZ-D")]))
        self.assertFalse(self.offers)
        self.candidates.assert_not_called()

    def test_invalid_scope_cannot_issue_offer_or_match_other_lines(self):
        for case in [
            {"numbers": []}, {"numbers": None}, {"numbers": "2"}, {"numbers": [2, "2"]},
            {"numbers": [99]}, {"number": 2}, {"no": "", "numbers": [2]},
            {"no": "", "assignments": [self.pick]}, {"assignments": []},
            {"assignments": {}}, {"assignments": None}, {"assignments": [None]},
            {"assignments": [{"line": 2}]}, {"assignments": [{"line": 2, "rows": []}]},
            {"assignments": [{"line": 2, "link": "   "}]}, {"assignments": [{"line": 2, "rows": [{}]}]},
            {"assignments": [dict(self.pick, link="TZ-D")]}, {"assignments": [dict(self.pick, line=99)]},
            {"assignments": [self.pick, dict(self.pick, line="2")]},
            {"numbers": [1], "assignments": [self.pick]},
        ]:
            with self.subTest(case=case):
                self.offers.clear()
                self.candidates.reset_mock()
                with self.assertRaises(ValueError):
                    self.generate({"no": self.plan.name, **case})
                self.assertFalse(self.offers)
                self.candidates.assert_not_called()

    def test_explicit_operations_distinguish_range_and_supplier_intent(self):
        for operation, args, affected in [
            ("add", dict(numbers=[2], assignments=[self.pick]), [2]),
            ("remove", dict(numbers=[7]), [7]),
            ("replace", dict(numbers=[7, 1]), [1, 7]),
            ("assign", dict(assignments=[self.pick]), [2]),
        ]:
            with self.subTest(operation=operation):
                response = self.generate(dict(no=self.plan.name, operation=operation, **args))
                offer = self.offer(response)
                self.assertEqual(offer.get("operation"), operation)
                self.assertEqual(offer["numbers"], affected)
                self.assertEqual(response["affected"], affected)
                self.assertNotIn("ticket", response)
                self.assertEqual(offer["adjustOnly"], operation == "assign")
                if operation == "remove":
                    self.assertEqual(response["first"], [])
                    self.assertFalse(offer["picks"])

    def test_bad_deltas_never_turn_into_full_plan(self):
        for change in (
            dict(operation="add"), dict(operation="add", numbers=[]),
            dict(operation="remove", numbers=[2], assignments=[self.pick]),
            dict(operation="assign", numbers=[1], assignments=[self.pick]),
            dict(operation="assign"), dict(operation="replace"),
            dict(operation="remove", numbers=[12]), dict(operation="add", numbers=[False]),
            dict(operation="remove", numbers=["02"]), dict(operation="other", numbers=[2]),
            dict(operation="add", numbers=[7], assignments=[self.pick]),
            dict(operation=None, numbers=[1]),
        ):
            with self.subTest(change=change), self.assertRaises(ValueError):
                self.generate(dict(no=self.plan.name, **change))
        self.assertFalse(self.offers)

    def test_add_cannot_silently_skip_an_already_consumed_line(self):
        self.allocate(10)
        with self.assertRaises(ValueError):
            self.generate(dict(no=self.plan.name, operation="add", numbers=[1, 2]))
        self.assertFalse(self.offers)

    def test_import_without_plan_number_waits_for_the_embedded_workbook(self):
        from senyuan.native import plan_import
        res = plan_import({})
        self.assertEqual(self.offer(res)["kind"], "import")
        self.assertEqual(res.get("stage"), "awaiting_workbook_review")
        self.assertNotIn("existing", res)
        self.assertNotIn("plan", res)
        # The assistant responds before the client receives its duplicate-check result.
        self.assertIn("使用已有计划继续", res["action"])
        self.assertIn("新计划", res["action"])

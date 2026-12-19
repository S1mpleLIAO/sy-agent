"""同批确认使用同一批输入，模拟每笔保存后可查询到新台账。"""
import sys
import unittest
from contextlib import ExitStack
from types import SimpleNamespace as Obj
from unittest.mock import patch

import test_procurement as t

fr = t.frappe
modules = {"frappe": fr, "frappe.utils": fr.utils, "frappe.sessions": fr.sessions,
           "frappe.utils.file_manager": t.filemanager}


class GenerationBatch(unittest.TestCase):
    def setUp(self):
        stack = ExitStack()
        self.addCleanup(stack.close)
        stack.enter_context(patch.dict(sys.modules, modules))
        from senyuan import extra_fields
        from senyuan.services import confirmation, ledger
        self.c = confirmation
        self.ex = extra_fields
        self.ledger = ledger
        self.rows = []
        self.plans = {}
        self.batches = []
        for no, due in [("B", "2026-02-10"), ("A", "2026-02-01")]:
            line = t.sample(name="row-" + no, planned_date=due)
            line.get = vars(line).get
            self.plans[no] = Obj(name=no, items=[line], plan_date="2026-01-01", origin_label="模拟", check_note="")
            self.batches.append(dict(no=no, numbers=[1], rev="1", vendors={"1": "示例甲"},
                                     parts={"1": dict(rev=ledger.balance(line, {})["allocRev"])}))
        self.input = dict(kind="generate", batches=self.batches)

        def replace(target, **fields):
            stack.enter_context(patch.multiple(target, create=True, **fields))

        def reject(msg, *args):
            raise ValueError(msg)

        def save(doc, *args, **kwargs):
            doc.name = "new-" + doc.plan
            self.rows.append(doc)

        replace(fr, db=Obj(exists=lambda *args: True), throw=reject, parse_json=lambda d: d, local=Obj(),
                request=Obj(cookies={"sid": "test"}, headers={"X-Frappe-CSRF-Token": "test"}),
                get_list=lambda *args, **kwargs: list(self.rows), get_doc=lambda *args, **kwargs: self.rows[0])
        replace(fr.sessions, get_csrf_token=lambda: "test")
        replace(confirmation, principal=lambda: None, token=lambda action, payload: payload,
                take=lambda action, ticket, *args: ticket)
        replace(extra_fields, schema=lambda: [], bind=lambda *args: None)
        replace(ledger, check=lambda: None, ensure_read=lambda *args: None, supplier=lambda x: x,
                allocations=lambda *args: {}, save=save, start_ledger=lambda line, day, src: self.prior(day))
        replace(ledger.a, locked=lambda dt, key, rev: self.plans[key])

    def prior(self, day="2026-01-01"):
        doc = t.sample(name="old", plan_date=day, source_line=None, modified="2", order_state="未下单",
                        purchased_qty=5, purchase_unit="件", arrival_state="未到货", payment_state="未付款",
                        invoice_state="未结", contract="", legacy_contract="", ordered_on=None, received_on=None)
        doc.is_new = lambda: True
        doc.set = vars(doc).__setitem__
        doc.get = vars(doc).get
        return doc

    def test_same_day_different_plans_commit_together(self):
        preview = self.c.prepare(self.input)
        self.assertEqual(len(preview["summary"]), 2)
        self.assertEqual(self.rows, [])
        self.assertEqual(self.c.confirm(preview["ticket"])["ids"], ["new-A", "new-B"])
        self.assertEqual([x.source_line for x in self.rows], ["row-A", "row-B"])

    def test_preview_warns_only_about_batch_overlaps(self):
        warning = " ".join(self.c.prepare(self.input).get("warnings", []))
        self.assertIn("A 第1行", warning)
        self.assertIn("B 第1行", warning)
        self.plans["B"].plan_date = "2026-01-02"
        self.assertFalse(self.c.prepare(self.input).get("warnings"))

    def test_double_link_not_issued_a_ticket(self):
        self.rows.append(self.prior())
        for batch in self.batches:
            batch.update(vendors={}, links={"1": dict(id="old", rev="2", confirmed=True)})
        with self.assertRaisesRegex(ValueError, "同一条台账"):
            self.c.prepare(self.input)
        self.assertFalse(self.rows[0].plan)

    def test_final_validation_precedes_every_write(self):
        self.plans["B"].plan_date = "2026-01-02"
        preview = self.c.prepare(self.input)
        # Another buyer entered a similar ledger for the second plan since preview.
        changed = self.prior("2026-01-02")
        self.rows.append(changed)
        with self.assertRaisesRegex(ValueError, "同日相似"):
            self.c.confirm(preview["ticket"])
        self.assertEqual(self.rows, [changed])

    def test_later_field_change_stops_entire_batch_before_persistence(self):
        transport = dict(key="transport", type="Select", edit=True, required=True, length=60,
                         label="运输方式", options=["自提", "快递"])
        self.batches[0]["parts"]["1"]["extension"] = {"transport": "快递"}
        self.batches[1]["parts"]["1"]["extension"] = {"transport": "自提"}
        with patch.object(self.ex, "schema", return_value=[transport]):
            preview = self.c.prepare(self.input)
            transport["options"] = ["自提"]
            with patch.object(self.ledger, "supplier", side_effect=lambda v: v) as supplier:
                with self.assertRaisesRegex(ValueError, "运输方式"):
                    self.c.confirm(preview["ticket"])
                supplier.assert_not_called()
            self.assertEqual(self.rows, [])

    def test_bad_attachment_rejected_without_any_file_writes(self):
        attachment = dict(key="evidence", type="Attach", edit=True, required=True, label="凭证")
        for d in self.batches:
            d["parts"]["1"]["extensionFiles"] = {"evidence": dict(name="test.pdf", data="cGRm")}
        with patch.object(self.ex, "schema", return_value=[attachment]), patch.object(
            self.ex, "sy_validate_file", side_effect=ValueError("附件无效")
        ), patch.object(self.ex, "save_file") as save_file:
            with self.assertRaisesRegex(ValueError, "附件无效"):
                self.c.prepare(self.input)
            save_file.assert_not_called()
        self.assertEqual(self.rows, [])

    def test_alias_cannot_allocate_one_line_twice(self):
        # A case-insensitive database lookup may resolve two keys to the same plan.
        self.plans["a"] = self.plans["A"]
        self.batches[0]["no"] = "a"
        with self.assertRaisesRegex(ValueError, "计划编号|重复选择"):
            self.c.prepare(self.input)
        self.assertEqual(self.rows, [])

    def test_minimum_quantity_survives_preview_and_materialization(self):
        self.plans["B"].items[0].request_qty = 0.000001
        def validate(line, day, src):
            self.ledger.validated_line(line)
            return self.prior(day)
        with patch.object(self.ledger, "start_ledger", side_effect=validate):
            pre = self.c.prepare(self.input)
            self.assertEqual(pre["summary"][-1][-1], "0.000001件")
            self.c.confirm(pre["ticket"])
        self.assertEqual(self.rows[-1].purchased_qty, 0.000001)
        self.assertEqual(self.ledger.a.number(100.0), "100")

    def test_ticket_is_bound_to_the_original_plan_item(self):
        preview = self.c.prepare(self.input)
        self.plans["B"].items[0].name = "replaced-line-at-same-position"
        with self.assertRaisesRegex(ValueError, "已变动|明细"):
            self.c.confirm(preview["ticket"])
        self.assertEqual(self.rows, [])

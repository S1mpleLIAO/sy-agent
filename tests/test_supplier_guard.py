"""Exercise supplier and duplicate checks using only in-memory plan and ledger rows."""

import unittest
from decimal import Decimal
from unittest.mock import patch

from test_procurement import Record, frappe, ledger, sample, sourcing


def existing(**changes):
    values = dict(
        name="LEDGER", plan_date="2026-01-01", purchased_qty=5, purchase_unit="件",
        source_line=None, modified="1", contract=None, legacy_contract=None,
        arrival_state="", payment_state="", invoice_state="", record_source="手动新增",
        ordered_on=None, received_on=None,
    )
    return sample(**(values | changes))


def visible(*rows):
    # Mirror Frappe's projection. Omitted fields must not leak through from the test fixture.
    def get_list(doctype, fields, **kwargs):
        return [Record(**{field: getattr(row, field) for field in fields}) for row in rows]

    return patch.object(frappe, "get_list", get_list)


class LedgerLinkTests(unittest.TestCase):
    def setUp(self):
        self.line = sample()
        self.plan = Record(name="PLAN", plan_date="2026-01-01", items=[self.line])
        self.data = dict(vendors={}, links={"1": dict(id="LEDGER", rev="1", confirmed=True)})

    def verify(self, listed, locked):
        def get_doc(doctype, name, for_update=False):
            return locked if for_update else listed

        with visible(listed), patch.object(frappe, "get_doc", get_doc, create=True):
            return sourcing.verify(self.data, self.plan, [self.line], ledger.a.require)[1]

    def test_candidate_shows_actual_purchase_and_blocks_conflicting_amount(self):
        for qty, unit, shown in [(5, "箱", "5箱"), (6, "件", "6件"), (5.000001, "件", "5.000001件")]:
            with self.subTest(qty=qty, unit=unit):
                row = existing(purchased_qty=qty, purchase_unit=unit)
                with visible(row):
                    result = sourcing.candidates(self.plan, [self.line])[0]
                self.assertEqual(result["possible"][0]["qty"], shown)
                self.assertTrue(result["possible"][0]["blocked"])
                self.assertFalse(result["bulkVendor"])
                with self.assertRaises(ValueError):
                    self.verify(row, row)

    def test_missing_units_never_imply_a_match(self):
        for planned, requested, purchased in [
            ("件", "件", ""), ("件", "件", "待定"), ("", "", "件"), ("", "", ""),
            ("件", "箱", "件"),
        ]:
            with self.subTest(plan=planned, request=requested, purchase=purchased):
                self.line.unit_label = planned
                row = existing(unit_label=requested, purchase_unit=purchased)
                with visible(row):
                    candidate = sourcing.candidates(self.plan, [self.line])[0]["possible"][0]
                self.assertTrue(candidate["blocked"])
                with self.assertRaises(ValueError):
                    self.verify(row, row)

    def test_verify_rechecks_locked_amount_even_if_revision_is_unchanged(self):
        for changes in [dict(purchase_unit="箱"), dict(purchase_unit=None), dict(purchased_qty=4)]:
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                self.verify(existing(), existing(**changes))

    def test_link_requires_matching_units_even_for_a_legacy_record(self):
        for qty in [None, 0]:
            with self.subTest(qty=qty):
                row = existing(purchased_qty=qty, purchase_unit=None, unit_label=None)
                with self.assertRaises(ValueError):
                    self.verify(row, row)

    def test_incomplete_purchase_must_not_override_an_explicit_unit_with_the_request(self):
        row = existing(purchased_qty=None, purchase_unit="箱")
        with self.assertRaises(ValueError):
            self.verify(row, row)

    def test_equal_fractional_quantities_match_across_list_and_document_types(self):
        self.line.request_qty = 0.1
        listed = existing(request_qty=Decimal("0.100000"), purchased_qty=Decimal("0.100000"))
        locked = existing(request_qty=0.1, purchased_qty=Decimal("0.100000"))
        with visible(listed):
            result = sourcing.candidates(self.plan, [self.line])[0]
        self.assertEqual([row["qty"] for row in result["possible"]], ["0.1件"])
        self.assertIs(self.verify(listed, locked)["1"], locked)

    def test_matching_purchase_or_legacy_request_can_be_linked(self):
        for row in [existing(), existing(purchased_qty=None, purchase_unit=None),
                    existing(purchased_qty=0, purchase_unit="")]:
            with self.subTest(qty=row.purchased_qty):
                self.assertIs(self.verify(row, row)["1"], row)


class MissingSpecificationTests(unittest.TestCase):
    def setUp(self):
        self.line = sample(specification="—")
        self.plan = Record(name="PLAN", plan_date="2026-01-01", items=[self.line])
        self.history = existing(plan_date="2025-12-01")

    def candidates(self, *rows):
        with visible(*rows):
            return sourcing.candidates(self.plan, [self.line])[0]

    def test_unselected_plan_rows_with_multiple_specs_require_review_despite_one_supplier(self):
        for note in ["", "图号 ABC-123"]:
            with self.subTest(note=note):
                self.line.plan_note = self.history.plan_note = note
                self.plan.items = [
                    self.line,
                    sample(name="SECOND", line_number=2, specification="A10", plan_note=note),
                    sample(name="THIRD", line_number=3, specification="B20", plan_note=note),
                ]
                result = self.candidates(self.history)
                self.assertFalse(result["bulkVendor"])
                self.assertTrue(result["review"])
                self.assertCountEqual([flag["spec"] for flag in result["flags"]], ["A10", "B20"])
                self.assertEqual([opt["vendor"] for opt in result["options"]], ["样例甲"])
                self.assertEqual(self.line.specification, "—")

    def test_plan_and_history_together_can_create_a_spec_conflict(self):
        other = sample(name="SECOND", line_number=2, specification="B20")
        self.plan.items.append(other)
        result = self.candidates(self.history)
        self.assertFalse(result["bulkVendor"])
        self.assertTrue(result["review"])
        self.assertCountEqual([flag["id"] for flag in result["flags"]], ["第 2 行", "LEDGER"])

    def test_multiple_history_specs_still_require_review(self):
        result = self.candidates(
            self.history, existing(name="OLDER", plan_date="2025-11-01", specification="B20")
        )
        self.assertFalse(result["bulkVendor"])
        self.assertTrue(result["review"])
        self.assertCountEqual([flag["id"] for flag in result["flags"]], ["LEDGER", "OLDER"])

    def test_normalized_or_unrelated_plan_rows_do_not_remove_a_unique_recommendation(self):
        self.plan.items.extend([
            sample(name="SECOND", line_number=2, specification=" ａ１０ "),
            sample(name="THIRD", line_number=3, item_title="其他件", specification="B20"),
            sample(name="FOURTH", line_number=4, product_code="QA02", specification="C30"),
        ])
        result = self.candidates(self.history)
        self.assertEqual(result["bulkVendor"], "样例甲")
        self.assertFalse(result["review"])

    def test_existing_review_cannot_authorize_bulk_or_a_changed_conflict(self):
        other = sample(name="SECOND", line_number=2, specification="B20")
        self.plan.items.append(other)
        review = self.candidates(self.history)["review"]
        data = dict(
            vendors={"1": "样例甲"}, reviews={"1": review},
            parts={"1": dict(bulk=True, rows=[dict(vendor="样例甲", qty="5")])},
        )
        db = Record(exists=lambda doctype, name: True)
        with visible(self.history), patch.object(frappe, "db", db, create=True):
            with self.assertRaises(ValueError):
                sourcing.verify(data, self.plan, [self.line], ledger.a.require)
            data["parts"]["1"]["bulk"] = False
            vendors, _ = sourcing.verify(data, self.plan, [self.line], ledger.a.require)
            self.assertEqual(vendors, {"1": "样例甲"})
            other.specification = "C30"
            with self.assertRaises(ValueError):
                sourcing.verify(data, self.plan, [self.line], ledger.a.require)

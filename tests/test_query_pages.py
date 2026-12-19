"""公共查询服务与智能助手的日期和分页回归。使用合成记录。"""
import sys
import unittest
from unittest.mock import patch

import test_procurement as t

with patch.dict(sys.modules, {
    "frappe": t.frappe, "frappe.utils": t.frappe.utils,
    "frappe.sessions": t.frappe.sessions, "frappe.utils.file_manager": t.filemanager,
}):
    from senyuan import native


class QueryPages(unittest.TestCase):
    def query(self, rows, **params):
        source = "sy_plan_rows" if params.get("scope") == "plan" else "sy_ledger_rows"
        with patch.object(native, "request", side_effect=lambda d: d), patch.object(
            native, source, return_value=rows
        ):
            return native.query(params)

    def test_month_uses_selected_date_and_keeps_missing(self):
        rows = [
            dict(no="A", date="2026-10-16", generated="2026-12-01 08:00", due="2027-01-04", importDay="2026-11-20"),
            dict(no="B", date="2026-12-14", generated="2026-12-14", due=None, importDay="2026-11-25"),
        ]
        for scope, by, expected in (
            ("ledger", "generated", {"2026-12": 2}), ("ledger", "date", {"2026-10": 1, "2026-12": 1}),
            ("plan", "importDay", {"2026-11": 2}), ("plan", "due", {"2027-01": 1, "未记录": 1}),
        ):
            with self.subTest(scope=scope, by=by):
                out = self.query(rows, scope=scope, group="month", by=by)
                self.assertEqual({x["label"]: x["count"] for x in out["groups"]}, expected)
                self.assertEqual(out["by"], by)
        out = self.query(rows, group="month", by="generated", start="2026-12-01", end="2026-12-31")
        self.assertEqual([(x["label"], x["count"]) for x in out["groups"]], [("2026-12", 2)])

    def test_whole_result_and_stable_ties_across_pages(self):
        rows = [dict(name=f"样件{i:03}", date="2026-01-01", spec="S", unit="件", num=1,
                     price=1 if i < 183 else None) for i in range(372)]
        for key, count, args in (("groups", 372, {"group": "name"}), ("prices", 183, {"mode": "price"})):
            with self.subTest(key=key):
                seen = []
                for start in range(0, count, 12):
                    page = start // 12 + 1
                    out = self.query(rows if page % 2 else rows[::-1], page=page, limit=12, **args)
                    self.assertEqual(out[key[:-1] + "Count"], count)
                    self.assertEqual(out["count"], len(rows))
                    self.assertEqual(out["more"], start + 12 < count)
                    self.assertEqual(len(out[key]), min(count - start, 12))
                    seen.extend(item["label"].split(" / ")[0] for item in out[key])
                self.assertEqual(seen, [row["name"] for row in rows[:count]])
                last = self.query(rows, page=page + 1, limit=12, **args)
                self.assertEqual(last[key], [])
                self.assertFalse(last["more"])

    def test_more_is_for_the_requested_output(self):
        rows = [dict(name="测试件", vendor="示例甲", price=2, num=1, unit="件",
                     spec=str(i), date="2026-01-01") for i in range(20)]
        self.assertTrue(self.query(rows)["more"])
        self.assertFalse(self.query(rows, mode="stats")["more"])
        self.assertFalse(self.query(rows, group="vendor")["more"])
        self.assertTrue(self.query(rows, mode="price", group="vendor")["more"])
        final = self.query(rows, mode="price", group="vendor", page=3)
        self.assertEqual(len(final["prices"]), 4)
        self.assertFalse(final["more"])
        self.assertEqual(final["totals"]["amount"], "40.00")

    def test_legacy_history_remains_bounded_without_truncating_native_pages(self):
        rows = [dict(name=f"样件{i:03}", ledger=str(i), no="A", date="2026-01-01",
                     spec="A", unit="件", num=1, price=1) for i in range(170)]
        f = dict(scope="ledger", terms=[], agent="内网", group="name", mode="price", date="date",
                 span=None, status={}, follow=False, include_cancel=False)
        with patch.multiple(t.query, principal=lambda: None, ledger_rows=lambda: rows,
                            parse=lambda *a: f, token=lambda *a: "test"), patch.object(
            t.frappe, "parse_json", side_effect=lambda d: d, create=True
        ):
            result = t.query.ask(dict(q="全部台账按品名汇总"))
        self.assertEqual((result["groupCount"], result["priceCount"]), (170, 170))
        self.assertEqual((len(result["groups"]), len(result["prices"])), (160, 60))

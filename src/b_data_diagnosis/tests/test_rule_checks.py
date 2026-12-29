# -*- coding: utf-8 -*-
"""B 岗单测：rule_checks（四类检查 + 证据定位）。"""
import json
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from tools.loader import load_table  # noqa: E402
from tools.profiler import profile_dataframe  # noqa: E402
from tools.rule_checks import run_rule_checks, summarize_issues  # noqa: E402

FIX = ROOT / "tests" / "fixtures"


def _find(issues, itype, column=None, row_id=None):
    out = []
    for it in issues:
        if it["issue_type"] != itype:
            continue
        ev = it["evidence"]
        if column is not None and ev.get("column") != column:
            continue
        if row_id is not None and row_id not in ev.get("row_ids", []):
            continue
        out.append(it)
    return out


class TestRuleChecks(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.df, cls.meta = load_table(FIX / "demo_quality_issues.csv")
        cls.profile = profile_dataframe(cls.df, cls.meta["file"])
        cls.issues = run_rule_checks(cls.df, cls.profile)

    def test_four_types_present(self):
        types = {i["issue_type"] for i in self.issues}
        self.assertEqual(types, {"missing_values", "duplicate_rows",
                                 "type_or_format_error", "numeric_outlier"})

    def test_missing_evidence(self):
        hits = _find(self.issues, "missing_values", "amount")
        self.assertEqual(len(hits), 1)
        self.assertEqual(hits[0]["evidence"]["row_ids"], [3])
        self.assertEqual(hits[0]["evidence"]["file"], "demo_quality_issues.csv")

    def test_duplicate_evidence(self):
        hits = _find(self.issues, "duplicate_rows")
        self.assertEqual(len(hits), 1)
        self.assertEqual(sorted(hits[0]["evidence"]["row_ids"]), [4, 5])

    def test_type_and_format_evidence(self):
        # 数值列混入 "abc"
        a = _find(self.issues, "type_or_format_error", "amount")
        self.assertTrue(a and 7 in a[0]["evidence"]["row_ids"])
        # 非法日期 2024-13-40
        b = _find(self.issues, "type_or_format_error", "order_date")
        self.assertTrue(b and b[0]["evidence"]["row_ids"] == [8])
        # 城市名带首尾空格
        c = _find(self.issues, "type_or_format_error", "city")
        self.assertTrue(c and c[0]["evidence"]["row_ids"] == [6])

    def test_outlier_evidence(self):
        d = _find(self.issues, "numeric_outlier", "delivery_minutes")
        self.assertTrue(d and 9 in d[0]["evidence"]["row_ids"])
        a = _find(self.issues, "numeric_outlier", "amount")
        self.assertTrue(a and 10 in a[0]["evidence"]["row_ids"])
        # 离群只是可疑，必须建议人工复核
        self.assertIn("人工复核", d[0]["recommended_action"])

    def test_issue_schema(self):
        for it in self.issues:
            for key in ("issue_id", "issue_type", "severity", "description",
                        "evidence", "confidence", "recommended_action"):
                self.assertIn(key, it)
            ev = it["evidence"]
            for key in ("file", "column", "row_ids", "observed_value"):
                self.assertIn(key, ev)
            self.assertTrue(ev["file"] and ev["column"])

    def test_clean_data_no_issue(self):
        df2, meta2 = load_table(FIX / "demo_clean.json")
        p2 = profile_dataframe(df2, meta2["file"])
        iss2 = run_rule_checks(df2, p2)
        self.assertEqual(iss2, [], json.dumps(iss2, ensure_ascii=False)[:500])

    def test_summary(self):
        s = summarize_issues(self.issues)
        self.assertEqual(s["total"], len(self.issues))
        self.assertEqual(sum(s["by_type"].values()), len(self.issues))


if __name__ == "__main__":
    unittest.main()

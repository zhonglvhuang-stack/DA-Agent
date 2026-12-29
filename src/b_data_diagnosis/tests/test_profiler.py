# -*- coding: utf-8 -*-
"""B 岗单测：profiler。"""
import json
import sys
import unittest
from pathlib import Path

import pandas as pd
import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from tools.loader import load_table  # noqa: E402
from tools.profiler import profile_dataframe  # noqa: E402

FIX = ROOT / "tests" / "fixtures"


class TestProfiler(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.df, cls.meta = load_table(FIX / "demo_quality_issues.csv")
        cls.p = profile_dataframe(cls.df, cls.meta["file"], case_id="demo")

    def test_shape(self):
        self.assertEqual(self.p["row_count"], 10)
        self.assertEqual(self.p["column_count"], 5)
        self.assertEqual(len(self.p["columns"]), 5)

    def test_columns_have_required_fields(self):
        need = {"name", "kind", "dtype", "null_count", "null_rate", "unique_count"}
        for c in self.p["columns"]:
            self.assertTrue(need.issubset(c.keys()), c["name"])
            self.assertEqual(c["non_null"] + c["null_count"], 10)

    def test_missing_summary(self):
        ms = self.p["missing_summary"]
        self.assertIn("amount", ms)
        self.assertEqual(ms["amount"]["null_count"], 1)
        self.assertEqual(ms["amount"]["row_ids_sample"], [3])

    def test_duplicate_summary(self):
        d = self.p["duplicate_summary"]
        self.assertEqual(d["duplicate_rows"], 2)
        self.assertEqual(sorted(d["row_ids"]), [4, 5])

    def test_numeric_summary(self):
        ns = self.p["numeric_summary"]
        self.assertIn("delivery_minutes", ns)
        self.assertEqual(ns["delivery_minutes"]["max"], 300.0)
        self.assertEqual(ns["delivery_minutes"]["count"], 10)

    def test_json_serializable(self):
        text = json.dumps(self.p, ensure_ascii=False)
        self.assertIn("delivery_minutes", text)

    def test_nested_json_cells_do_not_crash(self):
        df = pd.DataFrame({
            "row_id": [1, 2, 3],
            "tags": [["a"], ["a"], ["b"]],
            "meta": [{"x": 1}, {"x": 1}, {"x": 2}],
        })
        p = profile_dataframe(df, "nested.json", case_id="nested")
        tags = next(c for c in p["columns"] if c["name"] == "tags")
        self.assertEqual(tags["unique_count"], 2)
        self.assertEqual(p["duplicate_summary"]["duplicate_rows"], 2)
        self.assertEqual(sorted(p["duplicate_summary"]["row_ids"]), [1, 2])

    def test_duplicate_columns_and_ndarray_cells(self):
        df = pd.DataFrame({
            "row_id": [1, 2],
            "a": [1, 1],
            "vec": [np.array([1, 2]), np.array([1, 2])],
        })
        # 构造重复列名 + ndarray 单元格（Parquet 嵌套列常见）
        df = pd.concat([df, df[["a"]]], axis=1)
        df.columns = ["row_id", "a", "vec", "a"]
        p = profile_dataframe(df, "dup_and_array.parquet", case_id="dup")
        names = [c["name"] for c in p["columns"]]
        self.assertIn("a__2", names)
        self.assertEqual(len(p["renamed_duplicate_columns"]), 1)
        vec = next(c for c in p["columns"] if c["name"] == "vec")
        self.assertEqual(vec["unique_count"], 1)
        self.assertEqual(p["duplicate_summary"]["duplicate_rows"], 2)


if __name__ == "__main__":
    unittest.main()

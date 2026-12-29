# -*- coding: utf-8 -*-
"""B 岗单测：loader（unittest，无需 pytest）。"""
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from tools.loader import LoadError, load_table, sha256_of  # noqa: E402

FIX = ROOT / "tests" / "fixtures"


class TestLoader(unittest.TestCase):
    def test_csv_load_and_meta(self):
        df, meta = load_table(FIX / "demo_quality_issues.csv")
        self.assertEqual(len(df), 10)
        self.assertEqual(list(df.columns[:2]), ["row_id", "order_id"])
        self.assertEqual(df["row_id"].tolist(), list(range(1, 11)))
        self.assertEqual(meta["format"], "csv")
        self.assertEqual(meta["row_count"], 10)
        self.assertEqual(meta["column_count"], 5)
        self.assertEqual(len(meta["sha256"]), 64)
        self.assertEqual(meta["sha256"], sha256_of(FIX / "demo_quality_issues.csv"))

    def test_json_list_load(self):
        df, meta = load_table(FIX / "demo_clean.json")
        self.assertEqual(len(df), 8)
        self.assertEqual(meta["format"], "json")
        self.assertIn("score", df.columns)
        self.assertEqual(df["row_id"].tolist(), list(range(1, 9)))

    def test_missing_file(self):
        with self.assertRaises(LoadError) as ctx:
            load_table(FIX / "does_not_exist.csv")
        self.assertEqual(ctx.exception.code, "FILE_NOT_FOUND")

    def test_unsupported_format(self):
        with self.assertRaises(LoadError) as ctx:
            load_table(FIX / "notes.txt")
        self.assertEqual(ctx.exception.code, "UNSUPPORTED_FORMAT")

    def test_row_id_is_stable_column(self):
        # row_id 由加载器附加；原表其他列保持不变
        df, _ = load_table(FIX / "demo_quality_issues.csv")
        self.assertEqual(df.loc[df["row_id"] == 3, "order_id"].iloc[0], "A003")
        self.assertNotIn("row_id", df.drop(columns=["row_id"]).columns)


if __name__ == "__main__":
    unittest.main()

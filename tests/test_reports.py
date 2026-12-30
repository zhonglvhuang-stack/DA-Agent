"""Contract tests for E's renderer. All examples are synthetic."""
import copy
import json
import unittest
from types import SimpleNamespace

from reports.render import render_report


def snapshot(mode="diagnose", result=None):
    return {
        "task_id": "test-42", "status": "succeeded", "source": "live", "planner_source": "live",
        "request": {"case_id": "sample", "mode": mode, "goal": "检查缺失", "params": {}},
        "rounds": [{"round": 1, "plan": {"tool": "run_rule_checks", "reason": "核实输入"}}],
        "executions": [{"tool": "run_rule_checks" if mode == "diagnose" else "run_" + mode,
                        "status": "verified", "elapsed_ms": 0,
                        "verification": {"passed": True, "checks": {"shape": True}, "reason": "已核对"}}],
        "result": result or {"issues": []}, "issues": [], "message": "检查完成",
    }


def detector():
    return {"status": "succeeded", "verified": True,
            "summary": {"total_rows": 2, "alert_count": 1, "review_count": 1},
            "predictions": [{"row_id": 0, "score": 0.2, "predicted_label": 0},
                            {"row_id": "007", "score": 1.5, "predicted_label": 1}],
            "metrics": {"f1": 1.0, "precision": 1.0, "recall": 1.0,
                        "tp": 1, "tn": 1, "fp": 0, "fn": 0},
            "issues": [{"row_id": "007", "priority": "high", "anomaly_type": "upper_bound",
                        "column": "price", "score": 1.5, "additional_evidence": [{"method": "iqr"}]}]}


class ReportTests(unittest.TestCase):
    def read(self, record):
        output = render_report(record)
        self.assertEqual(set(output), {"json", "md"})
        data = json.loads(output["json"])
        self.assertEqual(json.loads(output["md"].rsplit("\n~~~json\n", 1)[1].split("\n~~~")[0]), data)
        return data, output["md"]

    def test_a_json_and_markdown_same_source_without_mutation(self):
        record = snapshot()
        record["rounds"][0]["attempts"] = [{"content": "PRIVATE"}]
        record["request"]["params"] = {"api_key": "PRIVATE"}
        record["explanation"] = {"summary": "已检查", "raw": "PRIVATE"}
        record["benchmark_summary"] = {"reference_answer": "PRIVATE"}
        record["candidate_issues"] = [{"hypothesis": "待检查", "evidence": {"count": 0}}]
        original = copy.deepcopy(record)
        public, md = self.read(record)
        self.assertEqual(record, original)
        self.assertNotIn("PRIVATE", md)
        self.assertIn("## 模型规划", md)
        self.assertIn("## 实际工具调用", md)
        self.assertIn("## 统一验证", md)
        self.assertEqual(public["executions"][0]["elapsed_ms"], 0)

    def test_b_issue_evidence_and_source_id_stay_distinct(self):
        item = {"issue_type": "missing_values", "issue_id": "X",
                "evidence": {"file": "sales.csv", "column": "usd", "row_ids": [0, "009"], "source_lines": [7, 8]}}
        record = snapshot(result={"issues": [item]})
        record["profile"] = {"file": "sales.csv", "row_count": 3, "column_count": 1, "missing_cells": 2,
                             "columns": [{"name": "usd", "null_count": 2, "example_values": ["PRIVATE"]}]}
        public, md = self.read(record)
        self.assertEqual(public["issues"][0], item)
        self.assertIn("源行号", md)
        self.assertNotIn("PRIVATE", md)

    def test_uploaded_rules_have_physical_lines_without_changing_identifiers(self):
        groups = [("missing", None, 4), ("duplicate", None, 6),
                  ("type_or_format_error", "whitespace", 7), ("type_or_format_error", "mixed_numeric", 8),
                  ("type_or_format_error", "invalid_date", 9), ("iqr_outlier", None, 10), ("iqr_outlier", None, 11)]
        items = [dict(issue=kind, file="orders.csv", field="city", evidence=[line],
                      **({"rule": rule} if rule else {})) for kind, rule, line in groups]
        record = snapshot(result={"issues": items})
        record.update(source="upload", request={"dataset_id": "orders", "mode": "diagnose"},
                      profile={"file": "orders.csv"}, candidate_issues=[{"evidence": items[2]}])
        public, md = self.read(record)
        self.assertEqual(public["issues"], public["result"]["issues"])
        self.assertEqual(public["candidate_issues"][0]["evidence"]["rule"], "whitespace")
        for item, (_, rule, line) in zip(public["issues"], groups):
            self.assertEqual(item["source_lines"], [line])
            self.assertEqual(item["evidence"], [line])
            self.assertNotIn("row_id", item)
            self.assertEqual(item.get("rule"), rule)
            self.assertIn(f"源行号 \\[{line}\\]", md)
            if rule:
                self.assertIn(rule.replace("_", r"\_"), md.split("~~~json")[0])
        record["result"]["issues"] = [
            {**items[2], **extra} for extra in ({"row_id": "007"}, {"file": "other.csv"},
                {"issue": "unknown"}, {"evidence": [True]}, {"evidence": [4, 0]})]
        public, _ = self.read(record)
        self.assertTrue(all("source_lines" not in entry for entry in public["issues"]))

    def test_review_only_and_sheet_zero(self):
        record = snapshot("completion", {"prediction": ["PRIVATE"]})
        record.update(status="needs_review", profile={"original_rows": ["PRIVATE"]},
                      issues=[{"issue": "missing", "evidence": [4], "observed_value": "PRIVATE"}],
                      request={"dataset_id": "ds-demo", "mode": "diagnose", "sheet_index": 0,
                               "params": {"logs": "PRIVATE"}})
        public, md = self.read(record)
        self.assertNotIn("PRIVATE", md)
        self.assertNotIn("result", public)
        self.assertNotIn("executions", public)
        self.assertNotIn("params", public["request"])
        self.assertEqual(public["request"]["sheet_index"], 0)
        self.assertEqual(public["issues"][0]["evidence"], [4])
        self.assertIn("人工复核", md)

    def test_review_breakdown_is_a_partition_by_row_id(self):
        result = detector()
        result["issues"].append({"row_id": 0, "priority": "review", "anomaly_type": "missing"})
        result["summary"]["review_count"] = 2
        public, md = self.read(snapshot("anomaly", result))
        self.assertEqual(public["result"]["summary"]["ordinary_count"], 1)
        self.assertIn("共 2 行，待核查 2 行（优先核查 1 行，普通核查 1 行）", md)
        result["summary"]["ordinary_count"] = 2
        with self.assertRaises(ValueError):
            self.read(snapshot("anomaly", result))
        result["summary"]["ordinary_count"] = 1
        result["issues"][1]["priority"] = "high"
        with self.assertRaises(ValueError):
            self.read(snapshot("anomaly", result))

    def test_review_rejects_wrong_file_or_profile_count(self):
        result = detector()
        result["issues"][0]["file"] = "other.csv"
        record = snapshot("anomaly", result)
        record["profile"] = {"file": "scores.csv", "rows": 2}
        with self.assertRaisesRegex(ValueError, "文件不一致"):
            self.read(record)
        record["profile"] = {"file": "other.csv", "rows": 3}
        with self.assertRaisesRegex(ValueError, "行数不一致"):
            self.read(record)

    def test_c_real_completion(self):
        report = {"status": "succeeded", "mode": "real_completion", "method": "TensorLy CP-ALS",
                  "parameters": {"rank": 2}, "imputed_cells": [
                      {"row_id": "000", "column_name": "cost", "predicted_value": 0.0}],
                  "validation": {"predictions_finite": True}, "metrics": {"mae": .999}}
        raw = SimpleNamespace(report=report, completed_values="PRIVATE", imputed_mask="PRIVATE")
        public, md = self.read(snapshot("completion", raw))
        self.assertIsNone(public["metrics"]["mae"])
        self.assertIn("原生缺失", md)
        self.assertNotIn("PRIVATE", md)
        self.assertEqual(public["result"]["imputed_cells"][0]["row_id"], "000")
        self.assertEqual(public["result"]["imputed_cells"][0]["predicted_value"], 0.0)

    def test_c_controlled_metrics_require_denominator(self):
        metrics = {"n_evaluated": 5, "mae": 0, "rmse": 0}
        record = snapshot("completion", {"report": {"mode": "controlled_completion", "method": "TensorLy"},
                                         "metrics": metrics})
        public, md = self.read(record)
        self.assertEqual(public["metrics"], metrics)
        self.assertIn("MAE 0", md)
        del metrics["n_evaluated"]
        self.assertIsNone(self.read(record)[0]["metrics"])

    def test_c_invalid_checks_and_nonfinite_predictions(self):
        cell = {"row_id": 3, "column_name": "cost", "predicted_value": 0}
        for value in ({"validation": {"shape_preserved": False}}, {"imputed_cells": [cell, cell]},
                      {"imputed_cells": [{**cell, "predicted_value": float("inf")}]},
                      {"imputed_cells": [{"row_position": 0, "column_name": "x", "predicted_value": 1}]}):
            with self.assertRaises(ValueError):
                render_report(snapshot("completion", value))

    def test_a_integrated_completion_keeps_source_coordinates_and_denominator(self):
        result = dict(mode="controlled_completion", source="C", status="succeeded",
                      feature_names=["x", "y"], row_ids=[0, "b"], imputed_cell_count=2,
                      prediction=[[3, 9], [4, 2]], imputed_mask=[[False, True], [True, False]],
                      metrics={"n_evaluated": 1, "mae": 0, "rmse": 0})
        record = snapshot("completion", result)
        record["request"]["params"] = {"numeric_columns": ["x", "y"], "missing_rate": 0.2, "seed": 0}
        public, md = self.read(record)
        self.assertEqual(public["result"]["row_ids"], [0, "b"])
        self.assertEqual(public["result"]["imputed_mask"], result["imputed_mask"])
        self.assertIn("设定遮蔽率 20%", md)
        self.assertIn("人工遮蔽评测 1 个位置", md)
        result["imputed_mask"][0][0] = True
        with self.assertRaisesRegex(ValueError, "预测位置"):
            self.read(record)

    def test_a_integrated_label_requires_matching_verified_scope(self):
        record = snapshot("anomaly", dict(detector(), source="D"))
        record["source"] = "upload"
        record["request"] = {"dataset_id": "sample", "mode": "anomaly",
                             "params": {"label_column": "flag", "numeric_columns": ["x"]}}
        step = record["executions"][0]
        step["params"] = {"label_column": "flag"}
        self.assertIsNone(self.read(record)[0]["metrics"])
        step["verification"]["checks"]["metric_scope"] = True
        public, md = self.read(record)
        self.assertEqual(public["metrics"]["f1"], 1)
        self.assertEqual(public["request"]["params"]["label_column"], "flag")
        self.assertIn("效果指标", md)
        step["params"]["label_column"] = "other"
        self.assertIsNone(self.read(record)[0]["metrics"])
        step["params"]["label_column"] = "flag"
        record["result"]["has_ground_truth"] = False
        self.assertIsNone(self.read(record)[0]["metrics"])

    def test_d_metrics_require_explicit_truth(self):
        record = snapshot("anomaly", detector())
        public, md = self.read(record)
        self.assertIsNone(public["metrics"])
        self.assertNotIn("precision", md)
        self.assertEqual(public["result"]["summary"]["review_count"], 1)
        self.assertEqual(public["result"]["issues"][0]["additional_evidence"], [{"method": "iqr"}])
        record["has_ground_truth"] = True
        self.assertEqual(self.read(record)[0]["metrics"]["f1"], 1.0)
        record["result"]["has_ground_truth"] = False
        self.assertIsNone(self.read(record)[0]["metrics"])

    def test_d_disagreement_and_invalid_references(self):
        for change in ({"verified": False}, {"status": "needs_review"}, {"summary": {"total_rows": 30}},
                       {"summary": {"alert_count": 0}}, {"issues": [{"row_id": 2}]},
                       {"predictions": [{"row_id": 5, "predicted_label": 1, "score": float("nan")}] * 2}):
            with self.assertRaises(ValueError):
                render_report(snapshot("anomaly", detector() | change))

    def test_a_legacy_arrays_and_replay(self):
        record = snapshot("anomaly", {"scores": [0.1, 1.3], "labels": [0, 1],
                                      "row_ids": [0, "003"], "threshold": .5, "source": "mock"})
        record["planner_source"] = "replay"
        public, md = self.read(record)
        self.assertEqual(public["result"]["row_ids"], [0, "003"])
        self.assertIn("模拟数据", md)
        self.assertIn("缓存回放", md)
        record["result"]["labels"].pop()
        with self.assertRaises(ValueError):
            render_report(record)

    def test_unpublishable_records(self):
        for change in ({"status": "failed"}, {"status": "running"}, {"task_id": ""},
                       {"case_id": "foreign"}, {"verification": {"passed": True, "checks": {}}},
                       {"verification": {"passed": True, "checks": {"x": False}}}):
            with self.assertRaises(ValueError):
                render_report(snapshot() | change)
        record = snapshot()
        record["executions"][0]["verification"]["continue"] = True
        with self.assertRaises(ValueError):
            render_report(record)

    def test_text_escape_and_private_fields(self):
        record = snapshot()
        record["request"]["goal"] = "检查\n~~~\n![外部](https://example.org/x)"
        record["explanation"] = {"summary": "Bearer PRIVATE", "warning": "F1: 0.9876"}
        _, md = self.read(record)
        self.assertNotIn("PRIVATE", md)
        self.assertNotIn("0.9876", md)
        self.assertNotIn("![外部]", md.split("~~~json")[0])
        self.assertEqual(md.count("\n~~~\n"), 1)


if __name__ == "__main__":
    unittest.main()

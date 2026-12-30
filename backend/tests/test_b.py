"""B 分支交付的四类问题样例及 A/D 对接回归。"""

import json
from copy import deepcopy

from fastapi.testclient import TestClient

from agent.planner import profile_context
from agent.store import FileStore
from agent.tabular import describe_upload, parse_table
from agent.upload_tools import upload_modules
from api.routes import create_app
from main import TEAM
from tools import loader, profiler, rule_checks


def sample_orders():
    """输入固定的测试规则，输出覆盖四类问题的模拟订单 CSV，不依赖本地数据文件。"""
    rows = [
        [f"test-{n}", f"2030-01-{n:02}", f"zone-{n}", str(100 + n), str(20 + n)]
        for n in range(1, 11)
    ]
    rows[2][3] = ""
    rows[4] = rows[3].copy()
    rows[5][2] = " zone-6 "
    rows[6][3] = "not-a-number"
    rows[7][1] = "2030-02-31"
    rows[8][4] = "900"
    rows[9][3] = "5000"
    header = "order_id,order_date,city,amount,delivery_minutes\n"
    return (header + "\n".join(",".join(row) for row in rows)).encode()


def test_b_registry_and_presets(tmp_path):
    """输入正式注册的学生案例，输出保留原标识的画像、证据和 D 验证结果。"""
    assert TEAM.list_cases is loader.list_cases
    assert TEAM.load_dataset is loader.load_dataset
    assert TEAM.profile_dataframe is profiler.profile_dataframe
    assert TEAM.run_rule_checks is rule_checks.run_rule_checks
    with TestClient(create_app(FileStore(tmp_path), TEAM)) as client:
        assert all("file" not in x for x in client.get("/api/cases").json())
        task = client.post(
            "/api/tasks",
            json={"case_id": "demo_02", "mode": "diagnose", "goal": "检查数据"},
        ).json()
        state = client.get("/api/tasks/" + task["task_id"] + "/result").json()
        assert state["status"] == "succeeded" and state["result"]["source"] == "B"
        assert state["profile"]["fields"] == ["name", "score"]
        assert state["profile"]["numeric_summary"]["score"]["median"] == 90
        assert [i["evidence"] for i in state["issues"]] == [["r2"], ["r4"]]
        assert state["executions"][0]["verification"]["checks"]["d_evidence"]


def test_b_four_checks_and_stream(tmp_path, monkeypatch):
    """输入十行模拟订单 CSV，输出四类问题、物理行号和六条 SSE 消息。"""
    monkeypatch.setenv("TRACE_ENABLED", "true")
    raw = sample_orders()
    with TestClient(create_app(FileStore(tmp_path), TEAM)) as client:
        res = client.post("/api/datasets/upload", files={"file": ("orders.csv", raw)})
        uid = res.json()["dataset_id"]
        task = client.post(
            "/api/tasks",
            json={"dataset_id": uid, "mode": "diagnose", "goal": "诊断数据质量"},
        ).json()
        path = "/api/tasks/" + task["task_id"]
        state = client.get(path + "/result").json()
        assert state["status"] == "succeeded"
        p = state["profile"]
        assert p["source"] == "B" and p["rows"] == 10 and p["column_count"] == 5
        assert p["missing_summary"]["amount"]["row_ids_sample"] == [4]
        assert p["duplicates"] == 1 and p["duplicate_summary"]["duplicate_rows"] == 2
        assert state["explanation"]["facts"]["issue_counts"] == {
            "missing": 1,
            "duplicate": 1,
            "type_or_format_error": 3,
            "iqr_outlier": 2,
        }
        issues = state["issues"]
        assert {i["issue_type"] for i in issues} == set(
            rule_checks.ISSUE_TYPES.values()
        )
        assert {i["rule"]: i["evidence"] for i in issues if "rule" in i} == {
            "mixed_numeric": [8],
            "invalid_date": [9],
            "whitespace": [7],
        }
        assert [i["evidence"] for i in issues if i["issue"] == "duplicate"] == [[6]]
        assert {
            i["field"]: i["evidence"] for i in issues if i["issue"] == "iqr_outlier"
        } == {"delivery_minutes": [10], "amount": [11]}
        verdict = state["executions"][0]["verification"]
        assert verdict["passed"] and all(verdict["checks"].values())
        assert any(
            c["evidence"]["issue"] == "type_or_format_error"
            for c in state["candidate_issues"]
        )
        stream = client.get(path + "/stream").text
        events = [
            json.loads(line[6:])
            for line in stream.splitlines()
            if line.startswith("data: ")
        ]
        assert [e["stage"] for e in events if e["event"] == "message.start"] == [
            "analysis",
            "plan",
            "execution",
            "verification",
            "conclusion",
            "report",
        ]
        assert any(
            e.get("data", {}).get("numeric_summary") == p["numeric_summary"]
            for e in events
        )
        assert any(e.get("data", {}).get("groups") == issues for e in events)
        report = client.get(path + "/report?format=md").text
        assert "类型或格式规则命中 3 次" in report
        model = json.dumps(profile_context(p, issues), ensure_ascii=False)
        trace = (tmp_path / task["task_id"] / "runtime.json").read_text("utf8")
        for private in ("zone-6", "2030-02-31", "test-6"):
            assert private not in stream + report + model + trace
        assert (tmp_path / "uploads/csv" / (uid + ".csv")).read_bytes() == raw


def test_b_numeric_buckets():
    """输入数字与数量分档混排的字段，输出待核实提示，保留原分类。"""
    table = parse_table(b"Dependents\n0\n1\n2\n3+\n", "csv")
    info = dict(dataset_id="buckets", filename="sample.csv", **describe_upload(table))
    profile = TEAM.profile_dataframe(table.records, info)
    (issue,) = TEAM.run_rule_checks(table.records, profile)
    assert issue["rule"] == "mixed_numeric" and "分档" in issue["description"]
    assert issue["evidence"] == [5] and table.records[-1][1] == ("3+",)


def test_b_evidence_tampering_and_bounds():
    """输入有空行及业务编号的长表，输出完整计数和限长证据，并拒绝篡改行号与计数。"""
    raw = "row_id,city,amount\n\n" + "".join(f"a{i}, test ,{i}\n" for i in range(30))
    table = parse_table(raw.encode(), "csv")
    meta = dict(dataset_id="test", filename="test.csv", **describe_upload(table))
    modules = upload_modules(TEAM, table, meta)
    rows, info = modules.load_dataset("test")
    p = modules.profile_dataframe(rows, info)
    issues = modules.run_rule_checks(rows, p)
    assert len(issues) == 1 and issues[0]["count"] == 30
    assert issues[0]["evidence"] == list(range(3, 13))
    ctx = {"tool": "run_rule_checks", "profile": p, "rows": rows}
    assert TEAM.verify_result(ctx, {"issues": issues})["passed"]
    for k, v in [
        ("count", 10),
        ("evidence", [3, 4, 999]),
        ("evidence", [4, 5]),
        ("rule", "invalid_date"),
    ]:
        changed = deepcopy(issues)
        changed[0][k] = v
        assert not TEAM.verify_result(ctx, {"issues": changed})["passed"]

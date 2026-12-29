"""使用真实 C 和 D 算法，独立文件存储，不调用外部模型。"""

import json
from dataclasses import replace

import numpy as np
import pytest
from fastapi.testclient import TestClient

from agent.store import FileStore
from api.routes import create_app
from main import TEAM


@pytest.fixture
def client(tmp_path):
    """输入临时存储，输出使用正式算法的本地客户端。"""
    with TestClient(create_app(FileStore(tmp_path), TEAM)) as c:
        yield c


def upload(client, content):
    """输入测试表格，输出入库后数据集描述。"""
    r = client.post("/api/datasets/upload", files={"file": ("data.csv", content)})
    assert r.status_code == 201, r.text
    return r.json()


def submit(client, mode, params, uid=None):
    """输入模式和参数，输出任务路径与实际结果。"""
    target = {"dataset_id": uid} if uid else {"case_id": "demo_01"}
    r = client.post(
        "/api/tasks",
        json={**target, "mode": mode, "params": params, "goal": "核查数据"},
    )
    assert r.status_code == 202, r.text
    path = "/api/tasks/" + r.json()["task_id"]
    return path, client.get(path + "/result").json()


def test_real_completion(client, tmp_path):
    """输入含两种缺失标记、编号和文本的表，输出保留原值的补全矩阵与 D 验证。"""
    data = "row_id,x,y,city\nr1,1,?,A\nr2,2,20,B\nr3,,30,C\nr4,4,40,D\nr5,5,50,E"
    info = upload(client, data)
    assert info["numeric_columns"] == ["x", "y"]
    assert set(info["modes"]) == {"diagnose", "completion", "anomaly"}
    path, state = submit(client, "completion", {"rank": 1}, info["dataset_id"])
    assert state["status"] == "succeeded"
    result = state["result"]
    assert result["mode"] == "real_completion" and result["metrics"] is None
    assert result["prediction"][1] == [2.0, 20.0]
    assert [(r["row_id"], r["column_name"]) for r in result["imputed_cells"]] == [
        ("r1", "y"),
        ("r3", "x"),
    ]
    assert state["executions"][-1]["verification"]["checks"]["visible_unchanged"]
    assert client.get(path + "/report?format=json").json()["result"] == result
    assert next((tmp_path / "uploads/csv").glob("*.csv")).read_bytes() == data.encode()
    frames = [
        json.loads(line[6:])
        for line in client.get(path + "/stream").text.splitlines()
        if line.startswith("data: ")
    ]
    assert sum(e["event"] == "message.start" for e in frames) == 6
    assert any(len(e.get("data", {}).get("imputed_cells", [])) == 2 for e in frames)


def test_controlled(client):
    """输入原有遮蔽参数，输出只在隐藏位置计算的两种误差。"""
    _, state = submit(client, "completion", {"missing_rate": 0.2, "seed": 42})
    assert state["status"] == "succeeded"
    prediction = state["result"]
    assert prediction["source"] == "C"
    assert prediction["metrics"]["n_evaluated"] == 5
    assert prediction["metrics"]["rmse"] >= prediction["metrics"]["mae"] > 0
    assert state["metrics"] == prediction["metrics"]


def test_detect(client):
    """输入无标签样例和有标签数据，输出 D 逐行预测并核对评估标签隔离。"""
    _, state = submit(client, "anomaly", {})
    result = state["result"]
    assert result["source"] == "D" and result["verified"]
    assert result["metrics"] is None and result["issues"][0]["row_id"] == "n4"
    assert len(result["predictions"]) == 12
    outputs = []
    for invert in (0, 1):
        raw = "x,y,flag\n" + "\n".join(
            f"{100 if i == 11 else i % 3 + 2},{10 + i % 4},{int(i == 11) ^ invert}"
            for i in range(20)
        )
        info = upload(client, raw)
        _, doc = submit(client, "anomaly", {"label_column": "flag"}, info["dataset_id"])
        assert "flag" not in doc["profile"]["fields"]
        outputs.append(doc["result"])
    assert outputs[0]["predictions"] == outputs[1]["predictions"]
    assert (
        outputs[0]["metrics"]["accuracy"] == 1
        and outputs[1]["metrics"]["accuracy"] == 0
    )
    assert outputs[0]["row_ids"] == list(range(2, 22))


def test_review(client):
    """输入样本不足和非法配置，输出待复核状态或入队前的请求错误。"""
    uid = upload(client, "x,y\n1,2\n3,4\n5,6")["dataset_id"]
    _, state = submit(client, "anomaly", {}, uid)
    assert state["status"] == "needs_review" and "result" not in state
    for mode, params in [
        ("completion", {}),
        ("completion", {"rank": 8}),
        ("anomaly", {"label_column": "x"}),
        ("anomaly", {"numeric_columns": ["z"]}),
    ]:
        r = client.post(
            "/api/tasks",
            json={"mode": mode, "goal": "核查", "dataset_id": uid, "params": params},
        )
        assert r.status_code == 422


def test_semantic_precheck(tmp_path):
    """输入本机模型候选关系及订单表，输出两轮工具调用和 D 验证的金额差额。"""
    import numpy as np

    from contracts import Provider
    from mocks.model_server import fake_models

    rng = np.random.default_rng(2026)
    prices = rng.integers(8, 60, 160)
    qty = rng.integers(1, 22, 160)
    raw = "price,qty,amount\n" + "\n".join(
        f"{p},{q},{p * q + (300 if i == 79 else 0)}"
        for i, (p, q) in enumerate(zip(prices, qty))
    )
    with fake_models() as (url, calls):
        provider = Provider(name="precheck", model="precheck", base_url=url)
        with TestClient(create_app(FileStore(tmp_path), TEAM, [provider])) as c:
            uid = upload(c, raw)["dataset_id"]
            path, state = submit(c, "anomaly", {}, uid)
            assert state["status"] == "succeeded", state["message"]
            assert [e["tool"] for e in state["executions"]] == [
                "run_rule_checks",
                "run_anomaly",
            ]
            assert len(calls) == 4
            result = state["result"]
            assert result["relationships"]["accepted"] == 1
            assert len(result["predictions"]) == 160
            hit = next(item for item in result["issues"] if item["row_id"] == 81)
            assert hit["difference"] == 300 and hit["source"] == "semantic"
            assert "predictions" not in calls[-1]["messages"][-1]["content"]
            events = c.get(path + "/stream").text
            assert events.count("event: message.start") == 9
            assert "event: task.end" in events


def test_bad_output(tmp_path):
    """输入被改动的可见单元格，输出 D 拒绝结果，禁止发布。"""

    def corrupt(masked, mask, params):
        """输入 C 预处理结果，输出故意改动可见值的测试副本。"""
        result = TEAM.run_completion(masked, mask, params)
        for i, row in enumerate(result["imputed_mask"]):
            for j, hidden in enumerate(row):
                if not hidden:
                    result["prediction"][i][j] += 1
                    return result

    team = replace(TEAM, run_completion=corrupt)
    with TestClient(create_app(FileStore(tmp_path), team)) as c:
        _, state = submit(c, "completion", {"missing_rate": 0.2, "seed": 42})
        assert state["status"] == "needs_review" and "result" not in state
        assert not state["executions"][-1]["verification"]["checks"][
            "visible_unchanged"
        ]


def test_direct_tools():
    """输入正式工具登记表和模拟数据，输出函数绑定、掩码和验证结果的断言。"""
    from tools import completion, verifier
    from tools.anomaly import report

    assert TEAM.prepare_completion is completion.prepare_completion
    assert TEAM.run_completion is completion.run_completion
    assert TEAM.prepare_anomaly is report.prepare_anomaly
    assert TEAM.run_anomaly is report.detect_for_a
    assert TEAM.verify_result is verifier.verify_result
    rows, meta = TEAM.load_dataset("demo_01")
    profile = TEAM.profile_dataframe(rows, meta)
    params = {"missing_rate": 0.2, "seed": 42}
    masked, mask = TEAM.prepare_completion(rows, profile, params)
    assert masked.n_evaluated == 5 and np.isnan(masked.values[~mask]).all()
    with pytest.raises(ValueError, match="掩码"):
        TEAM.run_completion(masked, ~mask, params)
    result = TEAM.run_completion(masked, mask, params)
    result["mode"] = "real_completion"
    context = {
        "tool": "run_completion",
        "rows": rows,
        "profile": profile,
        "task": {"params": params},
    }
    assert not TEAM.verify_result(context, result, {})["passed"]

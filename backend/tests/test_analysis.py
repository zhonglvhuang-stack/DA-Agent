"""使用本机 HTTP 模型替身核对分析、规划与解释之间的数据边界。"""

import json
from dataclasses import replace
from unittest.mock import Mock

import pytest
from fastapi.testclient import TestClient

from agent.analysis import analyze
from agent.store import FileStore
from api.routes import create_app
from contracts import Provider, Task
from mocks.model_server import fake_models
from mocks.team import TEAM


def run_case(root, model, team=TEAM, mode="diagnose"):
    """输入：临时目录、模拟行为、模块和治理模式。输出：任务结果、请求序列与报告。"""
    with fake_models() as (url, calls):
        provider = Provider(name=model, model=model, base_url=url)
        with TestClient(create_app(FileStore(root), team, [provider])) as client:
            response = client.post(
                "/api/tasks",
                json={
                    "case_id": "demo_02" if mode == "diagnose" else "demo_01",
                    "mode": mode,
                    "goal": "检查数据",
                    "params": {},
                },
            )
            path = "/api/tasks/" + response.json()["task_id"]
            state = client.get(path + "/result").json()
            markdown = client.get(path + "/report?format=md").text
            prompts = [json.loads(call["messages"][1]["content"]) for call in calls]
            return state, prompts, markdown


def test_analysis_pipeline(tmp_path):
    """输入：缺失和重复案例。输出：模型引用的统计、规划上下文、验证后解读与报告一致。"""
    state, prompts, report = run_case(tmp_path, "direct")
    analysis, plan, explanation = prompts
    assert analysis["stage"] == "analyzing" and explanation["stage"] == "explaining"
    assert "张三" not in str(prompts)
    candidates = state["candidate_issues"]
    assert plan["candidate_issues"] == candidates and plan["issues"] == []
    assert all(c["status"] == "pending" for c in candidates)
    assert [c["evidence"]["issue"] for c in candidates] == ["missing", "duplicate"]
    assert [i["evidence"] for i in state["issues"]] == ["r2", "r4"]
    assert explanation["verified_result"]["issue_counts"] == {"missing": 1, "duplicate": 1}
    assert state["explanation"]["source"] == "model"
    assert (
        state["explanation"]["interpretation"] in report and candidates[0]["hypothesis"] in report
    )
    events = (tmp_path / state["task_id"] / "events.jsonl").read_text(encoding="utf-8")
    assert [json.loads(e)["stage"] for e in events.splitlines()] == [
        "queued",
        "profile",
        "analyzing",
        "planning",
        "executing",
        "verifying",
        "explaining",
        "report",
        "done",
    ]


def test_precheck_and_explanation(tmp_path):
    """输入：预检后执行异常检测。输出：保留候选问题，只解释最后的可疑行总数。"""
    state, prompts, _ = run_case(tmp_path, "precheck", mode="anomaly")
    analysis, first, second, final = prompts
    assert analysis["profile"]["iqr_outliers"] == {"x": 1, "y": 0}
    assert first["candidate_issues"] == second["candidate_issues"] == state["candidate_issues"]
    assert second["issues"][0]["evidence"] == "n5"
    assert final["verified_result"]["flagged"] == 1
    assert "row_ids" not in str(final) and "scores" not in str(final)
    assert "n4" not in str(prompts) and "150" not in str(prompts)


@pytest.mark.parametrize("name, attempts", [("invent", 1), ("bad_analysis", 2)])
def test_analysis_rejected(tmp_path, name, attempts):
    """输入：伪造证据编号或错误结构。输出：分析未通过时禁止规划和执行。"""
    state, prompts, _ = run_case(tmp_path, name)
    assert state["status"] == "needs_review" and not state["rounds"] and not state["executions"]
    assert len(prompts) == attempts and "explanation" not in state


def test_rejected_has_no_explanation(tmp_path):
    """输入：验证拒绝。输出：不请求模型解释，不发布失败结果。"""
    team = replace(
        TEAM, verify_result=Mock(return_value={"passed": False, "checks": {"ok": False}})
    )
    state, prompts, report = run_case(tmp_path, "direct", team)
    assert state["status"] == "needs_review" and len(prompts) == 2
    assert "explanation" not in state and "已验证结果" not in report


def test_explanation_failure(tmp_path):
    """输入：两次不合规解读。输出：仅保留本地事实摘要和明确提示。"""
    state, prompts, report = run_case(tmp_path, "bad_explanation")
    assert state["status"] == "succeeded" and len(prompts) == 4
    assert state["explanation"]["source"] == "local"
    assert state["explanation"]["warning"] in report and "2 条问题" in report


def test_local_evidence():
    """输入：空画像统计和 B 提供的额外规则。输出：不虚构问题，仅引用有证据的记录。"""
    import asyncio

    task = Task(case_id="demo_02", mode="diagnose", goal="核查字段")
    profile = {"rows": 5, "fields": ["x"], "file": "test.csv"}
    assert asyncio.run(analyze(task, profile, [], None, {})) == []
    rules = [{"issue": "format", "field": "x", "evidence": "r1", "secret": "hidden"}]
    (candidate,) = asyncio.run(analyze(task, profile, rules, None, {}))
    assert candidate["evidence"]["evidence"] == "r1" and "secret" not in str(candidate)

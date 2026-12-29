"""验证面向前端的 SSE 契约，不调用外部 API。"""

import json
from dataclasses import replace
from unittest.mock import Mock

from fastapi.testclient import TestClient

from agent.store import FileStore
from api.routes import create_app
from contracts import Provider
from mocks.model_server import fake_models
from mocks.team import TEAM


def frames(client, task, **options):
    """输入连接和任务，输出 SSE 业务事件列表。"""
    res = client.get("/api/tasks/" + task + "/stream", **options)
    assert res.headers["content-type"].startswith("text/event-stream")
    return [
        json.loads(line[6:])
        for line in res.text.splitlines()
        if line.startswith("data: ")
    ]


def test_stream(tmp_path, monkeypatch):
    """输入已关闭跟踪的单轮任务，输出六条独立消息和可断点续读的完整序列。"""
    monkeypatch.setenv("TRACE_ENABLED", "false")
    with TestClient(create_app(FileStore(tmp_path), TEAM)) as c:
        task = c.post(
            "/api/tasks",
            json={"goal": "诊断", "mode": "diagnose", "case_id": "demo_02"},
        ).json()["task_id"]
        events = frames(c, task)
        assert [e["event_id"] for e in events] == list(range(1, len(events) + 1))
        starts = [e for e in events if e["event"] == "message.start"]
        assert [e["stage"] for e in starts] == [
            "analysis",
            "plan",
            "execution",
            "verification",
            "conclusion",
            "report",
        ]
        for item in starts:
            group = [e for e in events if e.get("message_id") == item["message_id"]]
            assert group[0] == item and group[-1]["event"] == "message.end"
            if item["stage"] != "report":
                assert group[-1]["text"] == "".join(
                    e["text"] for e in group if e["event"] == "message.delta"
                )
                assert "downloads" not in str(group)
        assert events[-1]["event"] == "task.end" and events[-1]["status"] == "succeeded"
        assert events[-3]["data"]["downloads"]["json"].endswith("format=json")
        assert "reason" not in str(events) and "payload" not in str(events)
        assert (
            frames(c, task, headers={"Last-Event-ID": str(len(events) - 3)})
            == events[-3:]
        )
        assert frames(c, task, params={"after": len(events) - 4}) == events[-4:]
        assert c.get("/api/tasks/missing/stream").status_code == 404


def test_rounds_stream(tmp_path):
    """输入先预检再检测的任务，输出互不覆盖的两轮卡片。"""
    with fake_models() as (url, calls):
        model = Provider(name="test", model="precheck", base_url=url)
        with TestClient(create_app(FileStore(tmp_path), TEAM, [model])) as c:
            task = c.post(
                "/api/tasks",
                json={"case_id": "demo_01", "mode": "anomaly", "goal": "检查异常"},
            ).json()["task_id"]
            events = frames(c, task)
            starts = [e for e in events if e["event"] == "message.start"]
            assert len({e["message_id"] for e in starts}) == 9
            assert [e["round"] for e in starts] == [0, 1, 1, 1, 2, 2, 2, 0, 0]
            assert len(calls) == 4


def test_invalid_verification_stream(tmp_path):
    """输入验证失败，输出复核提示，不下发未验证预测或成功结论。"""
    team = replace(
        TEAM,
        verify_result=Mock(return_value={"passed": False, "checks": {"shape": False}}),
    )
    with TestClient(create_app(FileStore(tmp_path), team)) as c:
        task = c.post(
            "/api/tasks",
            json={
                "case_id": "demo_01",
                "mode": "completion",
                "goal": "补全",
                "params": {"missing_rate": 0.2, "seed": 42},
            },
        ).json()["task_id"]
        events = frames(c, task)
        assert events[-1]["status"] == "needs_review"
        assert "prediction" not in str(events) and "conclusion" not in str(events)
        assert events[-3]["data"]["kind"] == "review"
        assert any(e.get("status") == "rejected" for e in events)

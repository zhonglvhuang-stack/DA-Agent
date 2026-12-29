"""检查系统提示词的文件加载和实际 HTTP 请求。"""

from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from agent.prompts import RETRY_SUFFIX, _read
from agent.store import FileStore
from api.routes import create_app
from contracts import Provider
from mocks.model_server import fake_models
from mocks.team import TEAM


def test_system_messages(tmp_path):
    """输入一次需要重试的规划任务，输出与三个独立文件一致的系统消息。"""
    folder = Path(__file__).resolve().parents[1] / "agent" / "prompts"
    with fake_models() as (url, calls):
        provider = Provider(name="retry", model="retry", base_url=url)
        with TestClient(create_app(FileStore(tmp_path), TEAM, [provider])) as client:
            response = client.post(
                "/api/tasks",
                json={"case_id": "demo_02", "mode": "diagnose", "goal": "检查数据"},
            )
            assert response.status_code == 202
        expected = ["analysis", "planner", "planner", "explanation"]
        for index, (call, stage) in enumerate(zip(calls, expected, strict=True)):
            system, user = call["messages"]
            text = (folder / f"{stage}.md").read_text(encoding="utf-8-sig").strip()
            assert system == {
                "role": "system",
                "content": text + (RETRY_SUFFIX if index == 2 else ""),
            }
            assert user["role"] == "user"


def test_prompt_files(tmp_path):
    """输入缺失、空白、编码错误和带 BOM 的文件，输出明确错误或可发送的正文。"""
    path = tmp_path / "planner.md"
    with pytest.raises(RuntimeError, match="planner.md"):
        _read(path)
    for invalid in (b" \r\n", b"\xff"):
        path.write_bytes(invalid)
        with pytest.raises(RuntimeError, match="planner.md"):
            _read(path)
    path.write_text("检查任务\n保留换行\n", encoding="utf-8-sig")
    assert _read(path) == "检查任务\n保留换行"

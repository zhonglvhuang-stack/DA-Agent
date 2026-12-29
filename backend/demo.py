"""无需密钥。使用本地兼容接口测试前端选模型，完整走一遍 FastAPI 和真实 SDK。"""

import json
from pathlib import Path

from fastapi.testclient import TestClient

from agent.store import FileStore
from api.routes import create_app
from contracts import Provider
from mocks.model_server import fake_models
from mocks.team import TEAM

ROOT = Path(__file__).resolve().parent


def demo():
    """输入：fixtures/requests.json 中的三组请求。输出：任务编号、执行轨迹和两种报告。"""
    # samples 包含三份模拟用户请求，每份字典对应一次 POST /api/tasks。
    samples = json.loads((ROOT / "fixtures/requests.json").read_text(encoding="utf-8"))
    with fake_models() as (url, _):
        # precheck 会先检查规则再执行目标工具，direct 直接建议执行目标工具。
        providers = [Provider(name=name, base_url=url, model=name) for name in ["precheck", "direct"]]
        app = create_app(FileStore(ROOT / "outputs"), TEAM, providers, planner_label="mock-http")
        with TestClient(app) as client:
            print("前端可选模型", client.get("/api/models").json())
            for sample in samples:
                # 模拟 Vue 用户按任务选择一个模型，只有补全示例走两轮。
                sample = sample | {
                    "model_id": "precheck" if sample["mode"] == "completion" else "direct"
                }
                response = client.post("/api/tasks", json=sample)
                response.raise_for_status()
                # task_id 标识刚才提交的这一次运行，查询结果与下载报告都用它。
                task_id = response.json()["task_id"]
                path = "/api/tasks/" + task_id
                # TestClient 会等后台任务完成再返回。真实 Vue 页面需先轮询进度，结束后再取结果。
                state = client.get(path + "/result").json()
                print(sample["mode"], task_id, state["status"])
                for turn in state["rounds"]:
                    print(
                        "  ",
                        turn["round"],
                        turn["model_id"],
                        turn["plan"],
                    )
                if state["status"] != "succeeded":
                    raise RuntimeError(state["message"])
                for fmt in ("json", "md"):
                    client.get(path + "/report?format=" + fmt).raise_for_status()
                print("  ", ROOT / "outputs" / task_id / "report.md")


if __name__ == "__main__":
    demo()

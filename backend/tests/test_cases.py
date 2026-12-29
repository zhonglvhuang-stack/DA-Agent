"""全量目录与常规案例选择的边界。"""

from fastapi.testclient import TestClient

from agent.store import FileStore
from api.routes import create_app
from contracts import Task
from mocks.team import TEAM

HEADERS = {"X-Admin-Token": "catalog-test"}


def test_catalog_access_and_history(tmp_path, monkeypatch):
    """输入已下线案例和重复任务，输出管理员可见的去重目录和可追溯任务编号。"""
    monkeypatch.setenv("MODEL_ADMIN_TOKEN", HEADERS["X-Admin-Token"])
    store = FileStore(tmp_path)
    for key in ("retired", "demo_01", "demo_01"):
        task = Task(case_id=key, goal="不应泄露的请求", mode="diagnose")
        store.new_task(task, "mock", "mock")
    extra = {
        "case_id": "extra",
        "source": "benchmark",
        "name": "扩展",
        "modes": ["diagnose"],
    }
    with TestClient(
        create_app(store, TEAM, additional_cases=[(extra, TEAM)])
    ) as client:
        presets = client.get("/api/cases").json()
        assert presets == [*TEAM.list_cases(), extra]
        assert client.get("/api/cases/all").status_code == 401
        assert (
            client.get("/api/cases/all", headers={"X-Admin-Token": "bad"}).status_code
            == 401
        )
        res = client.get("/api/cases/all", headers=HEADERS)
        assert res.headers["cache-control"] == "no-store"
        assert "不应泄露" not in res.text and "snapshot" not in res.text
        body = res.json()
        assert body["total"] == len(presets) + 1 and body["task_count"] == 3
        items = {item["case_id"]: item for item in body["items"]}
        assert all("tasks" not in item for item in body["items"])
        assert items["demo_01"]["task_count"] == 2
        assert not items["retired"]["available"] and items["retired"]["modes"] == []
        assert items["retired"]["kind"] == "history"
        assert items["extra"]["available"] and "latest_task" not in items["extra"]
        assert (
            client.post(
                "/api/tasks",
                json={"case_id": "retired", "mode": "diagnose", "goal": "检查"},
            ).status_code
            == 422
        )
        full = client.get("/api/cases/all?include_tasks=true", headers=HEADERS).json()
        for item in full["items"]:
            tasks = item["tasks"]
            assert len(tasks) == item["task_count"]
            assert item.get("latest_task") == next(iter(tasks), None)
            assert tasks == sorted(
                tasks, key=lambda t: (t["updated_at"], t["task_id"]), reverse=True
            )
            for task in tasks:
                assert client.get("/api/tasks/" + task["task_id"]).status_code == 200


def test_catalog_uploads(tmp_path, monkeypatch):
    """输入两个同名上传和一份缺失原件，输出独立编号与可用性，不读取原始行。"""
    monkeypatch.setenv("MODEL_ADMIN_TOKEN", HEADERS["X-Admin-Token"])
    with TestClient(create_app(FileStore(tmp_path), TEAM)) as client:
        file = ("重复.csv", b"name,amount\nprivate_cell,1\nother,2\n")
        first, second = [
            client.post("/api/datasets/upload", files={"file": file}).json()[
                "dataset_id"
            ]
            for _ in range(2)
        ]
        (tmp_path / "uploads/csv" / (first + ".csv")).unlink()
        res = client.get("/api/cases/all?include_tasks=true", headers=HEADERS)
        assert "private_cell" not in res.text and "uploads/" not in res.text
        items = {
            i["dataset_id"]: i for i in res.json()["items"] if i["kind"] == "upload"
        }
        assert (
            len(items) == 2
            and not items[first]["available"]
            and items[first]["modes"] == []
        )
        assert items[second]["available"] and items[second]["tasks"] == []
        assert items[second]["rows"] == 2 and items[second]["columns"] == 2
        assert "case_id" not in items[second]

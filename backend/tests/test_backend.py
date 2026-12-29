"""联调、保护检查和个人代码注释约定。所有请求均限本地。"""

import ast
import json
from dataclasses import replace
from pathlib import Path
from unittest.mock import Mock

import pytest
from fastapi.testclient import TestClient

from agent import PROJECT_NAME
from agent.model_configs import ConfigCreate
from agent.mysql_store import MySQLStore
from agent.store import FileStore
from api.routes import create_app
from contracts import Provider
from mocks.model_server import fake_models
from mocks.team import TEAM

ROOT = Path(__file__).resolve().parents[1]
SAMPLES = json.loads((ROOT / "fixtures/requests.json").read_text(encoding="utf-8"))


def submit(client, body):
    """输入：测试客户端和任务。输出：任务路径与终态快照。"""
    response = client.post("/api/tasks", json=body)
    assert response.status_code == 202 and response.json()["status"] == "queued"
    path = "/api/tasks/" + response.json()["task_id"]
    state = client.get(path + "/result").json()
    assert state["status"] == client.get(path).json()["status"]
    return path, state


def test_project_name(tmp_path, monkeypatch):
    """输入新部署和已有部署配置，输出一致的项目标题及可覆盖的默认库名。"""
    monkeypatch.delenv("MYSQL_DATABASE", raising=False)
    assert MySQLStore().database == "da_agent"
    monkeypatch.setenv("MYSQL_DATABASE", "data_governance")
    assert MySQLStore().database == "data_governance"
    snapshot = json.loads((ROOT / "docs/openapi.json").read_text(encoding="utf-8"))
    assert snapshot["info"]["title"] == PROJECT_NAME == "DA-Agent"
    with TestClient(create_app(FileStore(tmp_path), TEAM)) as client:
        assert client.get("/openapi.json").json()["info"]["title"] == PROJECT_NAME
        assert PROJECT_NAME in client.get("/docs").text
        path, state = submit(client, SAMPLES[1])
        assert client.get(path + "/report?format=md").text.splitlines()[0] == "# 数据治理报告（联调）"
        html = FileStore(tmp_path).read_trace(state["task_id"], "html")
        assert f"<title>{PROJECT_NAME} · 执行实录</title>" in html


@pytest.mark.parametrize("body", SAMPLES)
def test_full_path(tmp_path, body):
    """输入：三个任务样例。输出：核对报告、数据映射、调用记录与原件完整性。"""
    originals = {p: p.read_bytes() for p in (ROOT / "fixtures").glob("*.csv")}
    with TestClient(create_app(FileStore(tmp_path), TEAM, [])) as client:
        assert client.get("/health").json()["planner_source"] == "mock"
        assert len(client.get("/api/cases").json()) == 2
        path, state = submit(client, body)
        assert state["status"] == "succeeded"
        assert state["executions"][0]["status"] == "verified"
        assert client.get(path + "/report?format=json").json() == state
        assert state["task_id"] in client.get(path + "/report?format=md").text
        assert client.get(path + "/report?format=html").status_code == 422
        if body["mode"] == "diagnose":
            assert [i["evidence"] for i in state["issues"]] == ["r2", "r4"]
        elif body["mode"] == "completion":
            # 联调样例已扩为 12 行，模拟工具零填充数随遮蔽比例变化。
            assert sum(v == 0 for row in state["result"]["prediction"] for v in row) == 5
        else:
            assert state["result"]["row_ids"][state["result"]["labels"].index(1)] == "n4"
    assert all(p.read_bytes() == content for p, content in originals.items())


@pytest.mark.parametrize(
    "change",
    [
        {"case_id": "../secret"},
        {"case_id": "demo_02"},
        {"mode": "other"},
        {"params": {"missing_rate": 0.8, "seed": 1}},
        {"params": {"missing_rate": 0.2, "seed": True}},
        {"params": {"missing_rate": 0.2, "seed": 1, "file": "other"}},
        {"file": "other"},
    ],
)
def test_bad_request(tmp_path, change):
    """输入：非法请求。输出：422 且没有建立工作目录。"""
    with TestClient(create_app(FileStore(tmp_path), TEAM, [])) as client:
        assert client.post("/api/tasks", json=SAMPLES[1] | change).status_code == 422
        assert client.get("/api/tasks/unknown").status_code == 404
    assert not list(tmp_path.iterdir())


def test_model_selection(tmp_path):
    """输入：两个独立的兼容 API 和多个任务。输出：仅请求选定服务，未指定时使用默认服务。"""
    with fake_models() as (first, calls1), fake_models() as (second, calls2):
        providers = [
            Provider(name="cloud", model="direct", api_key="dummy-never-log-me", base_url=first),
            Provider(name="local", model="precheck", base_url=second),
            Provider(name="disabled", model="direct", base_url=first, enabled=False),
        ]
        with TestClient(create_app(FileStore(tmp_path), TEAM, providers)) as client:
            catalog = client.get("/api/models").json()
            assert catalog["default_model_id"] == "cloud"
            assert [m["id"] for m in catalog["models"]] == ["cloud", "local"]
            assert "TEST_DUMMY" not in str(catalog) and first not in str(catalog)
            assert not calls1 and not calls2
            path, state = submit(client, SAMPLES[1] | {"model_id": "local"})
            assert state["status"] == "succeeded" and not calls1 and len(calls2) == 4
            assert client.get(path).json()["model_id"] == "local"
            assert [turn["model_id"] for turn in state["rounds"]] == ["local", "local"]
            _, default = submit(client, SAMPLES[1])
            assert default["model_id"] == "cloud" and len(calls1) == 3 and len(calls2) == 4
            assert "dummy-never-log-me" not in json.dumps(default)
            assert "n4" not in json.dumps(calls1) and "150" not in json.dumps(calls1)
            for invalid in ["disabled", "unlisted", "mock", "http://localhost"]:
                response = client.post("/api/tasks", json=SAMPLES[1] | {"model_id": invalid})
                assert response.status_code == 422 and response.json()["code"] == "INVALID_MODEL"
            assert len(calls1) == 3 and len(calls2) == 4


def test_no_implicit_fallback(tmp_path):
    """输入：选中超时、拒绝或返回坏格式的模型。输出：不会调用其他可用服务。"""
    with fake_models() as (url, calls):
        providers = [
            Provider(name=n, model=n, base_url=url, timeout=0.5 if n == "timeout" else 10)
            for n in ["direct", "timeout", "refuse", "invalid", "retry"]
        ]
        with TestClient(create_app(FileStore(tmp_path), TEAM, providers)) as client:
            for name in ["timeout", "refuse", "invalid", "retry"]:
                _, state = submit(client, SAMPLES[1] | {"model_id": name})
                turn = state["rounds"][0]
                assert state["status"] == ("succeeded" if name == "retry" else "needs_review")
                assert len(turn["attempts"]) == (2 if name in ("invalid", "retry") else 1)
                trace = json.loads(FileStore(tmp_path).read_trace(state["task_id"], "json"))
                requests = [e["data"]["payload"] for e in trace["events"] if e["title"] == "模型请求"]
                assert requests == [c for c in calls if c["model"] == name]
                if name == "timeout":
                    assert turn["error"] == "timeout"
                if name == "refuse":
                    assert turn["attempts"][0]["http_status"] == 503
        assert all(call["model"] != "direct" for call in calls)


@pytest.mark.parametrize("name", ["unknown", "wrong", "invalid", "review"])
def test_no_valid_action(tmp_path, name):
    """输入：模型计划不可执行或要求人工确认。输出：无工具调用，诊断报告不含处理结果。"""
    with fake_models() as (url, _):
        provider = Provider(name=name, model=name, api_key="dummy-never-log-me", base_url=url)
        with TestClient(create_app(FileStore(tmp_path), TEAM, [provider])) as client:
            path, state = submit(client, SAMPLES[1])
            assert state["status"] == "needs_review" and not state["executions"]
            assert "result" not in client.get(path + "/report").json()


def test_bad_mask(tmp_path):
    """输入：错误的可见掩码。输出：工具未被调用。"""
    tool = Mock()
    team = replace(TEAM, prepare_completion=Mock(return_value=([[None]], [[True]])), run_completion=tool)
    with TestClient(create_app(FileStore(tmp_path), team, [])) as client:
        _, state = submit(client, SAMPLES[1])
    assert state["status"] == "needs_review" and "掩码" in state["message"]
    tool.assert_not_called()


def test_verification_failure(tmp_path):
    """输入：D 否决工具结果。输出：立即停止且不发布预测数据。"""
    verifier = Mock(return_value={"passed": False, "checks": {"shape": False}, "reason": "维度错误"})
    with TestClient(
        create_app(FileStore(tmp_path), replace(TEAM, verify_result=verifier), [])
    ) as client:
        path, state = submit(client, SAMPLES[1])
        assert state["status"] == "needs_review" and state["message"] == "维度错误"
        assert (
            "prediction" not in json.dumps(state)
            and "prediction" not in client.get(path + "/report").text
        )
        verifier.assert_called_once()


def test_round_limit(tmp_path):
    """输入：验证器每次均建议继续检查。输出：最多执行三次。"""
    more = {"passed": True, "checks": {"ok": True}, "reason": "继续", "continue": True}
    team = replace(TEAM, verify_result=Mock(return_value=more))
    with TestClient(create_app(FileStore(tmp_path), team, [])) as client:
        _, state = submit(client, SAMPLES[1])
    assert len(state["executions"]) == 3 and state["status"] == "needs_review"
    assert "result" not in state


def test_crash(tmp_path):
    """输入：工具运行抛错。输出：任务失败，不泄露内部信息或提供错误报告。"""
    team = replace(TEAM, run_completion=Mock(side_effect=RuntimeError("private_key")))
    with TestClient(create_app(FileStore(tmp_path), team, [])) as client:
        path, state = submit(client, SAMPLES[1])
        assert state["status"] == "failed" and "private_key" not in str(state)
        html = FileStore(tmp_path).read_trace(state["task_id"], "html")
        assert "run_completion · 异常" in html and "private_key" not in html
        assert state["executions"][0]["status"] == "error"
        assert client.get(path + "/report").status_code == 409


def test_replay(tmp_path):
    """输入：原任务的两轮计划与新任务。输出：离线重新执行，拒绝不匹配的回放。"""
    with fake_models() as (url, _):
        provider = Provider(
            name="precheck", model="precheck", api_key="dummy-never-log-me", base_url=url
        )
        with TestClient(create_app(FileStore(tmp_path), TEAM, [provider])) as client:
            _, original = submit(client, SAMPLES[1])
    tool = Mock(wraps=TEAM.run_completion)
    with TestClient(
        create_app(FileStore(tmp_path), replace(TEAM, run_completion=tool), [], original["task_id"])
    ) as client:
        _, state = submit(client, SAMPLES[1])
        assert state["planner_source"] == "replay" and state["status"] == "succeeded"
        assert [e["tool"] for e in state["executions"]] == ["run_rule_checks", "run_completion"]
        _, failed = submit(client, SAMPLES[2])
        assert failed["status"] == "needs_review"
    tool.assert_called_once()


@pytest.mark.parametrize("host", ["127.0.0.1:3425", "localhost:5001", "[::1]:7890"])
def test_loopback(host):
    """输入：本机各类地址及不同端口。输出：无需环境变量即可作为模型根地址。"""
    url = f"http://{host}/v1"
    assert (
        ConfigCreate(
            base_url=url,
            model="deepseek/deepseek-flash",
            name="deepseek-flash",
            timeout=60,
            enabled=True,
            api_key="test",
        ).base_url
        == url
    )


def test_function_docs():
    """输入：工程中全部 Python 源文件。输出：所有函数都有输入和输出说明。"""
    for file in ROOT.rglob("*.py"):
        tree = ast.parse(file.read_text(encoding="utf-8-sig"))
        for node in ast.walk(tree):
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                doc = ast.get_docstring(node) or ""
                assert "输入" in doc and "输出" in doc, (file, node.name)


def test_lan_clients_and_origins(tmp_path):
    """输入：模拟两台电脑与不同页面来源。输出：IP 和跨域白名单分别生效。"""
    origin = "http://10.158.12.34:5173"
    app = create_app(FileStore(tmp_path), TEAM, origins=[origin], lan_clients=["10.158.12.35"])
    headers = {
        "Origin": origin,
        "Access-Control-Request-Method": "POST",
        "Access-Control-Request-Headers": "content-type,x-admin-token",
    }
    with TestClient(app, client=("10.158.12.35", 4000)) as client:
        response = client.options("/api/tasks", headers=headers)
        assert response.status_code == 200 and response.headers["access-control-allow-origin"] == origin
        assert (
            client.options(
                "/api/tasks", headers=headers | {"Origin": "http://10.158.12.34:3000"}
            ).status_code
            == 400
        )
        assert client.get("/health").status_code == 200
    with TestClient(app, client=("10.158.12.36", 4000)) as client:
        assert (
            client.post(
                "/api/tasks",
                json=SAMPLES[0],
                headers={"Origin": origin, "X-Forwarded-For": "10.158.12.35"},
            ).status_code
            == 403
        )
    with TestClient(app, client=("127.0.0.1", 4000)) as client:
        assert client.get("/health").status_code == 200


def test_all_ipv4(tmp_path):
    """输入：变化的 IPv4 和 Vue 页面地址。输出：允许跨网段访问，仍校验来源和管理员权限。"""
    app = create_app(FileStore(tmp_path), TEAM, lan_clients=["0.0.0.0/0"])
    for host in ("192.168.12.35", "203.0.113.24"):
        with TestClient(app, client=(host, 4000)) as client:
            assert client.get("/health").status_code == 200
            headers = {"Origin": f"http://{host}:5173", "Access-Control-Request-Method": "POST"}
            assert client.options("/api/tasks", headers=headers).status_code == 200
            assert (
                client.options(
                    "/api/tasks", headers=headers | {"Origin": "http://other.example:5173"}
                ).status_code
                == 400
            )
            assert client.get("/api/tasks/example/trace").status_code in (401, 503)
    with TestClient(app, client=("2001:db8::1", 4000)) as client:
        assert client.get("/health").status_code == 403


def test_lan_subnet(tmp_path):
    """输入：不同网段的客户端与页面。输出：网段、端口及本机访问按配置分别校验。"""
    app = create_app(FileStore(tmp_path), TEAM, lan_clients=["192.168.0.0/16"])
    for ip in ("127.0.0.1", "192.168.12.27", "192.168.200.31"):
        with TestClient(app, client=(ip, 4000)) as c:
            assert c.get("/health").status_code == 200
            for origin, status in [
                ("http://192.168.99.11:5173", 200),
                ("http://192.169.0.1:5173", 400),
                ("http://192.168.1.3:5174", 200),
                ("http://192.168.12.27:3000", 200),
                ("https://192.168.12.27:8080", 200),
                ("https://192.168.12.27", 200),
                ("http://192.168.12.27:65535", 200),
                ("http://192.168.12.27:65536", 400),
                ("http://192.168.12.27.example.com:3000", 400),
                ("http://10.0.0.1:8080", 400),
                ("http://localhost:5173", 200),
            ]:
                assert (
                    c.options(
                        "/api/tasks", headers={"Origin": origin, "Access-Control-Request-Method": "POST"}
                    ).status_code
                    == status
                )
    for ip in ("192.167.255.255", "192.169.0.0", "10.1.1.1", "203.0.113.24"):
        with TestClient(app, client=(ip, 4000)) as c:
            assert c.get("/health", headers={"X-Forwarded-For": "192.168.12.27"}).status_code == 403

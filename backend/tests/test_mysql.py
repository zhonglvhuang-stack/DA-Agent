"""可选 MySQL 集成测试。在临时数据目录启动独立实例，绝不读写业务库。"""

import json
import os
import secrets
import socket
import subprocess
import time
from dataclasses import replace
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import Mock

import mysql.connector
import pytest
from fastapi.testclient import TestClient

from agent.mysql_store import MySQLStore, StorageError
from agent.store import FileStore
from api.routes import create_app
from manage_db import import_records
from mocks.team import TEAM

ROOT = Path(__file__).resolve().parents[1]
SAMPLES = json.loads((ROOT / "fixtures/requests.json").read_text(encoding="utf-8"))


@pytest.fixture(scope="module")
def instance(request):
    """输入：MYSQL_TEST_SERVER 指定的 mysqld 路径。输出：隔离的随机端口、用户和临时库配置。"""
    if not os.getenv("MYSQL_TEST_SERVER"):
        pytest.skip("设置 MYSQL_TEST_SERVER 指向本地 mysqld 可启用独立 MySQL 测试")
    exe = Path(os.environ["MYSQL_TEST_SERVER"]).resolve(strict=True)
    temporary = TemporaryDirectory(prefix="da-agent-mysql-")
    request.addfinalizer(temporary.cleanup)
    home = Path(temporary.name)
    data = home / "data"
    log = home / "test.log"
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    # 独立 datadir 和随机密码。忽略本机 my.ini，不操作已安装的 Windows 服务。
    cfg = {
        "STORAGE_ROOT": str(home / "files"),
        "MYSQL_HOST": "127.0.0.1",
        "MYSQL_PORT": str(port),
        "MYSQL_DATABASE": "da_agent",
        "MYSQL_USER": "test_agent",
        "MYSQL_PASSWORD": secrets.token_hex(24),
    }
    args = [
        str(exe),
        "--no-defaults",
        f"--basedir={exe.parent.parent}",
        f"--datadir={data}",
        "--skip-log-bin",
        "--innodb-buffer-pool-size=32M",
        "--console",
    ]
    script = home / "init.sql"
    script.write_text(
        f"CREATE USER 'test_agent'@'127.0.0.1' IDENTIFIED BY '{cfg['MYSQL_PASSWORD']}';\n"
        "GRANT ALL ON da_agent.* TO 'test_agent'@'127.0.0.1';\n"
        "GRANT SHUTDOWN ON *.* TO 'test_agent'@'127.0.0.1';\n",
        encoding="utf-8",
    )
    with log.open("wb") as out:
        subprocess.run(
            [*args, "--initialize"],
            stdout=out,
            stderr=subprocess.STDOUT,
            check=True,
            timeout=90,
        )
        server = subprocess.Popen(
            [
                *args,
                "--bind-address=127.0.0.1",
                "--mysqlx=OFF",
                "--skip-name-resolve",
                f"--port={port}",
                f"--init-file={script}",
            ],
            stdout=out,
            stderr=subprocess.STDOUT,
        )
        connection = None
        try:
            for _ in range(120):
                if server.poll() is not None:
                    raise RuntimeError(f"临时 MySQL 启动失败，检查 {log}")
                try:
                    connection = mysql.connector.connect(
                        host="127.0.0.1",
                        port=port,
                        user=cfg["MYSQL_USER"],
                        password=cfg["MYSQL_PASSWORD"],
                        connection_timeout=2,
                    )
                    break
                except mysql.connector.Error:
                    time.sleep(0.25)
            assert connection is not None
            script.unlink()
            yield cfg
        finally:
            if connection is not None:
                try:
                    with connection.cursor() as cur:
                        cur.execute("SHUTDOWN")
                except mysql.connector.Error:
                    pass
                connection.close()
            try:
                server.wait(timeout=10)
            except subprocess.TimeoutExpired:
                server.terminate()
                server.wait(timeout=5)


@pytest.fixture
def database(instance, monkeypatch):
    """输入：临时实例的测试配置。输出：初始化完成的 MySQLStore。"""

    for key, value in instance.items():
        monkeypatch.setenv(key, value)
    db = MySQLStore()
    db.initialize()
    return db


def test_dataset_index(database, monkeypatch):
    """输入临时库及 CSV，输出跨后端重启可用的索引和任务关联，原始值只存本地。"""
    monkeypatch.setenv("MODEL_ADMIN_TOKEN", "test-catalog")
    with TestClient(create_app(database, TEAM)) as client:
        raw = b"name,amount\nprivate_cell_value,1\nother,\n"
        res = client.post("/api/datasets/upload", files={"file": ("上传.csv", raw)})
        assert res.status_code == 201, res.text
        uid = res.json()["dataset_id"]
    with database.transaction() as cur:
        cur.execute(
            "SELECT file_path,metadata FROM governance_datasets WHERE dataset_id=%s",
            (uid,),
        )
        path, meta = cur.fetchone()
        assert (database.files.root / path).read_bytes() == raw
        assert "private_cell_value" not in meta
    with TestClient(create_app(MySQLStore(), TEAM)) as client:
        assert client.get(f"/api/datasets/{uid}/preview").json()["rows"] == 2
        task = client.post(
            "/api/tasks", json={"dataset_id": uid, "goal": "检查", "mode": "diagnose"}
        ).json()
        state = client.get("/api/tasks/" + task["task_id"] + "/result").json()
        assert state["status"] == "succeeded"
        assert state["profile"]["missing"]["amount"] == 1
        response = client.get(
            "/api/cases/all?include_tasks=true", headers={"X-Admin-Token": "test-catalog"}
        )
        assert response.status_code == 200 and "private_cell_value" not in response.text
        item = next(i for i in response.json()["items"] if i.get("dataset_id") == uid)
        assert item["available"] and item["task_count"] == 1
        assert item["tasks"] == [item["latest_task"]]
        assert item["latest_task"]["task_id"] == task["task_id"]
        assert item["latest_task"]["status"] == "succeeded"


def test_json_dataset_mysql(database):
    """输入 JSON 原件及重启后的数据库连接，输出预览和原件路径校验。"""
    from main import TEAM as team

    raw = b'[{"code":"001","amount":20},{"code":"002","amount":null}]'
    with TestClient(create_app(database, team)) as c:
        res = c.post(
            "/api/datasets/upload",
            files={"file": ("data.json", raw, "application/json")},
        )
        assert res.status_code == 201, res.text
        uid = res.json()["dataset_id"]
    with database.transaction() as cur:
        cur.execute(
            "SELECT file_type,file_path FROM governance_datasets WHERE dataset_id=%s",
            (uid,),
        )
        kind, location = cur.fetchone()
        assert kind == "json" and (database.files.root / location).read_bytes() == raw
    with TestClient(create_app(MySQLStore(), team)) as c:
        assert c.get(f"/api/datasets/{uid}/preview").json()["preview"][1] == {
            "code": "002",
            "amount": "",
        }


def test_integrated_tools_mysql(database):
    """输入真实 C、D 和隔离数据库，输出可重读的补全与逐行异常结果。"""
    from main import TEAM as team
    with TestClient(create_app(database, team)) as client:
        saved = []
        for sample in SAMPLES[1:]:
            task = client.post("/api/tasks", json=sample).json()["task_id"]
            path = "/api/tasks/" + task
            state = client.get(path + "/result").json()
            assert state["status"] == "succeeded"
            assert state["result"]["source"] == (
                "C" if sample["mode"] == "completion" else "D"
            )
            saved.append((path, state))
    with TestClient(create_app(MySQLStore(), team)) as client:
        for path, state in saved:
            assert client.get(path + "/report?format=json").json() == state
            excel = database.download(state["task_id"], "reports", "xlsx")
            raw = excel.read_bytes()
            assert raw.startswith(b"PK") and client.get(state["excel_url"]).content == raw
            excel.write_bytes(b"!" + raw[1:])
            assert client.get(state["excel_url"]).status_code == 503
            excel.write_bytes(raw)
            assert client.get(path + "/timeline").json()["tools"][-1]["passed"] is True


def test_mysql_restart(database):
    """输入：三种任务。输出：重建 app 后任务、报告、事件及回放均可读取。"""
    saved = []
    with TestClient(create_app(database, TEAM, [])) as client:
        assert client.get("/health").json()["storage"] == "mysql"
        for sample in SAMPLES:
            response = client.post(
                "/api/tasks", json=sample | {"goal": "联调测试 🐬 ' ;"}
            )
            task_id = response.json()["task_id"]
            path = f"/api/tasks/{task_id}"
            state = client.get(path + "/result").json()
            assert state["status"] == "succeeded"
            assert state["request"]["goal"].startswith("联调测试 🐬")
            saved.append(state)
    with TestClient(create_app(MySQLStore(), TEAM, [])) as client:
        for state in saved:
            path = "/api/tasks/" + state["task_id"]
            assert client.get(path).json()["status"] == "succeeded"
            assert client.get(path + "/report?format=json").json() == state
            assert state["task_id"] in client.get(path + "/report?format=md").text
            with database.transaction() as cur:
                cur.execute(
                    "SELECT status FROM governance_events WHERE task_id=%s ORDER BY event_id",
                    (state["task_id"],),
                )
                entries = cur.fetchall()
                assert entries[0][0] == "queued" and entries[-1][0] == "succeeded"
    with TestClient(create_app(MySQLStore(), TEAM, [], saved[0]["task_id"])) as client:
        response = client.post(
            "/api/tasks", json=saved[0]["request"] | {"model_id": "replay"}
        )
        assert (
            client.get("/api/tasks/" + response.json()["task_id"]).json()["status"]
            == "succeeded"
        )


def test_mysql_review_and_rollback(database):
    """输入：验证否决和数据库写入失败。输出：不公布预测且快照、事件随事务回滚。"""
    fail = Mock(
        return_value={"passed": False, "reason": "拒绝发布", "checks": {"shape": False}}
    )
    with TestClient(
        create_app(database, replace(TEAM, verify_result=fail), [])
    ) as client:
        task_id = client.post("/api/tasks", json=SAMPLES[1]).json()["task_id"]
        report = client.get("/api/tasks/" + task_id + "/report").json()
        assert report["status"] == "needs_review" and "result" not in report
        state = database.read_record(task_id)
        trace = json.loads(database.read_trace(task_id, "json"))
        assert trace["status"] == "needs_review" and "prediction" not in json.dumps(
            state
        )
        assert any(
            e["title"] == "verify_result · 输入"
            and "prediction" in e["data"]["inputs"]["result"]
            for e in trace["events"]
        )
        assert "拒绝发布" in database.read_trace(task_id, "html")
        # 触发报告主键冲突，让前两条 SQL 必须回滚。
        with pytest.raises(StorageError):
            database.save(
                state, "succeeded", "done", "必须回滚", {"md": "bad", "json": "{}"}
            )
        assert database.read_record(task_id)["status"] == "needs_review"
        with database.transaction() as cur:
            cur.execute(
                "SELECT count(*) FROM governance_events WHERE task_id=%s AND status='succeeded'",
                (task_id,),
            )
            assert cur.fetchone()[0] == 0


def test_mysql_import(database, tmp_path):
    """输入：文件版旧任务。输出：重复导入不覆盖、不重复，报告原样保留。"""
    files = FileStore(tmp_path)
    with TestClient(create_app(files, TEAM, [])) as client:
        task_id = client.post("/api/tasks", json=SAMPLES[0]).json()["task_id"]
    assert import_records(database, tmp_path) == 1
    assert import_records(database, tmp_path) == 0
    assert database.read_record(task_id) == files.read_record(task_id)
    assert json.loads(database.read_trace(task_id, "json")) == json.loads(
        files.read_trace(task_id, "json")
    )
    assert database.read_report(task_id, "md") == files.read_report(task_id, "md")


def test_model_config_api(database, monkeypatch):
    """输入：两个本地兼容 API 及管理操作。输出：密钥加密、实时选用、持久化和删除均通过。"""
    from cryptography.fernet import Fernet

    from mocks.model_server import fake_models

    monkeypatch.setenv("MODEL_ADMIN_TOKEN", "temporary-admin")
    monkeypatch.setenv("MODEL_ENCRYPTION_KEY", Fernet.generate_key().decode())
    route = "/api/model-configs"
    key = "test-only-private-key"
    headers = {"X-Admin-Token": "temporary-admin"}
    with fake_models(key) as (url, calls), fake_models() as (other, unused):
        body = {"base_url": url + "/", "api_key": key, "model": "direct"}
        with TestClient(create_app(database, TEAM, [])) as client:
            assert client.get(route).status_code == 401
            assert client.post(route, json=body).status_code == 401
            assert client.post(route + "/test", json=body).status_code == 401
            client.headers.update(headers)
            assert client.get(route).json() == []
            response = client.post(route + "/test", json=body)
            assert response.json()["ok"] and key not in response.text
            assert client.get(route).json() == []
            assert (
                client.post(
                    route, json=body | {"base_url": "http://169.254.169.254"}
                ).status_code
                == 422
            )
            assert (
                client.post(
                    route, json=body | {"base_url": url + "?key=" + key}
                ).status_code
                == 422
            )
            unauthorized = client.post(
                route + "/test", json=body | {"api_key": "wrong"}
            )
            assert (
                unauthorized.json()["http_status"] == 401
                and not unauthorized.json()["ok"]
            )
            created = client.post(route, json=body)
            assert created.status_code == 201 and key not in created.text
            config = created.json()
            item = route + "/" + config["id"]
            assert config["has_api_key"] and config["base_url"] == url
            assert client.get(item).json() == config and client.get(route).json() == [
                config
            ]
            assert (
                client.post(route, json=body | {"name": config["id"]}).status_code
                == 409
            )
            assert client.get("/api/models").json()["default_model_id"] == config["id"]
            assert client.patch(item, json={"base_url": other}).status_code == 422
            assert not unused
            assert client.patch(item, json={"model": "precheck"}).json()["has_api_key"]
            with database.transaction() as cur:
                cur.execute(
                    "SELECT encrypted_key FROM governance_model_configs WHERE id=%s",
                    (config["id"],),
                )
                ciphertext = bytes(cur.fetchone()[0])
                assert key.encode() not in ciphertext
            assert database.name == "mysql"
            assert client.post(item + "/test").json()["ok"]
            task = client.post(
                "/api/tasks", json=SAMPLES[1] | {"model_id": config["id"]}
            ).json()
            path = "/api/tasks/" + task["task_id"] + "/result"
            result = client.get(path)
            assert result.json()["status"] == "succeeded" and key not in result.text
            assert len(result.json()["rounds"]) == 2
            assert len(calls) == 6 and not unused
            trace_path = "/api/tasks/" + task["task_id"] + "/trace"
            assert (
                client.get(trace_path, headers={"X-Admin-Token": "bad"}).status_code
                == 401
            )
            saved = client.get(trace_path + "?format=json")
            assert key not in saved.text
            events = saved.json()["events"]
            assert [
                e["data"]["payload"] for e in events if e["title"] == "模型请求"
            ] == calls[-4:]
            replies = [e["data"]["content"] for e in events if e["title"] == "模型返回"]
            assert len(replies) == 4
            assert json.loads(replies[0])["candidate_issues"]
            assert (
                json.loads(replies[-1])["interpretation"]
                == result.json()["explanation"]["interpretation"]
            )
            assert replies[1:-1] == [
                r["attempts"][0]["content"] for r in result.json()["rounds"]
            ]
            assert [
                e["data"]["output"]
                for e in events
                if e["title"] == "run_completion · 输出"
            ] == [result.json()["result"]]
            assert sum(e["title"] == "验证裁决" for e in events) == 2
        with TestClient(create_app(MySQLStore(), TEAM, []), headers=headers) as client:
            html = client.get(trace_path)
            assert (
                html.status_code == 200
                and "下一步 · 重新规划" in html.text
                and key not in html.text
            )
            assert client.get(item).json()["model"] == "precheck"
            assert client.patch(item, json={"enabled": False}).status_code == 200
            assert (
                client.post(
                    "/api/tasks", json=SAMPLES[1] | {"model_id": config["id"]}
                ).status_code
                == 422
            )
            assert (
                client.patch(
                    item, json={"api_key": None, "base_url": other, "model": "refuse"}
                ).json()["has_api_key"]
                is False
            )
            bad = client.post(item + "/test").json()
            assert not bad["ok"] and bad["http_status"] == 503
            assert client.delete(item).status_code == 204
            assert (
                client.get(item).status_code == 404 and client.get(route).json() == []
            )
            assert client.get(path).json()["status"] == "succeeded"


def test_disk_files_and_timeline(database, monkeypatch):
    """输入关闭实录的任务，输出可用的时间线与报告，篡改文件时禁止返回正文。"""
    monkeypatch.setenv("TRACE_ENABLED", "false")
    with TestClient(create_app(database, TEAM, [])) as client:
        task = client.post("/api/tasks", json=SAMPLES[0]).json()["task_id"]
        url = "/api/tasks/" + task
        timeline = client.get(url + "/timeline").json()
        assert (
            timeline["events"][0]["stage"] == "queued"
            and timeline["tools"][0]["passed"]
        )
        assert "content" not in json.dumps(timeline)
        assert "result" not in database.read_summary(task)
        assert client.get(url + "/report").json() == database.read_record(task)
        with pytest.raises(FileNotFoundError):
            database.read_trace(task, "json")
        file = database.download(task, "reports", "json")
        original = file.read_bytes()
        file.write_bytes(b"!" + original[1:])
        assert client.get(url + "/report").status_code == 503
        file.write_bytes(original)
        with pytest.raises(StorageError):
            database.files.path("../", "reports", "md", "a" * 32)


def test_legacy_artifacts(database):
    """输入旧版正文，输出字节一致的文件、可重复执行的迁移结果。"""
    from migrate_files import migrate

    task = "b" * 32
    state = {
        "task_id": task,
        "status": "succeeded",
        "stage": "done",
        "result": {"rows": 7},
    }
    with database.transaction() as cur:
        cur.execute(
            "CREATE TABLE governance_reports(task_id CHAR(32) PRIMARY KEY,json_text LONGTEXT,markdown_text LONGTEXT,created_at DATETIME)"
        )
        cur.execute(
            "CREATE TABLE governance_traces(task_id CHAR(32) PRIMARY KEY,trace_json JSON,html_text LONGTEXT,updated_at DATETIME)"
        )
        cur.execute(
            "INSERT INTO governance_tasks(task_id,case_id,mode,status,stage,snapshot) VALUES(%s,'old','diagnose','succeeded','done',%s)",
            (task, json.dumps(state)),
        )
        cur.execute(
            "INSERT INTO governance_reports VALUES(%s,'{}',%s,NOW())",
            (task, "测试\r\n"),
        )
        cur.execute(
            "INSERT INTO governance_traces VALUES(%s,'{}','<html/>',NOW())", (task,)
        )
    assert migrate(database) == 5
    assert migrate(database) == 0
    assert database.read_record(task) == state
    assert database.read_report(task, "md") == "测试\r\n"
    assert database.read_trace(task, "html") == "<html/>"
    with database.transaction() as cur:
        cur.execute("SELECT COUNT(*) FROM governance_reports")
        assert cur.fetchone()[0] == 0

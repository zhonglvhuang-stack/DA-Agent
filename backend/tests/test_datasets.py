"""上传文件、工作表预览、只读诊断和失败路径。"""

import io
import json

import openpyxl
import pytest
import xlwt
from fastapi.testclient import TestClient

from agent.store import FileStore
from agent.tabular import MAX_BYTES
from api.routes import create_app
from mocks.team import TEAM

DATA = [
    ["row_id", "城市", "气温"],
    ["001", "南宁", 10],
    ["001", "南宁", 10],
    ["003", "", 11],
    ["004", "重庆", 10],
    ["005", "海口", 101],
]


def workbook(fmt):
    """输入工作簿格式，输出两张工作表的内存文件。"""
    stream = io.BytesIO()
    if fmt == "xlsx":
        wb = openpyxl.Workbook()
        wb.active.title = "首页"
        wb.active.append(["说明"])
        wb.active.append(["样例"])
        sheet = wb.create_sheet("数据")
        for row in DATA:
            sheet.append(row)
    else:
        wb = xlwt.Workbook()
        first = wb.add_sheet("首页")
        first.write(0, 0, "说明")
        first.write(1, 0, "样例")
        sheet = wb.add_sheet("数据")
        for r, row in enumerate(DATA):
            for c, v in enumerate(row):
                sheet.write(r, c, v)
    wb.save(stream)
    return stream.getvalue()


def send(c, name, raw, **form):
    """输入测试连接和文件内容，输出上传响应。"""
    return c.post("/api/datasets/upload", files={"file": (name, raw)}, data=form)


@pytest.mark.parametrize("fmt", ["csv", "tsv", "xls", "xlsx"])
def test_diagnose(tmp_path, fmt, monkeypatch):
    """输入四种格式，输出准确的画像、分组、验证、报告及可追溯的工作表。"""
    monkeypatch.setenv("TRACE_ENABLED", "true")
    is_excel = fmt.startswith("xl")
    sep = "\t" if fmt == "tsv" else ","
    raw = (
        workbook(fmt)
        if is_excel
        else "\n".join(sep.join(map(str, row)) for row in DATA).encode(
            "gbk" if fmt == "csv" else "utf-8-sig"
        )
    )
    with TestClient(create_app(FileStore(tmp_path), TEAM)) as c:
        res = send(c, "气温." + fmt, raw)
        assert res.status_code == 201, res.text
        info = res.json()
        uid = info["dataset_id"]
        assert (tmp_path / "uploads" / fmt / (uid + "." + fmt)).read_bytes() == raw
        assert info["rows"] == (1 if is_excel else 5)
        assert info["sheets"] == (["首页", "数据"] if is_excel else [])
    with TestClient(create_app(FileStore(tmp_path), TEAM)) as c:
        selection = {"sheet_index": 1} if is_excel else {}
        route = f"/api/datasets/{uid}/preview"
        preview = c.get(route, params={"limit": 2, **selection}).json()
        assert preview["rows"] == 5 and preview["columns"] == 3
        assert preview["source_lines"] == [2, 3]
        assert preview["types"] == {"row_id": "text", "城市": "text", "气温": "integer"}
        assert preview["preview"][0] == {"row_id": "001", "城市": "南宁", "气温": "10"}
        assert c.get(route, params={"sheet_index": 52}).status_code == 422
        assert c.get(route).json()["rows"] == info["rows"]
        task = dict(dataset_id=uid, mode="diagnose", goal="检查数据", **selection)
        response = c.post("/api/tasks", json=task)
        assert response.status_code == 202, response.text
        tid = response.json()["task_id"]
        path = "/api/tasks/" + tid
        state = c.get(path + "/result").json()
        assert state["status"] == "succeeded", state.get("message")
        assert state["profile"]["sheet"] == ("数据" if is_excel else None)
        assert state["explanation"]["facts"]["issue_counts"] == {
            "missing": 1,
            "duplicate": 1,
            "iqr_outlier": 1,
        }
        assert {i["issue"]: i["evidence"] for i in state["issues"]} == {
            "missing": [4],
            "duplicate": [3],
            "iqr_outlier": [6],
        }
        assert "南宁" not in (tmp_path / tid / "runtime.json").read_text("utf8")
        assert c.get(path + "/report?format=md").text.splitlines()[0] == "# 数据质量诊断报告"
        assert (
            c.get(path + "/report?format=json").json()["request"]["dataset_id"] == uid
        )
        if fmt == "xlsx":
            events = [
                json.loads(s[6:])
                for s in c.get(path + "/stream").text.splitlines()
                if s.startswith("data: ")
            ]
            assert len([e for e in events if e["event"] == "message.start"]) == 6
            assert events[-1]["status"] == "succeeded"
            assert any(
                e.get("data", {}).get("groups") == state["issues"] for e in events
            )


def test_reject(tmp_path):
    """输入无效文件及越界请求，输出对应错误码，不产生非法任务或原件。"""
    with TestClient(create_app(FileStore(tmp_path), TEAM)) as c:
        for name, raw, status in [
            ("a.csv", b"", 422),
            ("a.csv", b"a,a\n1,2", 422),
            ("a.csv", b"a,b\n1,2,3", 422),
            ("a.csv", b"a,b", 422),
            ("a.tsv", b"1\t\n2\t3", 422),
            ("a.csv", b"a\0\nb", 422),
            ("a.xls", b"fake", 422),
            ("a.xlsx", b"fake", 422),
            ("../a.csv", b"a\nb", 422),
            ("a.exe", b"x", 415),
            ("a.csv", b"x" * (MAX_BYTES + 1), 413),
            ("a.csv", b"x" * (MAX_BYTES + 99999), 413),
        ]:
            response = send(c, name, raw)
            assert response.status_code == status, (name, response.text)
        assert not list(tmp_path.rglob("ds_*"))
        uid = send(c, "明细.csv", b'a,b\n"1,2","line\nx"\n3,4').json()["dataset_id"]
        assert c.get(f"/api/datasets/{uid}/preview").json()["source_lines"] == [2, 4]
        payload = {"dataset_id": uid, "mode": "diagnose", "goal": "检查"}
        for invalid in [
            {"case_id": "mock"},
            {"sheet_index": 0},
            {"mode": "anomaly"},
            {"dataset_id": None},
            {"dataset_id": "../fake"},
        ]:
            assert c.post("/api/tasks", json=payload | invalid).status_code == 422
        assert (
            c.post(
                "/api/tasks", json=payload | {"dataset_id": "ds_" + "0" * 32}
            ).status_code
            == 404
        )
        (tmp_path / "uploads/csv" / (uid + ".csv")).write_bytes(b"modified")
        assert c.get(f"/api/datasets/{uid}/preview").status_code == 503
        assert c.post("/api/tasks", json=payload).status_code == 503


def test_skip_low_variation(tmp_path):
    """输入二值和四分位距为零的列，输出跳过原因，不误报异常。"""
    raw = b"flag,subjects\n" + b"0,1\n" * 8 + b"1,2\n1,3\n"
    with TestClient(create_app(FileStore(tmp_path), TEAM)) as c:
        uid = send(c, "样例.csv", raw).json()["dataset_id"]
        task = c.post(
            "/api/tasks", json={"dataset_id": uid, "mode": "diagnose", "goal": "检查"}
        ).json()
        state = c.get("/api/tasks/" + task["task_id"] + "/result").json()
        assert state["profile"]["iqr_skipped"] == {
            "flag": "仅有一或两种取值",
            "subjects": "四分位距为零",
        }
        assert state["explanation"]["facts"]["issue_counts"]["iqr_outlier"] is None


def test_select_on_upload(tmp_path):
    """输入非默认工作表，输出绑定该表的默认预览。"""
    with TestClient(create_app(FileStore(tmp_path), TEAM)) as c:
        res = send(c, "温度.xlsx", workbook("xlsx"), sheet_index=1)
        assert res.status_code == 201, res.text
        assert res.json()["sheet"] == "数据"
        uid = res.json()["dataset_id"]
        assert c.get(f"/api/datasets/{uid}/preview").json()["sheet_index"] == 1

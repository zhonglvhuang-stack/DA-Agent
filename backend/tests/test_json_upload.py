"""通过真实上传、预览、三种治理任务及 Excel 下载接口验证 JSON。"""

import json
from io import BytesIO

import openpyxl
import pytest
from fastapi.testclient import TestClient

from agent.datasets import Datasets
from agent.store import FileStore
from api.routes import create_app
from main import TEAM


def send(client, raw, name="orders.json", **fields):
    """输入 JSON 字节与表单参数，输出上传响应。"""
    return client.post(
        "/api/datasets/upload",
        files={"file": (name, raw, "application/json")},
        data=fields,
    )


@pytest.mark.parametrize(
    "ext,raw",
    [
        ("JSON", b'\xef\xbb\xbf[{"x":1},{"x":2}]'),
        ("json", b'{"data":[{"x":1},{"x":2}],"total":2}'),
        ("json", b'{"x":[1,2]}'),
        ("json", b'{"x":1}\n{"x":2}'),
        ("jsonl", b'{"x":1}\n\n{"x":2}\n'),
        ("ndjson", b'{"x":1}\r\n{"x":2}'),
    ],
)
def test_json_formats(tmp_path, ext, raw):
    """输入 B 支持的记录结构，输出一致的表结构、持久化校验和源行号。"""
    store = FileStore(tmp_path)
    with TestClient(create_app(store, TEAM)) as c:
        res = send(c, raw, "测试." + ext)
        assert res.status_code == 201, res.text
        data = res.json()
        assert data["rows"] == 2 and data["file_type"] == ext.lower()
        assert data["sheets"] == [] and data["sheet_index"] is None
        uid = data["dataset_id"]
    datasets = Datasets(store, True)
    path = datasets.path(uid, ext.lower())
    assert path != datasets.metadata_path(uid) and path.read_bytes() == raw
    assert [d["dataset_id"] for d in datasets.list_uploads()] == [uid]
    with TestClient(create_app(store, TEAM)) as c:
        route = "/api/datasets/" + uid + "/preview"
        view = c.get(route).json()
        assert view["preview"] == [{"x": "1"}, {"x": "2"}] and view["source_lines"] == [
            2,
            3,
        ]
        assert c.get(route + "?sheet_index=0").status_code == 422
        path.write_bytes(raw.replace(b"1", b"3"))
        assert c.get(route).status_code == 503


def test_json_shape_and_limits(tmp_path):
    """输入单条、缺字段、非法 JSON 和超限表，输出明确校验结果且坏文件不入库。"""
    store = FileStore(tmp_path)
    with TestClient(create_app(store, TEAM)) as c:
        for raw in [
            b"",
            b"[]",
            b"{}",
            b'["a"]',
            b"null",
            b'{"x":NaN}',
            b'[{"a":1e9999}]',
            b'{"a":1,"a":2}',
            b'{"x":[1,2],"y":[3]}',
            b'{"a":[{}],"b":[{}]}',
            b'[{"a.b":1},{"a":{"b":2}}]',
            b'{"k":1}\n{bad}',
            b"\xff",
            b'{"bad":"\x01"}',
            b'{"bad":"\\u0001"}',
        ]:
            assert send(c, raw).status_code == 422, raw
        assert send(c, b'{"x":1}', sheet_index=0).status_code == 422
        assert send(c, json.dumps([{str(i): 1 for i in range(201)}])).status_code == 413
        assert send(c, b"[{}" + b",{}" * 50000 + b"]").status_code == 413
        assert (
            send(c, json.dumps({str(i): [1] * 2501 for i in range(200)})).status_code
            == 413
        )
        assert not list(tmp_path.rglob("ds_*"))
        assert send(c, b'{"x":1}').json()["rows"] == 1
        uid = send(c, b'[{"x":null},{"x":1,"tags":["A","B"]}]').json()["dataset_id"]
        view = c.get("/api/datasets/" + uid + "/preview").json()
        assert view["preview"] == [
            {"x": "", "tags": ""},
            {"x": "1", "tags": '["A","B"]'},
        ]


def test_json_governance(tmp_path):
    """输入含中文、嵌套、缺失和异常的 JSON，输出已验证的三种实际结果、下载文件及原件核对。"""
    rows = [
        {"row_id": f"{n:03}", "订单": {"金额": n, "时长": 10 + n % 4}, "城市": "测试"}
        for n in range(1, 21)
    ]
    rows[2]["订单"]["时长"] = None
    del rows[4]["订单"]["时长"]
    rows[7]["城市"] = " 测试 "
    rows[10]["订单"]["金额"] = 1000
    raw = json.dumps({"records": rows}, ensure_ascii=False).encode()
    store = FileStore(tmp_path)
    with TestClient(create_app(store, TEAM)) as c:
        res = send(c, raw)
        assert res.status_code == 201, res.text
        info = res.json()
        uid = info["dataset_id"]
        assert info["numeric_columns"] == ["订单.金额", "订单.时长"]
        preview = c.get("/api/datasets/" + uid + "/preview").json()
        assert preview["preview"][0]["row_id"] == "001"
        assert (
            preview["preview"][2]["订单.时长"]
            == preview["preview"][4]["订单.时长"]
            == ""
        )
        for mode, params, pages in [
            ("diagnose", {}, ["问题明细"]),
            (
                "completion",
                {"numeric_columns": ["订单.金额", "订单.时长"], "rank": 1},
                ["补全明细"],
            ),
            ("anomaly", {"numeric_columns": ["订单.金额"]}, ["异常标记", "复核清单"]),
        ]:
            response = c.post(
                "/api/tasks",
                json={
                    "dataset_id": uid,
                    "mode": mode,
                    "goal": "核查数据",
                    "params": params,
                },
            )
            assert response.status_code == 202, response.text
            path = "/api/tasks/" + response.json()["task_id"]
            result = c.get(path + "/result").json()
            assert result["status"] == "succeeded", result["message"]
            assert result["executions"][-1]["verification"]["passed"]
            assert result["excel_url"] in c.get(path + "/stream").text
            book = openpyxl.load_workbook(BytesIO(c.get(result["excel_url"]).content))
            assert book.sheetnames == ["orders", *pages]
            sheet = book.active
            assert sheet["A2"].value == "001" and sheet["D9"].value == " 测试 "
            if mode == "completion":
                assert book["补全明细"].max_row == 3
                assert sheet["C4"].value == result["result"]["prediction"][2][1]
                assert sheet["C6"].value is not None
            else:
                assert sheet["C4"].value is None and sheet["C6"].value is None
            if mode == "anomaly":
                assert sheet["B12"].value == 1000 and sheet["B12"].has_style
            if mode == "diagnose":
                assert sheet["D9"].has_style and sheet["C4"].has_style
        assert Datasets(store).path(uid, "json").read_bytes() == raw

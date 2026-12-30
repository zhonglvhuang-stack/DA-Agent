"""用正式工具和文件存储验证下载契约、非目标单元格及多工作表保留。"""

import json
from io import BytesIO
from zipfile import ZipFile

import openpyxl
import pytest
from fastapi.testclient import TestClient

from agent.store import FileStore
from agent.xlsx import workbook
from api.routes import create_app
from main import TEAM


@pytest.fixture
def client(tmp_path):
    """输入临时目录，输出独立测试客户端。"""
    with TestClient(create_app(FileStore(tmp_path), TEAM)) as api:
        yield api


def submit(client, mode, raw=None, params=None, excel=False):
    """输入任务和可选文件，输出最终状态、任务路径与最后一条展示消息。"""
    target = {"case_id": "demo_01"}
    if raw:
        filename = "data.xlsx" if excel else "data.csv"
        uid = client.post(
            "/api/datasets/upload", files={"file": (filename, raw)}
        ).json()["dataset_id"]
        target = {"dataset_id": uid}
        if excel:
            target["sheet_index"] = 1
    res = client.post(
        "/api/tasks",
        json={**target, "mode": mode, "goal": "核查数据", "params": params or {}},
    )
    assert res.status_code == 202, res.text
    path = "/api/tasks/" + res.json()["task_id"]
    state = client.get(path + "/result").json()
    events = [
        json.loads(s[6:])
        for s in client.get(path + "/stream").text.splitlines()
        if s.startswith("data: ")
    ]
    assert events[-1]["event"] == "task.end"
    return path, state, events[-3]["data"]["downloads"]


def download(client, *args, **kwargs):
    """输入任务参数，输出已交叉核验下载入口的文件、工作簿和真实结果。"""
    path, state, urls = submit(client, *args, **kwargs)
    assert state["status"] == "succeeded", state["message"]
    assert (
        urls["xlsx"]
        == state["excel_url"]
        == client.get(path).json()["excel_url"]
        == path + "/report?format=xlsx"
    )
    assert client.get(urls["json"]).json() == state
    response = client.get(urls["xlsx"])
    assert (
        response.status_code == 200
        and "spreadsheetml.sheet" in response.headers["content-type"]
    )
    assert (
        "attachment" in response.headers["content-disposition"]
        and response.headers["cache-control"] == "no-store"
    )
    book = openpyxl.load_workbook(BytesIO(response.content))
    return response.content, book, state["result"]


def test_diagnose_full_and_literal(client):
    """输入含空行、文本公式、前导零、首尾空白的长表，输出全量证据和原始文本。"""
    raw = "row_id,city,remark\n\n" + "".join(
        f"{i:03}, test {i} ,=1+2\n" for i in range(1, 16)
    )
    _, book, result = download(client, "diagnose", raw)
    assert len(result["issues"][0]["evidence"]) == 10
    assert book.sheetnames == ["data", "问题明细"]
    assert book["问题明细"].max_row == 16
    assert book["问题明细"]["B16"].value == "B17"
    data = book.active
    assert not data.auto_filter.ref and not data.freeze_panes
    assert data.sheet_view.showGridLines is not False
    assert not data.column_dimensions and not data.row_dimensions
    assert {c.coordinate for row in data for c in row if c.has_style} == {
        f"B{i}" for i in range(3, 18)
    }
    assert all(
        not c.font.bold and c.font.name is None and c.number_format == "General"
        for c in data["B"]
        if c.row >= 3
    )
    assert data["A3"].value == "001" and data["B3"].value == " test 1 "
    assert data["C3"].value == "=1+2" and data["C3"].data_type == "s"
    assert data["B17"].fill.fgColor.rgb == "FFFFF0CA"


@pytest.mark.parametrize("mode", ["diagnose", "completion", "anomaly"])
def test_preserve_workbook(client, mode):
    """输入有同名页和样式的三页文件，输出非目标页原字节相等且仅命中格发生修改的副本。"""
    records = [[f"{i:03}", i, 10 + i % 4, "保留"] for i in range(1, 21)]
    records[10][1] = 1000
    records[2][2] = None
    records[4][2] = "?"
    records[7][3] = " 保留 "
    raw = workbook(
        [
            ("首页", ["说明"], [(2, ["原表"])]),
            ("明细", ["row_id", "x", "y", "说明"], list(enumerate(records, 2))),
            ("补全明细", ["旧数据"], [(2, ["保留"])]),
        ]
    )
    options = {"rank": 1, "numeric_columns": ["y", "x"]} if mode == "completion" else {}
    if mode == "anomaly":
        options = {"numeric_columns": ["x"]}
    binary, book, r = download(client, mode, raw, options, True)
    detail_names = {
        "diagnose": ["问题明细"],
        "completion": ["补全明细 (2)"],
        "anomaly": ["异常标记", "复核清单"],
    }[mode]
    assert book.sheetnames == ["首页", "明细", "补全明细", *detail_names]
    for name in detail_names:
        extra = book[name]
        assert extra.freeze_panes == "A2" and extra.auto_filter.ref == extra.dimensions
        assert extra["A1"].font.bold and extra["A1"].fill.fgColor.rgb == "FF164766"
        if extra.max_row >= 3:
            assert extra["A3"].fill.fgColor.rgb == "FFF1F6FA"
    with ZipFile(BytesIO(raw)) as before, ZipFile(BytesIO(binary)) as after:
        assert set(before.namelist()) <= set(after.namelist())
        for part in set(before.namelist()) - {
            "xl/workbook.xml",
            "xl/_rels/workbook.xml.rels",
            "[Content_Types].xml",
            "xl/worksheets/sheet2.xml",
            "xl/styles.xml",
        }:
            assert before.read(part) == after.read(part)
    original = openpyxl.load_workbook(BytesIO(raw))["明细"]
    sheet = book["明细"]
    assert (
        sheet.auto_filter.ref == original.auto_filter.ref
        and sheet.freeze_panes == original.freeze_panes
    )
    changed = {
        cell.coordinate
        for row in original
        for cell in row
        if cell.value != sheet[cell.coordinate].value
    }
    marked = {
        cell.coordinate
        for row in original
        for cell in row
        if cell.style_id != sheet[cell.coordinate].style_id
    }
    if mode == "completion":
        assert marked == changed == {"C4", "C6"}
        assert book["补全明细"]["A2"].value == "保留"
        assert book["补全明细 (2)"].max_row == 3
        assert book["补全明细 (2)"]["E2"].value == sheet["C4"].value
        assert sheet["C4"].value == r["prediction"][2][0]
    elif mode == "diagnose":
        assert not changed and marked == {"C4", "C6", "D9", "B12"}
    else:
        assert not changed and marked == {"B12"}
        assert sheet["B12"].value == 1000
        assert book["异常标记"].max_row == 21
        assert book["复核清单"]["A2"].value == 12


def test_controlled_and_review(client):
    """输入模拟遮蔽和待复核任务，输出不覆盖真值的原表和无下载入口的复核状态。"""
    _, book, result = download(
        client, "completion", params={"missing_rate": 0.2, "seed": 42}
    )
    assert result["n_evaluated"] > 0 and len(book.worksheets) == 2
    assert book["遮蔽实验对照"].max_row == result["n_evaluated"] + 1
    for _, ref, _, truth, pred, error in list(book["遮蔽实验对照"].values)[1:]:
        assert book.active[ref].value == truth and abs(pred - truth) == pytest.approx(
            error
        )
    raw, _ = TEAM.load_dataset("demo_01")
    assert list(book.active.values)[1:] == [
        (r["row_id"], float(r["x"]), float(r["y"])) for r in raw
    ]
    assert not any(c.has_style for row in book.active for c in row)
    path, state, urls = submit(client, "anomaly", "x,y\n1,2\n3,4\n5,6")
    assert (
        state["status"] == "needs_review"
        and "xlsx" not in urls
        and "excel_url" not in state
    )
    assert client.get(path + "/report?format=xlsx").status_code == 409


def test_reject_unrelated_changes():
    """输入记录错位或覆盖已有数据的补全掩码，输出拒绝导出的异常。"""
    from agent.excel import export_result
    from agent.tabular import describe_upload, parse_table

    table = parse_table(b"x,y\n1,2\n3,4\n", "csv")
    profile = dict(describe_upload(table), method="upload")
    result = {
        "source": "C",
        "mode": "real_completion",
        "row_ids": [2, 3],
        "feature_names": ["x", "y"],
        "imputed_mask": [[True, False], [False, False]],
        "prediction": [[999, 2], [3, 4]],
    }
    with pytest.raises(ValueError, match="覆盖观测值"):
        export_result(table.records, profile, result, table)
    with pytest.raises(ValueError, match="行号不一致"):
        export_result(table.records[::-1], profile, result, table)

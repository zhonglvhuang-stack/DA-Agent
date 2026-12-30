"""Exercise A e1c8f4b with synthetic data, FileStore and no external providers."""
import argparse
import io
import json
import os
import sys
from dataclasses import replace
from pathlib import Path
from tempfile import TemporaryDirectory


def inputs():
    from openpyxl import Workbook

    book = Workbook()
    book.active.append(["说明"])
    sheet = book.create_sheet("测量值")
    sheet.append(["row_id", "x", "y"])
    for i in range(24):
        sheet.append([f"r{i}", i + 1, None if i in (2, 5) else i + 11])
    file = io.BytesIO()
    book.save(file)
    numeric = "x,y,flag\n" + "\n".join(
        f"{100 if i == 11 else i % 3 + 2},{10 + i % 4},{int(i == 11)}" for i in range(20))
    yield "real", "completion", {"rank": 1}, file.getvalue()
    yield "controlled", "completion", {"seed": 42, "missing_rate": 0.2}, numeric
    yield "labeled", "anomaly", {"label_column": "flag"}, numeric
    yield "unlabeled", "anomaly", {}, None
    yield "review", "anomaly", {}, "x,y\n1,2\n3,4\n5,6"
    yield "diagnose", "diagnose", {}, numeric


def check(client, name, mode, params, content):
    target = {"case_id": "demo_01"}
    if content is not None:
        excel = isinstance(content, bytes)
        sheet = {"sheet_index": 1} if excel else {}
        response = client.post("/api/datasets/upload", data=sheet,
                               files={"file": ("demo.xlsx" if excel else "demo.csv", content)})
        response.raise_for_status()
        uid = response.json()["dataset_id"]
        target = {"dataset_id": uid, **sheet}
        preview = client.get(f"/api/datasets/{uid}/preview", params={"limit": 20, **sheet})
        preview.raise_for_status()
        assert mode in preview.json()["modes"]
    response = client.post("/api/tasks", json={**target, "mode": mode, "params": params, "goal": "检查合成表"})
    assert response.status_code == 202, response.text
    task = response.json()["task_id"]
    route = "/api/tasks/" + task
    doc = client.get(route + "/result").json()
    expected = "needs_review" if name == "review" else "succeeded"
    assert doc["status"] == expected, doc.get("message")
    frames = [json.loads(line[6:]) for line in client.get(route + "/stream").text.splitlines()
              if line.startswith("data: ")]
    assert all(e["task_id"] == task and e["event_id"] == i for i, e in enumerate(frames, 1))
    assert frames[-1]["event"] == "task.end" and frames[-1]["status"] == expected
    messages = [e for e in frames if e["event"] == "message.data"]
    assert messages[-1]["stage"] == "report"
    links = messages[-1]["data"]["downloads"]
    assert all(links[fmt] == route + "/report?format=" + fmt for fmt in ("json", "md"))
    report = client.get(links["json"]).json()
    md = client.get(links["md"]).text
    assert report == json.loads(md.rsplit("\n~~~json\n", 1)[1].split("\n~~~")[0])
    assert report["task_id"] == task and report["status"] == expected
    assert all(report["request"][key] == value for key, value in target.items())
    verified = [e["data"] for e in messages if e["stage"] == "verification" and e["data"].get("passed")]
    if name == "real":
        cells = report["result"]["imputed_cells"]
        assert cells == verified[-1]["imputed_cells"] == doc["result"]["imputed_cells"]
        assert [cell["row_id"] for cell in cells] == ["r2", "r5"]
        assert not (report.get("metrics") or {}).get("n_evaluated")
    elif name == "controlled":
        assert report["metrics"] == doc["metrics"] and report["metrics"]["n_evaluated"] > 0
    elif name == "labeled":
        assert report["metrics"] == doc["metrics"] and report["metrics"]["accuracy"] == 1
        assert verified[-1]["review_rows"][0]["row_id"] == 13
    elif name == "unlabeled":
        assert report.get("metrics") is None and len(report["result"]["predictions"]) == 12
    elif name == "review":
        assert "result" not in report and "metrics" not in report and not verified
    print(f"{name}  {expected}  {len(frames)} events  JSON + Markdown OK")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("backend", type=Path, help="Path to A's backend directory")
    parser.add_argument("--original", action="store_true", help="Check A's original renderer instead of E's")
    args = parser.parse_args()
    if not __debug__:
        parser.error("Run without -O so contract assertions are enabled")
    if not (args.backend / "main.py").is_file():
        parser.error("Missing backend/main.py")
    os.environ["PYTHON_DOTENV_DISABLED"] = "1"
    sys.path[:0] = [str(Path(__file__).resolve().parents[1]), str(args.backend.resolve())]
    from fastapi.testclient import TestClient
    from main import TEAM
    from agent.store import FileStore
    from api.routes import create_app
    from reports.render import render_report

    team = TEAM if args.original else replace(TEAM, render_report=render_report)
    with TemporaryDirectory() as tmp, TestClient(create_app(FileStore(Path(tmp)), team)) as client:
        assert client.get("/health").json()["source"] == "integrated"
        assert client.get("/api/models").json()["default_model_id"] == "mock"
        for sample in inputs():
            check(client, *sample)


if __name__ == "__main__":
    main()

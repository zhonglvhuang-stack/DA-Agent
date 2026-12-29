"""启动临时回环 HTTP 服务，记录客户端实际收到的 SSE 帧与相对时间。"""

import base64
import json
import threading
import time
from pathlib import Path

import httpx
import uvicorn

from main import app


def render_replay(out):
    """输入录制目录，输出内嵌事件、相对时间和原始下载文件的离线页面。"""
    template = Path(__file__).resolve().parent / "docs/stream-replay.template.html"
    page = template.read_text("utf8")
    values = {
        "FRAMES": [
            json.loads(line)
            for line in (out / "received.jsonl").read_text("utf8").splitlines()
        ],
        "INPUT": json.loads((out / "input.json").read_text("utf8")),
        "REPORTS": {
            fmt: base64.b64encode((out / f"report.{fmt}").read_bytes()).decode()
            for fmt in ("md", "json")
        },
    }
    # 防止数据内容被解析为 HTML 标签。
    for key, value in values.items():
        encoded = json.dumps(value, ensure_ascii=False).replace("<", r"\u003c")
        page = page.replace(f"__{key}__", encoded)
    (out / "index.html").write_text(page, "utf8")


if __name__ == "__main__":
    server = uvicorn.Server(
        uvicorn.Config(
            app, host="127.0.0.1", port=18091, log_level="warning", proxy_headers=False
        )
    )
    worker = threading.Thread(target=server.run, daemon=True)
    worker.start()
    try:
        for tick in range(100):
            if server.started:
                break
            time.sleep(0.1)
        assert server.started
        with httpx.Client(
            base_url="http://127.0.0.1:18091", trust_env=False, timeout=120
        ) as c:
            item = next(
                i
                for i in c.get("/api/cases").json()
                if i["case_id"] == "0abfd232-1e15-4abf-ac9b-d36786828da0"
            )
            payload = {
                "case_id": item["case_id"],
                "mode": "diagnose",
                "goal": item["goal"],
                "params": {},
                "model_id": "deepseek-flash",
            }
            start = time.monotonic()
            resp = c.post("/api/tasks", json=payload)
            resp.raise_for_status()
            task = resp.json()["task_id"]
            out = Path("outputs/stream") / task
            out.mkdir(parents=True)
            print(task)
            path = "/api/tasks/" + task
            (out / "input.json").write_text(
                json.dumps(payload, ensure_ascii=False), "utf8"
            )
            frames = []
            with (
                c.stream("GET", path + "/stream") as stream,
                (out / "received.jsonl").open("w", encoding="utf8") as log,
            ):
                stream.raise_for_status()
                for line in stream.iter_lines():
                    if not line.startswith("data: "):
                        continue
                    f = json.loads(line[6:])
                    f["at_ms"] = round((time.monotonic() - start) * 1000)
                    log.write(json.dumps(f, ensure_ascii=False) + "\n")
                    log.flush()
                    frames.append(f)
                    if f["event"] in ("message.start", "message.end", "task.end"):
                        print(
                            f["at_ms"],
                            f["event"],
                            f.get("title", f.get("status")),
                            f.get("text", "")[:65],
                        )
            state = c.get(path + "/result").json()
            print("status", state["status"], state["message"])
            for stage in [
                state.get("analysis", {}),
                *state["rounds"],
                state.get("explanation", {}),
            ]:
                print(
                    [
                        (a.get("tokens"), a.get("error"))
                        for a in stage.get("attempts", [])
                    ]
                )
            assert [f["event_id"] for f in frames] == list(range(1, len(frames) + 1))
            assert len([f for f in frames if f["event"] == "message.start"]) == 6
            again = c.get(
                path + "/stream", headers={"Last-Event-ID": str(len(frames) - 3)}
            )
            assert again.text.count("data: ") == 3
            for fmt, url in next(
                f["data"]["downloads"]
                for f in frames
                if "downloads" in f.get("data", {})
            ).items():
                download = c.get(url)
                download.raise_for_status()
                (out / ("report." + fmt)).write_bytes(download.content)
            render_replay(out)
            print("events", len(frames), "resume and downloads OK", out / "index.html")
    finally:
        server.should_exit = True
        worker.join(6)

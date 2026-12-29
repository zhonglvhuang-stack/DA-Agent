"""每个后台任务独立采集实录。asyncio.to_thread 会把当前上下文传给工作线程。"""

import json
import math
import sys
from contextlib import contextmanager
from contextvars import ContextVar
from datetime import UTC, datetime
from html import escape
from pathlib import Path
from time import perf_counter

from agent import PROJECT_NAME

_current = ContextVar("da_agent_trace", default=None)


@contextmanager
def recording(state):
    """输入：入队快照。输出：仅在本次运行有效的记录环境。"""
    trace = {
        key: state[key] for key in ("task_id", "source", "planner_source", "request")
    }
    trace.update(events=[], round=0)
    token = _current.set((trace, perf_counter()))
    try:
        yield
    finally:
        _current.reset(token)


def freeze(value):
    """输入：当时的变量。输出：独立的 JSON 快照，忽略认证字段和未知对象内部属性。"""
    if isinstance(value, dict):
        return {
            str(k): "[已隐藏]"
            if str(k).lower()
            in {
                "authorization",
                "api_key",
                "password",
                "x-admin-token",
                "api-key",
                "access_token",
            }
            else freeze(v)
            for k, v in value.items()
        }
    if isinstance(value, (tuple, list)):
        return [freeze(v) for v in value]
    if isinstance(value, float) and not math.isfinite(value):
        return str(value)
    if value is None or isinstance(value, (str, bool, int, float)):
        return value
    return f"<{type(value).__name__}>"


def note(title, reason, *, round_no=None, **data):
    """输入：步骤、判断依据和现场变量。输出：无，追加至当前任务时间线。"""
    active = _current.get()
    if active is None:
        return
    trace, start = active
    if round_no is not None:
        trace["round"] = round_no
    frame = sys._getframe(1)
    path = Path(frame.f_code.co_filename)
    trace["events"].append(
        {
            "time": datetime.now(UTC).isoformat(),
            "ms": round((perf_counter() - start) * 1000, 2),
            "round": trace["round"],
            "title": title,
            "reason": reason,
            "code": f"{path.parent.name}/{path.name}:{frame.f_lineno} · {frame.f_code.co_name}",
            "data": freeze(data),
        }
    )


def invoke(name, func, inputs):
    """输入：工具名、实际函数、按形参顺序排列的入参。输出：原始函数结果，异常照常抛出。"""
    # 上传任务只记录统计结果，避免把整表复制进多个调试步骤。
    active = _current.get()
    upload = active is not None and active[0]["source"] == "upload"
    visible = inputs
    if upload:
        visible = {
            k: v
            for k, v in inputs.items()
            if k not in ("rows", "context", "masked", "mask", "frame", "result")
        }
    code = getattr(func, "__code__", None)
    location = name
    if hasattr(code, "co_filename") and isinstance(code.co_filename, str):
        path = Path(code.co_filename)
        location = f"{path.parent.name}/{path.name}:{code.co_firstlineno} · {name}"
    note(
        name + " · 输入",
        "调用前保存参数，后续修改不会覆盖这里的值。",
        function=location,
        inputs=visible,
    )
    start = perf_counter()
    try:
        result = func(*inputs.values())
    except Exception as exc:
        note(name + " · 异常", "调用中断，未返回结果。", error=type(exc).__name__)
        raise
    output = result
    if upload:
        if name == "load_dataset":
            output = result[1]
        elif name.startswith("prepare_"):
            output = "已准备输入，原始行与掩码不写入调试实录"
        elif name in ("run_completion", "run_anomaly"):
            output = {
                k: result[k]
                for k in (
                    "status",
                    "source",
                    "summary",
                    "input_shape",
                    "imputed_cell_count",
                )
                if k in result
            }
    note(
        name + " · 输出",
        "函数实际返回值，治理工具的结果还须经过验证。",
        output=output,
        elapsed_ms=round((perf_counter() - start) * 1000, 2),
    )
    return result


def bundle(snapshot, final):
    """输入：即将提交的任务及终态标志。输出：阶段实录和终态 HTML，无采集环境时返回空。"""
    active = _current.get()
    if active is None or active[0]["task_id"] != snapshot["task_id"]:
        return None
    trace = active[0]
    trace.update(
        status=snapshot["status"], stage=snapshot["stage"], message=snapshot["message"]
    )
    note("状态 · " + snapshot["stage"], snapshot["message"], status=snapshot["status"])
    return {
        "json": json.dumps(trace, ensure_ascii=False, allow_nan=False),
        "html": render(trace) if final else None,
    }


def block(label, value):
    """输入：变量名和快照。输出：安全转义的可折叠数据块。"""
    text = (
        value
        if isinstance(value, str)
        else json.dumps(value, ensure_ascii=False, indent=2)
    )
    return f"<details open><summary>{escape(label)}</summary><pre>{escape(text)}</pre></details>"


def render(trace):
    """输入：已采集的完整时间线。输出：无需外部资源即可阅读的 HTML 过程报告。"""
    nav, sections = [], []
    for i, event in enumerate(trace["events"], 1):
        title = escape(event["title"])
        group = f"第 {event['round']} 轮" if event["round"] else "准备"
        nav.append(f'<a href="#e{i}">{i:02}　{title}</a>')
        data = event["data"]
        if "payload" in data:
            payload = data["payload"]
            body = (
                block("本轮第几次请求", data["attempt"])
                + block("model", payload["model"])
                + "".join(block(m["role"], m["content"]) for m in payload["messages"])
            )
        else:
            body = "".join(block(k, v) for k, v in data.items())
        sections.append(
            f'<article id="e{i}"><small>{group}　+{event["ms"]} ms　{escape(event["time"])}</small><h2>{i:02}　{title}</h2><p>{escape(event["reason"])}</p><small>{escape(event["code"])}</small>{body}</article>'
        )
    page = (
        f"""<!doctype html><html lang="zh-CN"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
    <title>{PROJECT_NAME} · 执行实录</title>"""
        + """<style>
    body{margin:auto;max-width:1160px;background:#f3f6f5;color:#153044;font:16px/1.65 system-ui;overflow-wrap:anywhere}
    header,article,nav{background:white;border-radius:14px;padding:24px;margin:16px 8px}
    header summary{color:#8ef5d5}header{background:#103044;color:white}main{display:grid;grid-template-columns:265px minmax(0,1fr)}
    nav{position:sticky;top:12px;max-height:86vh;overflow:auto;align-self:start;padding:14px}
    a,small,summary{color:#06776a}a{display:block;text-decoration:none;font-size:14px;padding:5px}
    a:hover,article:target{background:#e2f6ef}h2{font-size:20px;margin:6px 0}summary{cursor:pointer;font-weight:bold;margin-top:12px}
    pre{background:#122b3b;color:#eefcf7;padding:16px;border-radius:8px;white-space:pre-wrap;overflow-wrap:anywhere;font:14px/1.55 Consolas,monospace}
    @media(max-width:760px),print{main{display:block}nav{position:static;max-height:none}article{padding:14px}}
    </style>"""
    )
    return (
        page
        + f"""<header>{PROJECT_NAME}　/　{escape(trace["task_id"])}
    <h1>治理执行实录 · {escape(trace["status"])}</h1>{escape(trace["message"])}<br>
    规划来源 {escape(trace["planner_source"])}　工具来源 {escape(trace["source"])}　共 {trace["round"]} 轮
    <p>按发生顺序阅读。mock 表示模拟，replay 表示回放。中间输出可能未通过验证，仅供排查。时间为 UTC。</p>
    {block("提交参数", trace["request"])}</header><main><nav>{"".join(nav)}</nav><div>{"".join(sections)}</div></main></html>"""
    )

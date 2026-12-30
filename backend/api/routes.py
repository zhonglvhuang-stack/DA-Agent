"""DA-Agent 任务接口，所有业务操作使用同一个 task_id。"""

import asyncio
import json
import re
from contextlib import asynccontextmanager
from ipaddress import IPv4Network, ip_address
from pathlib import Path
from typing import Annotated, Literal

from fastapi import BackgroundTasks, Body, Depends, FastAPI, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse, Response, StreamingResponse

from agent import PROJECT_NAME
from agent.datasets import Datasets, validate_selection
from agent.messages import Messages, location, subscribe
from agent.model_configs import ConfigError, ConfigView, ModelConfigs
from agent.mysql_store import MySQLStore, StorageError
from agent.store import FINAL, TaskStore
from agent.upload_tools import upload_modules
from agent.workflow import run_task
from api.cases import CaseCatalog, case_catalog
from api.datasets import dataset_router
from api.model_configs import config_router, require_admin
from contracts import ModelCatalog, ModelOption, Task


class NetworkCORS(CORSMiddleware):
    """Vue 开发服务器随电脑换 IP 时，使用和客户端相同的网段判断。"""

    def __init__(self, app, networks, **kwargs):
        """输入：应用、允许的 IPv4 网段与跨域设置。输出：跨域中间件实例。"""
        super().__init__(app, **kwargs)
        self.networks = networks

    def is_allowed_origin(self, origin: str) -> bool:
        """输入：浏览器页面来源。输出：是否为显式许可来源或指定网段的 Vue 页面。"""
        if super().is_allowed_origin(origin):
            return True
        # 浏览器对默认端口会省略冒号和端口号。显式端口只检查有效范围。
        match = re.fullmatch(r"https?://([0-9.]+)(?::([0-9]{1,5}))?", origin)
        if not match or (match[2] is not None and not 1 <= int(match[2]) <= 65535):
            return False
        try:
            host = ip_address(match.group(1))
        except ValueError:
            return False
        return any(host in net for net in self.networks)


def create_app(
    store: TaskStore,
    team,
    providers=(),
    replay_id="",
    planner_label=None,
    *,
    origins=(),
    lan_clients=None,
    additional_cases=(),
    live_text=False,
):
    """输入：任务存储、协作模块、模型列表和回放编号。输出：可独立测试的 FastAPI 实例。"""

    @asynccontextmanager
    async def lifespan(app):
        """输入：FastAPI 实例。输出：存储初始化完成后交给服务器运行。"""
        await asyncio.to_thread(store.initialize)
        yield

    app = FastAPI(title=PROJECT_NAME, version="0.1.0-dev", lifespan=lifespan)

    @app.exception_handler(StorageError)
    async def storage_error(request, exc):
        """输入：请求与存储错误。输出：不包含连接信息的 503 提示。"""
        return JSONResponse(
            status_code=503,
            content={"code": "STORAGE_UNAVAILABLE", "message": "任务存储暂不可用"},
        )

    # 单个 IPv4 按 /32 处理，只有显式设置 /0 才对所有 IPv4 地址开放。
    networks = tuple(IPv4Network(item) for item in (lan_clients or ()))
    app.add_middleware(
        NetworkCORS,
        networks=networks,
        allow_origins=["http://localhost:5173", "http://127.0.0.1:5173", *origins],
        allow_methods=["GET", "POST", "PATCH", "DELETE"],
        allow_headers=["Content-Type", "X-Admin-Token", "Last-Event-ID"],
        expose_headers=["Content-Disposition"],
    )
    if lan_clients is not None:
        # CORS 只约束浏览器读取响应。对所有外部请求还要检查实际连接地址。

        @app.middleware("http")
        async def restrict_clients(request, call_next):
            """输入：HTTP 请求和下一层处理函数。输出：白名单内的请求结果或 403。"""
            try:
                peer = ip_address(request.client.host if request.client else "")
            except ValueError:
                return JSONResponse(
                    status_code=403, content={"detail": "无法识别客户端 IP"}
                )
            if not peer.is_loopback and not any(peer in net for net in networks):
                return JSONResponse(
                    status_code=403, content={"detail": "当前设备未获准联调"}
                )
            return await call_next(request)

    # 正式服务只查 MySQL。测试和 demo.py 使用 FileStore 时可以给模拟服务器传入测试数据。
    datasets = Datasets(store, team.integrated)
    app.include_router(dataset_router(datasets))
    configs = ModelConfigs(store) if isinstance(store, MySQLStore) else None
    if configs:
        app.include_router(config_router(configs))

    @app.exception_handler(ConfigError)
    async def config_error(request, exc):
        """输入：管理请求及业务错误。输出：脱敏的 HTTP 错误信息。"""
        return JSONResponse(
            status_code=exc.status, content={"code": exc.code, "message": str(exc)}
        )

    async def registry_snapshot():
        """输入：无。输出：每次查询时的可选配置，入队后绑定所选模型。"""
        if replay_id:
            return {"replay": None}, "replay"
        # 每次获取列表或提交任务都重新查询，已停用和已删除的配置不会用于新任务。
        rows = await asyncio.to_thread(configs.list_all) if configs else providers
        registry = {c.id if configs else c.name: c for c in rows if c.enabled}
        if not registry:
            return {"mock": None}, "mock"
        return registry, planner_label or "live"

    @app.get("/api/models", summary="获取模型选择列表")
    async def models() -> ModelCatalog:
        """输入：无。输出：可供前端选择的模型、配置状态和默认编号。"""
        registry, _ = await registry_snapshot()
        # options 是前端下拉框需要的公开字段，不包含地址或密钥。
        options = [
            ModelOption(
                id=alias,
                model=p.model if p else ("离线回放" if replay_id else "本地模拟"),
                configured=True,
            )
            for alias, p in registry.items()
        ]
        return ModelCatalog(default_model_id=next(iter(registry)), models=options)

    @app.exception_handler(RequestValidationError)
    async def invalid_request(request, exc):
        """输入：HTTP 请求和参数错误。输出：统一的 422 错误体。"""
        error = exc.errors()[0]
        message = error["msg"].removeprefix("Value error, ")
        code = "INVALID_RATE" if "遮蔽率" in message else "INVALID_REQUEST"
        return JSONResponse(status_code=422, content={"code": code, "message": message})

    async def get_record(task_id, *, full=False):
        """输入：客户端提供的任务编号。输出：状态字典或 HTTP 404。"""
        try:
            return await asyncio.to_thread(
                store.read_record if full else store.read_summary, task_id
            )
        except FileNotFoundError:
            raise HTTPException(404, "任务不存在") from None

    @app.get("/health")
    async def health():
        """输入：无。输出：来源类型及启用的模型名称，不返回密钥。"""
        registry, source = await registry_snapshot()
        if replay_id or not configs:
            await asyncio.to_thread(store.ping)
        return {
            "storage": store.name,
            "status": "ok",
            "source": team.source,
            "planner_source": source,
            "providers": [alias for alias, p in registry.items() if p],
        }

    @app.get("/api/cases")
    async def cases():
        """输入：无。输出：已登记案例及各自支持的模式。"""
        return team.list_cases() + [item for item, _ in additional_cases]

    @app.get(
        "/api/cases/all",
        summary="全量查询预置案例、上传数据和历史案例（管理员）",
        dependencies=[Depends(require_admin)],
        response_model_exclude_none=True,
    )
    async def all_cases(response: Response, include_tasks: bool = False) -> CaseCatalog:
        """输入是否展开全部任务，输出全局案例目录、任务数量和最近更新的任务。"""
        response.headers["Cache-Control"] = "no-store"
        return await asyncio.to_thread(
            case_catalog, await cases(), datasets, store, include_tasks
        )

    # Swagger 在没有 Vue 前端时可直接切换三组样例。
    sample_path = Path(__file__).resolve().parents[1] / "fixtures" / "requests.json"
    examples = {
        t["mode"]: {"summary": t["goal"], "value": t}
        for t in json.loads(sample_path.read_text(encoding="utf-8"))
    }
    examples["upload"] = {
        "summary": "诊断上传表格（替换为上传返回的 dataset_id）",
        "value": {
            "dataset_id": "ds_" + "0" * 32,
            "mode": "diagnose",
            "goal": "检查缺失、重复和数值离群点",
            "params": {},
        },
    }
    examples["real_completion"] = {
        "summary": "真实缺失补全（替换上传编号和列名）",
        "value": {
            "dataset_id": "ds_" + "0" * 32,
            "mode": "completion",
            "goal": "补全传感器缺失读数",
            "params": {
                "numeric_columns": ["x", "y"],
                "rank": 1,
                "seed": 42,
                "n_iter_max": 250,
            },
        },
    }
    examples["labeled_anomaly"] = {
        "summary": "异常检测并按真实标签评分（替换上传编号和列名）",
        "value": {
            "dataset_id": "ds_" + "0" * 32,
            "mode": "anomaly",
            "goal": "定位异常并评分",
            "params": {"label_column": "is_anomaly"},
        },
    }

    @app.post("/api/tasks", status_code=202, summary="提交治理任务，可指定 model_id")
    async def submit(
        background: BackgroundTasks,
        task: Annotated[Task, Body(openapi_examples=examples)],
    ):
        """输入：预置案例或上传数据集、模式、目标和参数。输出：入队的唯一编号。"""
        if task.dataset_id:
            # 入队前校验原件，绑定所选工作表，避免不同用户同时切表互相影响。
            table, info = await asyncio.to_thread(
                datasets.read, task.dataset_id, task.sheet_index
            )
            if task.mode not in info["modes"]:
                raise HTTPException(422, "该工作表不支持所选模式，请检查数值列和记录数")
            if task.mode != "diagnose":
                await asyncio.to_thread(validate_selection, task, info, table.records)
            modules = await asyncio.to_thread(
                upload_modules, team, table, info, task.params.get("label_column")
            )
            task = task.model_copy(update={"sheet_index": info["sheet_index"]})
        else:
            case = next(
                (c for c in await cases() if c["case_id"] == task.case_id), None
            )
            if not case or task.mode not in case["modes"]:
                return JSONResponse(
                    status_code=422,
                    content={"code": "INVALID_CASE", "message": "未知案例或模式不适用"},
                )
            modules = next(
                (m for item, m in additional_cases if item["case_id"] == task.case_id),
                team,
            )
        registry, source = await registry_snapshot()
        # source 说明本次如何生成计划。model_id 优先采用用户选择，省略时使用列表第一项。
        model_id = task.model_id or next(iter(registry))
        if model_id not in registry:
            return JSONResponse(
                status_code=422,
                content={"code": "INVALID_MODEL", "message": "模型未启用或不存在"},
            )
        # provider 最初可能只是脱敏的配置详情。resolve 会取出调用 API 所需的完整配置。
        provider = registry[model_id]
        if isinstance(provider, ConfigView):
            provider = await asyncio.to_thread(configs.resolve, model_id)
        # 每个任务独立绑定一个配置，其他用户切换模型不会改变当前任务。
        task = task.model_copy(update={"model_id": model_id})
        # state 是新建的任务记录。前端先拿到 task_id，后台用同一份 state 执行 run_task。
        state = await asyncio.to_thread(store.new_task, task, modules.source, source)
        messages = Messages(store, state["task_id"], live_text)
        background.add_task(stream_task, state, task, modules, provider, messages)
        return {"task_id": state["task_id"], "status": "queued", "model_id": model_id}

    async def stream_task(state, task, modules, provider, messages):
        """输入已入队任务和消息写入器，输出持久化成功后的最终事件。"""
        try:
            await run_task(store, state, task, modules, provider, replay_id, messages)
            final = await asyncio.to_thread(store.read_summary, state["task_id"])
        except Exception:
            messages.finish({"status": "failed"})
            raise
        messages.finish(final)

    @app.get(
        "/api/tasks/{task_id}/stream",
        response_class=StreamingResponse,
        responses={200: {"content": {"text/event-stream": {}}}},
    )
    async def stream(task_id: str, request: Request, after: int = 0):
        """输入任务编号和最后接收的事件编号，输出可重连续传的 SSE 消息。"""
        await get_record(task_id)
        path = location(store, task_id)
        if not path.is_file():
            raise HTTPException(404, "该历史任务没有流式记录")
        try:
            cursor = max(after, int(request.headers.get("last-event-id", "0")))
        except ValueError:
            raise HTTPException(422, "事件编号无效") from None
        if after < 0 or cursor < 0:
            raise HTTPException(422, "事件编号无效")
        return StreamingResponse(
            subscribe(path, cursor),
            media_type="text/event-stream",
            headers={
                "Cache-Control": "no-cache, no-transform",
                "X-Accel-Buffering": "no",
            },
        )

    @app.get("/api/tasks/{task_id}")
    async def progress(task_id: str):
        """输入：任务编号。输出：供 Vue 轮询的状态、阶段、来源和说明。"""
        state = await get_record(task_id)
        return {
            key: state[key]
            for key in (
                "task_id",
                "status",
                "stage",
                "message",
                "source",
                "planner_source",
                "model_id",
                "excel_url",
            )
            if key in state
        }

    @app.get("/api/tasks/{task_id}/timeline")
    async def timeline(task_id: str):
        """输入任务编号，输出供前端绘制时间线的阶段和工具统计，不返回模型原文。"""
        state = await get_record(task_id)
        events = await asyncio.to_thread(store.timeline, task_id)
        tools = []
        for step in state.get("executions", []):
            verdict = step.get("verification") or {}
            tools.append(
                {
                    "tool": step.get("tool"),
                    "status": step.get("status"),
                    "elapsed_ms": step.get("elapsed_ms"),
                    "passed": verdict.get("passed"),
                    "continue": verdict.get("continue"),
                }
            )
        return {
            "task_id": task_id,
            "status": state["status"],
            "stage": state["stage"],
            "events": events,
            "rounds": state.get("round_count", len(state.get("rounds", []))),
            "tools": tools,
        }

    @app.get("/api/tasks/{task_id}/result")
    async def result(task_id: str):
        """输入：任务编号。输出：终态记录，失败时不含未验证的工具输出。"""
        state = await get_record(task_id, full=True)
        if state["status"] not in FINAL:
            raise HTTPException(409, "任务尚未结束")
        return state

    @app.get(
        "/api/tasks/{task_id}/report",
        response_class=Response,
        responses={
            200: {
                "content": {
                    "text/markdown": {},
                    "application/json": {},
                    "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet": {
                        "schema": {"type": "string", "format": "binary"}
                    },
                }
            }
        },
    )
    async def report(task_id: str, format: Literal["json", "md", "xlsx"] = "json"):
        """输入：任务编号和格式。输出：已验证报告或待复核诊断说明文件。"""
        state = await get_record(task_id)
        if state["status"] not in ("succeeded", "needs_review"):
            raise HTTPException(409, "暂无报告")
        if format == "xlsx" and (
            state["status"] != "succeeded" or not state.get("excel_url")
        ):
            raise HTTPException(409, "该任务没有可下载的 Excel 结果")
        try:
            if isinstance(store, MySQLStore) or format == "xlsx":
                if isinstance(store, MySQLStore):
                    path = await asyncio.to_thread(
                        store.download, task_id, "reports", format
                    )
                else:
                    path = store.folder(task_id) / "report.xlsx"
                    if not path.is_file():
                        raise FileNotFoundError
                return FileResponse(
                    path,
                    filename=f"{state['task_id']}.{format}",
                    media_type={
                        "json": "application/json",
                        "md": "text/markdown",
                        "xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                    }[format],
                    headers={
                        "Cache-Control": "no-store",
                        "X-Content-Type-Options": "nosniff",
                    },
                )
            content = await asyncio.to_thread(store.read_report, task_id, format)
        except FileNotFoundError:
            raise HTTPException(404, "报告不存在") from None
        return Response(
            content,
            headers={
                "Content-Disposition": f'attachment; filename="{state["task_id"]}.{format}"'
            },
            media_type="application/json" if format == "json" else "text/markdown",
        )

    @app.get(
        "/api/tasks/{task_id}/trace",
        summary="下载执行实录（含原始数据，仅管理员）",
        dependencies=[Depends(require_admin)],
        response_class=Response,
        responses={200: {"content": {"text/html": {}, "application/json": {}}}},
    )
    async def trace_report(task_id: str, format: Literal["html", "json"] = "html"):
        """输入：任务编号及格式。输出：各终态的详细实录，未采集的旧任务返回 404。"""
        state = await get_record(task_id)
        if state["status"] not in FINAL:
            raise HTTPException(409, "任务尚未结束")
        try:
            if isinstance(store, MySQLStore):
                path = await asyncio.to_thread(
                    store.download, task_id, "traces", format
                )
                return FileResponse(
                    path,
                    filename=f"{state['task_id']}-trace.{format}",
                    media_type="text/html" if format == "html" else "application/json",
                    headers={
                        "Cache-Control": "no-store",
                        "X-Content-Type-Options": "nosniff",
                    },
                )
            body = await asyncio.to_thread(store.read_trace, task_id, format)
        except FileNotFoundError:
            raise HTTPException(
                404, "该任务未保存执行实录，历史任务不会自动还原"
            ) from None
        return Response(
            body,
            media_type="text/html" if format == "html" else "application/json",
            headers={
                "Content-Disposition": f'attachment; filename="{state["task_id"]}-trace.{format}"',
                "Cache-Control": "no-store",
                "X-Content-Type-Options": "nosniff",
            },
        )

    return app

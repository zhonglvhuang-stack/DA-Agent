"""供 Vue 配置管理页面调用的接口。"""

import asyncio
import os
import secrets
from typing import Annotated

from fastapi import APIRouter, Depends, Security
from fastapi.security import APIKeyHeader

from agent.llm_client import request_model
from agent.model_configs import (
    ConfigChanges,
    ConfigCreate,
    ConfigError,
    ConfigView,
    ModelConfigs,
)
from contracts import Provider, Strict

admin_header = APIKeyHeader(name="X-Admin-Token", scheme_name="ModelAdminToken", auto_error=False)


def require_admin(token: Annotated[str | None, Security(admin_header)]):
    """输入：管理请求头。输出：通过时无返回值，令牌缺失或不匹配时拒绝。"""
    # expected 是后端管理令牌，只用于核对请求头。模型服务认证使用另一把 API Key。
    expected = os.getenv("MODEL_ADMIN_TOKEN")
    if not expected:
        raise ConfigError(503, "ADMIN_NOT_CONFIGURED", "请先在服务器初始化模型管理令牌")
    if not token or not secrets.compare_digest(token.encode(), expected.encode()):
        raise ConfigError(401, "ADMIN_REQUIRED", "需要有效的模型配置管理令牌")


class ProbeResult(Strict):
    ok: bool
    model: str
    elapsed_ms: float
    error: str | None = None
    http_status: int | None = None


async def probe(provider):
    """输入：单个模型配置。输出：连通性、耗时和上游错误类型，不返回上游正文。"""
    # record 保存这次连通性测试的结果，前端根据 ok 和错误类型显示提示。
    record = await request_model(provider, {}, False, probe=True)
    return ProbeResult(
        ok="error" not in record,
        model=provider.model,
        elapsed_ms=record["elapsed_ms"],
        error=record.get("error"),
        http_status=record.get("http_status"),
    )


def config_router(db: ModelConfigs):
    """输入：模型配置仓库。输出：带管理认证的配置路由。"""
    router = APIRouter(
        prefix="/api/model-configs", tags=["模型配置管理"], dependencies=[Depends(require_admin)]
    )

    @router.get("", summary="查询全部配置（含停用项）")
    def list_configs() -> list[ConfigView]:
        """输入：无。输出：已脱敏的所有数据库模型配置。"""
        return db.list_all()

    @router.post("", status_code=201, summary="保存模型配置")
    def create_config(data: ConfigCreate) -> ConfigView:
        """输入：API 根地址、模型、可选密钥等。输出：已保存的公开详情。"""
        return db.create(data)

    @router.post("/test", summary="保存前测试连接，不写入数据库")
    async def test_draft(data: ConfigCreate) -> ProbeResult:
        """输入：表单中的完整连接配置。输出：一次非流式 Chat Completions 检测结果。"""
        return await probe(
            Provider(
                name="draft",
                model=data.model,
                base_url=data.base_url,
                api_key=data.api_key,
                timeout=data.timeout,
            )
        )

    @router.get("/{config_id}", summary="查询配置详情")
    def detail(config_id: str) -> ConfigView:
        """输入：配置编号。输出：脱敏配置详情。"""
        return db.get(config_id)

    @router.patch("/{config_id}", summary="修改配置，省略 api_key 则保留原密钥")
    def update(config_id: str, data: ConfigChanges) -> ConfigView:
        """输入：配置编号、待修改字段。输出：更新后的公开详情。"""
        return db.patch(config_id, data)

    @router.delete("/{config_id}", status_code=204, summary="删除配置，保留任务历史")
    def remove(config_id: str):
        """输入：配置编号。输出：删除成功返回 HTTP 204。"""
        db.delete(config_id)

    @router.post("/{config_id}/test", summary="测试已保存的配置")
    async def test_saved(config_id: str) -> ProbeResult:
        """输入：配置编号。输出：实际连接结果，停用的配置也可单独测试。"""
        provider = await asyncio.to_thread(db.resolve, config_id, testing=True)
        return await probe(provider)

    return router

"""面向 OpenAI Chat Completions 兼容服务，共用已选的单个服务配置。"""

import asyncio
import ipaddress
import json
import re
import socket
from time import perf_counter
from urllib.parse import urlsplit

from openai import APITimeoutError, AsyncOpenAI, DefaultAsyncHttpxClient
from pydantic_core import from_json

from agent.model_configs import is_local_host, normalize_url
from agent.prompts import RETRY_SUFFIX
from agent.trace import note


async def check_destination(url):
    """输入：管理端配置的地址。输出：可访问时无返回值，拒绝非本机的私网目标。"""
    parts = urlsplit(normalize_url(url))
    if is_local_host(parts.hostname):
        return
    addresses = await asyncio.get_running_loop().getaddrinfo(
        parts.hostname, parts.port or 443, type=socket.SOCK_STREAM
    )
    if not addresses or any(
        not ipaddress.ip_address(a[4][0]).is_global
        or ipaddress.ip_address(a[4][0]).is_multicast
        for a in addresses
    ):
        raise ValueError("禁止访问未授权的内网地址")


async def request_model(
    provider, prompt, retry, *, probe=False, instruction=None, on_text=None
):
    """输入：来源配置、允许外发的上下文、是否重试。输出：模型正文、用量或错误类型及耗时。"""
    start = perf_counter()
    # entry 记录单次请求的模型、耗时、用量、正文或错误，随后加入本轮 attempts。
    entry = {"model": provider.model}
    # API Key 由 MySQL 配置解密得来。匿名本地服务使用占位值，避免 SDK 读取环境中的其他密钥。
    key = (
        provider.api_key.get_secret_value()
        if provider.api_key is not None
        else "local-no-auth"
    )
    # system 规定模型必须遵守的输出格式，prompt 则提供这次任务的数据和可选工具。
    if not probe and not instruction:
        raise ValueError("治理模型请求必须指定当前阶段的系统提示词")
    system = instruction + RETRY_SUFFIX if retry and not probe else instruction
    try:
        if not key:
            entry["error"] = "missing_key"
            return entry
        # 禁止 SDK 隐式重试。每个来源的超时独立，网络故障不追加调用费用。
        async with asyncio.timeout(provider.timeout):
            await check_destination(provider.base_url)
            # 禁用自动重定向。连接测试只发送固定短消息，不包含治理数据。
            async with AsyncOpenAI(
                api_key=key,
                base_url=provider.base_url,
                timeout=provider.timeout,
                max_retries=0,
                http_client=DefaultAsyncHttpxClient(
                    follow_redirects=False, trust_env=False
                ),
            ) as client:
                # response 是 SDK 返回的完整响应。探测连接时只发送固定短消息。
                payload = {
                    "model": provider.model,
                    "messages": [{"role": "user", "content": "Reply with OK only."}]
                    if probe
                    else [
                        {"role": "system", "content": system},
                        {
                            "role": "user",
                            "content": json.dumps(prompt, ensure_ascii=False),
                        },
                    ],
                }
                if not probe:
                    note(
                        "模型请求",
                        "以下 messages 原样传给 SDK，不含认证头。",
                        payload=payload,
                        attempt=1 + int(retry),
                    )
                if on_text:
                    # 仅解读字段可逐段发布，忽略推理字段，完整 JSON 仍要做类型校验。
                    response = await client.chat.completions.create(
                        **payload, stream=True, stream_options={"include_usage": True}
                    )
                    content = shown = ""
                    usage = finish = None
                    async for chunk in response:
                        usage = chunk.usage or usage
                        if not chunk.choices:
                            continue
                        choice = chunk.choices[0]
                        finish = choice.finish_reason or finish
                        content += choice.delta.content or ""
                        if len(content) > 12000:
                            raise ValueError("解读过长")
                        try:
                            value = from_json(content, allow_partial="trailing-strings")
                        except ValueError:
                            continue
                        text = (
                            value.get("interpretation")
                            if isinstance(value, dict)
                            else None
                        )
                        if (
                            isinstance(text, str)
                            and text.startswith(shown)
                            and len(text) <= 1000
                        ):
                            # 暂扣可能落在分片边界内的密钥前缀。
                            text = text.replace(key, "[REDACTED]")
                            for n in range(min(len(text), len(key) - 1), 0, -1):
                                if text.endswith(key[:n]):
                                    text = text[:-n]
                                    break
                            if text.startswith(shown) and len(text) > len(shown):
                                on_text(text[len(shown) :])
                                shown = text
                else:
                    response = await client.chat.completions.create(**payload)
                    content = response.choices[0].message.content or ""
                    finish = response.choices[0].finish_reason
                    usage = response.usage
                if not isinstance(content, str) or not content.strip():
                    entry["error"] = "empty_response"
                elif not probe:
                    # 某些服务可能回显认证字段，不把原始密钥写入任务日志。
                    entry["content"] = (
                        content.replace(key, "[REDACTED]")
                        if len(key) >= 8
                        else re.sub(
                            r"(?<!\w)" + re.escape(key) + r"(?!\w)",
                            "[REDACTED]",
                            content,
                        )
                    )
                entry["finish_reason"] = finish
                entry["tokens"] = usage.total_tokens if usage else None
    except (TimeoutError, APITimeoutError):
        entry["error"] = "timeout"
    except Exception as exc:  # noqa: BLE001 - 隔离单个外部来源的所有错误。
        # 服务端错误正文可能含请求信息，禁止原样记录。
        entry["error"] = type(exc).__name__
        entry["http_status"] = getattr(exc, "status_code", None)
    finally:
        entry["elapsed_ms"] = round((perf_counter() - start) * 1000, 2)
        if not probe:
            note(
                "模型返回",
                "请求失败，停止尝试。"
                if "error" in entry
                else "content 是解析前的回复正文。",
                attempt=1 + int(retry),
                **entry,
            )
    return entry

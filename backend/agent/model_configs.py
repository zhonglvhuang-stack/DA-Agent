"""MySQL 模型配置。管理接口与任务共用，只有执行请求时才解密。"""

import json
import os
import re
from datetime import datetime
from urllib.parse import urlsplit
from uuid import uuid4

from cryptography.fernet import Fernet, InvalidToken
from pydantic import Field, SecretStr, field_validator, model_validator

from agent.mysql_store import MySQLStore, StorageError
from contracts import Provider, Strict

NAME_PATTERN = r"^[a-zA-Z0-9][a-zA-Z0-9._-]{0,63}$"


class ConfigError(ValueError):
    def __init__(self, status, code, message):
        """输入：HTTP 状态、业务码和安全提示。输出：不包含用户凭据的异常。"""
        super().__init__(message)
        self.status = status
        self.code = code


def is_local_host(host):
    """输入：URL 解析后的主机名。输出：是否为本机回环地址，与端口无关。"""
    return host in {"localhost", "127.0.0.1", "::1"}


def normalize_url(value):
    """输入：用户填写的 API 根地址。输出：规范化地址，拒绝内嵌凭据及非预期协议。"""
    if any(c in value for c in ("?", "#", "@", "\\")) or re.search(r"[\x00-\x20]", value):
        raise ValueError("请提供不含凭据、空白、查询参数或片段的 base_url")
    parts = urlsplit(value)
    if not parts.hostname or parts.port == 0 or "%" in parts.netloc:
        raise ValueError("API 地址不合法")
    origin = f"{parts.scheme}://{parts.netloc.lower()}"
    if parts.scheme != "https" and not (parts.scheme == "http" and is_local_host(parts.hostname)):
        raise ValueError("本机请用 localhost、127.0.0.1 或 [::1]，远程服务请用 HTTPS")
    path = parts.path.rstrip("/")
    if path.lower().endswith("/chat/completions"):
        raise ValueError("base_url 应填根地址，请去掉 /chat/completions")
    return origin + path


class ConfigChanges(Strict):
    base_url: str | None = Field(default=None, min_length=1, max_length=1024)
    model: str | None = Field(default=None, min_length=1, max_length=255)
    api_key: SecretStr | None = Field(default=None, description="修改时省略保留原密钥，显式 null 清除")
    timeout: float | None = Field(default=None, gt=0, le=120)
    enabled: bool | None = None

    @field_validator("base_url")
    @classmethod
    def validate_url(cls, value):
        """输入：可选地址。输出：标准根地址。"""
        return normalize_url(value) if value else value

    @field_validator("api_key")
    @classmethod
    def validate_secret(cls, value):
        """输入：可选密钥。输出：合规的认证字符串或空值。"""
        if value is not None and not re.fullmatch(r"[!-~]{1,4096}", value.get_secret_value()):
            raise ValueError("密钥不能为空或包含空白字符，无需认证时传 null")
        return value

    @model_validator(mode="after")
    def check_changes(self):
        """输入：显式传入的字段。输出：非空变更集，仅密钥允许清空。"""
        if not self.model_fields_set or any(
            getattr(self, k) is None for k in self.model_fields_set - {"api_key", "name"}
        ):
            raise ValueError("请提供有效的配置字段")
        return self


class ConfigCreate(ConfigChanges):
    name: str | None = Field(
        default=None, pattern=NAME_PATTERN, description="可选的固定别名，省略则自动生成"
    )
    base_url: str = Field(min_length=1, max_length=1024)
    model: str = Field(min_length=1, max_length=255)
    timeout: float = Field(default=20, gt=0, le=120)
    enabled: bool = True


class ConfigView(Strict):
    id: str
    base_url: str
    model: str
    timeout: float
    enabled: bool
    has_api_key: bool
    created_at: datetime
    updated_at: datetime


def cipher():
    """输入：后台加密主密钥。输出：密钥加解密对象，不向前端披露主密钥。"""
    try:
        return Fernet(os.environ["MODEL_ENCRYPTION_KEY"])
    except (KeyError, ValueError) as exc:
        raise StorageError("未配置有效的模型加密密钥") from exc


def encrypt_key(name, url, key):
    """输入：配置 ID、地址和密钥。输出：与目标地址绑定的密文，匿名模型返回空值。"""
    if key is None:
        return None
    return cipher().encrypt(json.dumps([name, url, key.get_secret_value()]).encode())


def decrypt_key(name, url, token):
    """输入：配置 ID、地址和数据库密文。输出：仅供当前任务使用的 SecretStr。"""
    if token is None:
        return None
    try:
        saved_name, saved_url, key = json.loads(cipher().decrypt(bytes(token)))
    except InvalidToken as exc:
        raise StorageError("无法解密模型密钥，请检查加密主密钥") from exc
    if name != saved_name or url != saved_url:
        raise StorageError("配置和密钥不匹配")
    return SecretStr(key)


class ModelConfigs:
    def __init__(self, store: MySQLStore):
        """输入：MySQL 存储。输出：模型配置仓库。"""
        self.store = store
        self.reserved = {"mock", "replay"}

    def _select(self, cur, name=None):
        """输入：当前事务和可选 ID。输出：不含密文和明文的配置视图列表。"""
        sql = """SELECT id,base_url,model,timeout_seconds,enabled,encrypted_key IS NOT NULL,
                        created_at,updated_at FROM governance_model_configs"""
        if name is None:
            cur.execute(sql + " ORDER BY created_at,id")
        else:
            cur.execute(sql + " WHERE id=%s", (name,))
        return [
            ConfigView(
                id=r[0],
                base_url=r[1],
                model=r[2],
                timeout=r[3],
                enabled=bool(r[4]),
                has_api_key=bool(r[5]),
                created_at=r[6],
                updated_at=r[7],
            )
            for r in cur.fetchall()
        ]

    def list_all(self):
        """输入：无。输出：所有已保存配置，含停用项。"""
        with self.store.transaction() as cur:
            return self._select(cur)

    def get(self, name):
        """输入：配置 ID。输出：脱敏配置详情，不存在时报 404。"""
        with self.store.transaction() as cur:
            entries = self._select(cur, name)
            if not entries:
                raise ConfigError(404, "NOT_FOUND", "模型配置不存在")
            return entries[0]

    def create(self, data: ConfigCreate):
        """输入：新配置。输出：生成或指定 ID 后的公开配置。"""
        # name 是配置表主键，也是前端提交的 model_id。省略时自动生成别名。
        name = data.name or "model-" + uuid4().hex[:12]
        if name in self.reserved:
            raise ConfigError(409, "ID_RESERVED", "该编号已由内置配置使用")
        try:
            with self.store.transaction() as cur:
                cur.execute(
                    """INSERT INTO governance_model_configs
                  (id,base_url,model,encrypted_key,timeout_seconds,enabled) VALUES (%s,%s,%s,%s,%s,%s)""",
                    (
                        name,
                        data.base_url,
                        data.model,
                        encrypt_key(name, data.base_url, data.api_key),
                        data.timeout,
                        data.enabled,
                    ),
                )
                return self._select(cur, name)[0]
        except StorageError as exc:
            if getattr(exc.__cause__, "errno", None) == 1062:
                raise ConfigError(409, "DUPLICATE_ID", "模型配置编号已存在") from None
            raise

    def patch(self, name, data: ConfigChanges):
        """输入：配置 ID 和局部修改。输出：行锁保护下更新后的脱敏详情。"""
        with self.store.transaction() as cur:
            cur.execute(
                """SELECT base_url,model,encrypted_key,timeout_seconds,enabled
                          FROM governance_model_configs WHERE id=%s FOR UPDATE""",
                (name,),
            )
            row = cur.fetchone()
            if not row:
                raise ConfigError(404, "NOT_FOUND", "模型配置不存在")
            # row 的下标 0 到 4 依次对应旧地址、模型名、密钥密文、超时秒数和启用状态。
            url = data.base_url or row[0]
            token = row[2]  # 数据库里保存的 API Key 密文。只改模型名时保留它。
            # 变更地址时绝不把旧供应商的密钥转发到新地址。
            if "api_key" in data.model_fields_set:
                token = encrypt_key(name, url, data.api_key)
            elif token and url != row[0]:
                raise ConfigError(422, "KEY_REQUIRED", "更换地址时请重新输入密钥或明确传 null")
            cur.execute(
                """UPDATE governance_model_configs SET base_url=%s,model=%s,encrypted_key=%s,
                           timeout_seconds=%s,enabled=%s WHERE id=%s""",
                (
                    url,
                    data.model or row[1],
                    token,
                    data.timeout or row[3],
                    row[4] if data.enabled is None else data.enabled,
                    name,
                ),
            )
            return self._select(cur, name)[0]

    def delete(self, name):
        """输入：配置 ID。输出：无，仅删除配置，历史任务不受影响。"""
        with self.store.transaction() as cur:
            cur.execute("DELETE FROM governance_model_configs WHERE id=%s", (name,))
            if not cur.rowcount:
                raise ConfigError(404, "NOT_FOUND", "模型配置不存在")

    def resolve(self, name, *, testing=False):
        """输入：模型 ID 和是否测试。输出：单个模型运行时配置，禁止任务使用停用项。"""
        with self.store.transaction() as cur:
            cur.execute(
                """SELECT base_url,model,encrypted_key,timeout_seconds,enabled
                           FROM governance_model_configs WHERE id=%s""",
                (name,),
            )
            row = cur.fetchone()
        if not row or not (row[4] or testing):
            raise ConfigError(404, "NOT_FOUND", "配置不存在或已停用")
        return Provider(
            name=name,
            base_url=row[0],
            model=row[1],
            api_key=decrypt_key(name, row[0], row[2]),
            timeout=row[3],
        )

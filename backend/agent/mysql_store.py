"""MySQL 8 存储。一次状态变更、对应日志和最终报告使用同一笔事务。"""

import json
import os
import re
from contextlib import contextmanager, suppress
from datetime import UTC, datetime
from pathlib import Path

import mysql.connector
from mysql.connector import Error

from agent.artifacts import Artifacts, StorageError
from agent.store import TaskStore


class MySQLStore(TaskStore):
    name = "mysql"

    def __init__(self):
        """输入：进程中的 MYSQL_* 配置。输出：暂未建立网络连接的 MySQL 存储。"""
        self.files = Artifacts()
        self.database = os.getenv("MYSQL_DATABASE", "da_agent")
        if not re.fullmatch(r"[A-Za-z0-9_]{1,64}", self.database):
            raise ValueError("MYSQL_DATABASE 仅允许字母、数字和下划线，最长 64 个字符")
        # 连接参数只在后端使用。time_zone 统一为 UTC，确保事件时间可比较。
        self._settings = {
            "host": os.getenv("MYSQL_HOST", "127.0.0.1"),
            "port": int(os.getenv("MYSQL_PORT", "3306")),
            "user": os.getenv("MYSQL_USER", ""),
            "password": os.getenv("MYSQL_PASSWORD", ""),
            "charset": "utf8mb4",
            "connection_timeout": 5,
            "autocommit": False,
            "time_zone": "+00:00",
        }

    @contextmanager
    def transaction(self, *, server_only=False):
        """输入：是否只连接服务器。输出：当前事务专用游标，异常时回滚。"""
        if not self._settings["user"]:
            raise StorageError(
                "请在 backend/.env 填写 MYSQL_USER 和 MYSQL_PASSWORD 后重启服务"
            )
        # 复制连接设置。首次建库时 server_only 为 True，先连接服务器，再创建目标库。
        config = dict(self._settings)
        if not server_only:
            config["database"] = self.database
        try:
            # 不跨线程共享连接，也不在等待模型时占用连接。
            with mysql.connector.connect(**config) as conn:
                try:
                    with conn.cursor() as cursor:
                        yield cursor
                    conn.commit()
                except Exception:
                    conn.rollback()
                    raise
        except Error as exc:
            raise StorageError(
                f"MySQL 操作失败，错误码 {exc.errno}，请检查 .env、数据库权限和服务状态"
            ) from exc

    def initialize(self):
        """输入：无。输出：无，库不存在时创建库并补齐缺少的表。"""
        try:
            self.ping()
        except StorageError as exc:
            # 仅处理 1049（数据库不存在），鉴权失败等情况不会触发建库。
            if getattr(exc.__cause__, "errno", None) != 1049:
                raise
            with self.transaction(server_only=True) as cur:
                cur.execute(
                    f"CREATE DATABASE IF NOT EXISTS `{self.database}` CHARACTER SET utf8mb4"
                )
        schema = Path(__file__).with_name("schema.sql").read_text(encoding="utf-8")
        with self.transaction() as cur:
            for statement in schema.split(";"):
                if statement.strip():
                    cur.execute(statement)

    def ping(self):
        """输入：无。输出：成功返回空，连接失败抛出 StorageError。"""
        with self.transaction() as cur:
            cur.execute("SELECT 1")
            cur.fetchone()

    def write(self, snapshot, events, reports=None, *, importing=False, trace=None):
        """输入：任务快照、事件、可选报告及导入标识。输出：是否写入，已导入编号跳过。"""
        task_id = snapshot["task_id"]
        # request 是用户提交的任务参数，用于提取案例编号和治理模式。
        request = snapshot["request"]
        body = json.dumps(snapshot, ensure_ascii=False, allow_nan=False)
        retired = []
        with self.transaction() as cur:
            if importing:
                cur.execute(
                    "SELECT 1 FROM governance_tasks WHERE task_id=%s FOR UPDATE",
                    (task_id,),
                )
                if cur.fetchone():
                    return False
            if importing or snapshot["status"] == "queued":
                cur.execute(
                    """INSERT INTO governance_tasks
                       (task_id,case_id,mode,model_id,status,stage,snapshot)
                       VALUES (%s,%s,%s,%s,%s,%s,%s)""",
                    (
                        task_id,
                        request.get("dataset_id") or request["case_id"],
                        request["mode"],
                        snapshot.get("model_id"),
                        snapshot["status"],
                        snapshot["stage"],
                        summary(snapshot),
                    ),
                )
            else:
                cur.execute(
                    "UPDATE governance_tasks SET status=%s, stage=%s, snapshot=%s WHERE task_id=%s",
                    (snapshot["status"], snapshot["stage"], summary(snapshot), task_id),
                )
            if events:
                cur.executemany(
                    """INSERT INTO governance_events
                       (task_id,status,stage,message,recorded_at) VALUES (%s,%s,%s,%s,%s)""",
                    [
                        (
                            task_id,
                            e["status"],
                            e["stage"],
                            e["message"],
                            datetime.fromisoformat(e["time"])
                            .astimezone(UTC)
                            .replace(tzinfo=None),
                        )
                        for e in events
                    ],
                )
            self.files.put(cur, task_id, "snapshots", "json", body, retired)
            if reports is not None:
                for fmt in ("json", "md"):
                    self.files.put(cur, task_id, "reports", fmt, reports[fmt], retired)
                if "xlsx" in reports:
                    self.files.put(
                        cur, task_id, "reports", "xlsx", reports["xlsx"], retired
                    )
            if trace and self.trace_enabled:
                for fmt in ("json", "html"):
                    if trace.get(fmt) is not None:
                        self.files.put(cur, task_id, "traces", fmt, trace[fmt], retired)
        # 只在数据库确认提交之后删除旧版。提交结果未知时保留未登记版本，离线清理。
        for path in retired:
            with suppress(OSError):
                path.unlink(missing_ok=True)
        return True

    def download(self, task_id, category, fmt):
        """输入任务编号、类别及格式，输出只供后端下载路由使用的文件路径。"""
        with self.transaction() as cur:
            return self.files.lookup(cur, task_id, category, fmt)

    def read_trace(self, task_id, fmt):
        """输入任务与格式，输出已校验的调试实录。"""
        return self.download(task_id, "traces", fmt).read_bytes().decode("utf8")

    def read_report(self, task_id, fmt):
        """输入任务与格式，输出已校验的治理报告。"""
        return self.download(task_id, "reports", fmt).read_bytes().decode("utf8")

    def case_tasks(self):
        """输入当前数据库，输出按更新时间倒序的任务索引，不读取快照或报告。"""
        with self.transaction() as cur:
            cur.execute(
                """SELECT case_id,task_id,mode,status,stage,updated_at
                   FROM governance_tasks ORDER BY updated_at DESC, task_id DESC"""
            )
            return [(*row[:-1], row[-1].replace(tzinfo=UTC)) for row in cur]

    def read_summary(self, task_id):
        """输入任务编号，输出仅用于状态轮询的小型记录。"""
        with self.transaction() as cur:
            cur.execute(
                "SELECT snapshot FROM governance_tasks WHERE task_id=%s", (task_id,)
            )
            row = cur.fetchone()
        if not row:
            raise FileNotFoundError
        return json.loads(row[0])

    def read_record(self, task_id):
        """输入编号，输出原始任务快照。事务内读取以免与阶段版本更换冲突。"""
        with self.transaction() as cur:
            cur.execute(
                "SELECT snapshot FROM governance_tasks WHERE task_id=%s FOR SHARE",
                (task_id,),
            )
            row = cur.fetchone()
            if not row:
                raise FileNotFoundError
            state = json.loads(row[0])
            if state.get("storage_version") != 2:
                return state
            try:
                return json.loads(
                    self.files.lookup(cur, task_id, "snapshots", "json").read_bytes()
                )
            except (OSError, ValueError) as exc:
                raise StorageError("任务快照不可读") from exc

    def timeline(self, task_id):
        """输入任务编号，输出按时间排列的状态事件，不读取原始调试记录。"""
        with self.transaction() as cur:
            cur.execute(
                """SELECT recorded_at,status,stage FROM governance_events
                WHERE task_id=%s ORDER BY event_id""",
                (task_id,),
            )
            return [
                {"time": t.replace(tzinfo=UTC).isoformat(), "status": s, "stage": g}
                for t, s, g in cur.fetchall()
            ]


def summary(snapshot):
    """输入完整任务快照，输出供轮询的白名单元数据，不含报告、原始行或模型正文。"""
    brief = {
        key: snapshot[key]
        for key in (
            "task_id",
            "model_id",
            "source",
            "planner_source",
            "excel_url",
            "stage",
            "status",
            "message",
        )
        if key in snapshot
    }
    brief["storage_version"] = 2
    brief["round_count"] = len(snapshot.get("rounds", []))
    brief["executions"] = [
        {
            **{k: step.get(k) for k in ("tool", "status", "elapsed_ms")},
            "verification": {
                k: (step.get("verification") or {}).get(k)
                for k in ("passed", "continue")
            },
        }
        for step in snapshot.get("executions", [])
    ]
    return json.dumps(brief, ensure_ascii=False)

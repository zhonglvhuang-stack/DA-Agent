"""任务存储接口及联调文件实现。正式 API 使用 MySQLStore。"""

import json
import os
import re
from abc import ABC, abstractmethod
from datetime import UTC, datetime
from pathlib import Path
from uuid import uuid4

from agent.trace import bundle
from contracts import Task

FINAL = {
    "succeeded",
    "needs_review",
    "failed",
}  # 这三种状态都表示运行结束，前端可以停止轮询。


class TaskStore(ABC):
    @property
    def trace_enabled(self):
        """输入进程配置，输出是否为新任务记录原始调试细节。"""
        return os.getenv("TRACE_ENABLED", "true").strip().lower() in (
            "true",
            "yes",
            "1",
            "on",
        )

    def read_summary(self, task_id):
        """输入编号，输出供状态轮询使用的记录。"""
        return self.read_record(task_id)

    @abstractmethod
    def case_tasks(self):
        """输入当前任务库，输出按最近更新排序的案例编号和任务摘要。"""

    def timeline(self, task_id):
        """输入任务编号，输出不含原始数据和自由文本的事件序列。"""
        lines = (
            (self.folder(task_id) / "events.jsonl")
            .read_text(encoding="utf8")
            .splitlines()
        )
        return [
            {key: event[key] for key in ("time", "status", "stage")}
            for event in map(json.loads, lines)
        ]

    def initialize(self):
        """输入：无。输出：无，供需要初始化的存储实现覆盖。"""

    def ping(self):
        """输入：无。输出：通过时无返回值，不可用时抛异常。"""

    def new_task(self, task: Task, team_source, planner_source):
        """输入：请求、工具与规划来源。输出：已持久化的入队快照。"""
        # state 是一次运行的完整记录。workflow.run_task 逐轮更新它，前端通过任务编号查询。
        state = {
            "task_id": uuid4().hex,  # 每次提交生成新编号，同一个 case_id 可对应多个 task_id。
            "model_id": task.model_id,
            "request": task.model_dump(exclude_none=True),  # 保存校验后的任务输入，离线回放时用来核对参数。
            "source": team_source,  # 数据和工具来自哪里，例如 mock 表示模拟模块。
            "planner_source": planner_source,  # 计划如何产生，例如 live 为在线调用，replay 为回放。
            "rounds": [],  # 每轮规划的记录，包含被拒绝的计划。
            "executions": [],  # 实际工具调用及验证记录。计划被提前拦截时这里可能为空。
            "issues": [],  # 已发现的数据问题和对应证据，例如缺失字段及原始行号。
            "metrics": None,  # 实验指标由工具提供，None 表示没有可用指标。
        }
        self.save(state, "queued", "queued", "任务已创建")
        return state

    def save(self, state, status, stage, message, reports=None):
        """输入：任务、状态、阶段、说明和可选报告。输出：无，写入快照与一条事件。"""
        # snapshot 是本次保存的完整任务状态，event 只记录这一次发生的变化。
        snapshot = dict(state, status=status, stage=stage, message=message)
        event = {
            "time": datetime.now(UTC).isoformat(),
            "task_id": state["task_id"],
            "status": status,  # 整体运行状态，例如 running。
            "stage": stage,  # 当前处理步骤，例如 planning、executing 或 verifying。
            "message": message,
        }
        self.write(snapshot, [event], reports, trace=bundle(snapshot, status in FINAL))
        # 写入成功以后，再修改控制器持有的状态。
        state.update(status=status, stage=stage, message=message)

    @abstractmethod
    def write(self, snapshot, events, reports=None, *, trace=None):
        """输入：快照、变更记录和可选报告。输出：无，提交一次完整变更。"""

    @abstractmethod
    def read_record(self, task_id):
        """输入：任务编号。输出：任务快照，不存在时抛出 FileNotFoundError。"""

    @abstractmethod
    def read_report(self, task_id, fmt):
        """输入：任务编号和格式。输出：已发布的报告文本。"""

    @abstractmethod
    def read_trace(self, task_id, fmt):
        """输入：任务编号、格式。输出：管理员可见的执行实录。"""


class FileStore(TaskStore):
    """用于 demo.py 和单元测试，避免污染业务数据库。"""

    name = "file"

    def __init__(self, root: Path):
        """输入：输出根目录。输出：文件存储实例。"""
        self.root = root

    def case_tasks(self):
        """输入离线目录，输出与数据库一致的任务索引，不返回原始请求。"""
        rows = []
        for path in self.root.glob("*/task.json"):
            tid = path.parent.name
            if (
                not re.fullmatch(r"[0-9a-f]{32}", tid)
                or path.resolve() != path.absolute()
            ):
                continue
            state = self.read_summary(tid)
            request = state["request"]
            key = request.get("dataset_id") or request["case_id"]
            updated = datetime.fromtimestamp(path.stat().st_mtime, UTC)
            rows.append(
                (key, tid, request["mode"], state["status"], state["stage"], updated)
            )
        return sorted(rows, key=lambda row: (row[-1], row[1]), reverse=True)

    def read_trace(self, task_id, fmt):
        """输入：任务编号、格式。输出：离线实录正文。"""
        if fmt not in ("json", "html"):
            raise ValueError("格式错误")
        return (self.folder(task_id) / f"runtime.{fmt}").read_text(encoding="utf-8")

    def folder(self, task_id):
        """输入：任务编号。输出：根目录内对应的任务路径。"""
        if not re.fullmatch(r"[0-9a-f]{32}", task_id):
            raise FileNotFoundError
        return self.root / task_id

    def read_record(self, task_id):
        """输入：任务编号。输出：本地任务快照。"""
        return json.loads(
            (self.folder(task_id) / "task.json").read_text(encoding="utf-8")
        )

    def read_report(self, task_id, fmt):
        """输入：任务编号和格式。输出：报告文本。"""
        if fmt not in ("json", "md"):
            raise ValueError("不支持的报告格式")
        return (self.folder(task_id) / f"report.{fmt}").read_text(encoding="utf-8")

    def write(self, snapshot, events, reports=None, *, trace=None):
        """输入：任务、事件和可选报告。输出：无，原子替换本地任务快照。"""
        directory = self.folder(snapshot["task_id"])
        directory.mkdir(parents=True, exist_ok=True)
        if reports is not None:
            for fmt in ("json", "md"):
                (directory / f"report.{fmt}").write_text(reports[fmt], encoding="utf-8")
            if "xlsx" in reports:
                (directory / "report.xlsx").write_bytes(reports["xlsx"])
        if trace:
            for fmt, body in trace.items():
                if body is not None:
                    (directory / f"runtime.{fmt}").write_text(body, encoding="utf-8")
        tmp = directory / "task.tmp"
        tmp.write_text(
            json.dumps(snapshot, ensure_ascii=False, indent=2, allow_nan=False),
            encoding="utf-8",
        )
        tmp.replace(directory / "task.json")
        with (directory / "events.jsonl").open("a", encoding="utf-8") as stream:
            for event in events:
                stream.write(json.dumps(event, ensure_ascii=False) + "\n")

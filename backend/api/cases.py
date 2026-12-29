"""系统案例目录。只聚合可展示的索引，查询任务详情仍走原有任务接口。"""

import re
from collections import defaultdict
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field

from agent.datasets import Datasets
from agent.store import TaskStore


class TaskEntry(BaseModel):
    task_id: str
    mode: str
    status: str
    stage: str
    updated_at: datetime


class CaseEntry(BaseModel):
    kind: Literal["preset", "upload", "history"]
    name: str
    case_id: str | None = None
    dataset_id: str | None = None
    source: str
    modes: list[str]
    available: bool = Field(description="是否已登记且原件初检可用，提交前以预览为准")
    reason: str = ""
    file_type: str | None = None
    rows: int | None = None
    columns: int | None = None
    sheet_index: int | None = None
    task_count: int = 0
    latest_task: TaskEntry | None = None
    tasks: list[TaskEntry] | None = Field(
        default=None, description="仅 include_tasks=true 时返回，最近更新在前"
    )


class CaseCatalog(BaseModel):
    total: int
    task_count: int
    items: list[CaseEntry]


def case_catalog(
    presets, datasets: Datasets, store: TaskStore, include_tasks: bool
) -> CaseCatalog:
    """输入已注册案例、上传索引及任务库，输出按案例编号聚合的全量目录。"""
    entries = {
        case["case_id"]: CaseEntry(kind="preset", available=True, **case)
        for case in presets
    }
    for info in datasets.list_uploads():
        entries[info["dataset_id"]] = CaseEntry(kind="upload", source="upload", **info)

    # 任务表的 case_id 同时承载预置编号与服务端生成的 ds_ 编号。
    rows = store.case_tasks()
    tasks = defaultdict(list)
    for key, tid, mode, status, stage, updated in rows:
        if key not in entries:
            field = "dataset_id" if re.fullmatch(r"ds_[a-f0-9]{32}", key) else "case_id"
            entries[key] = CaseEntry(
                kind="history",
                name=f"历史案例 · {key}",
                source="history",
                modes=[],
                available=False,
                reason="当前未登记，仅可查看历史任务",
                **{field: key},
            )
        entry = entries[key]
        entry.task_count += 1
        if entry.latest_task is not None and not include_tasks:
            continue
        task = TaskEntry(
            task_id=tid, mode=mode, status=status, stage=stage, updated_at=updated
        )
        if entry.latest_task is None:
            entry.latest_task = task
        if include_tasks:
            tasks[key].append(task)

    if include_tasks:
        for key, entry in entries.items():
            entry.tasks = tasks[key]
    return CaseCatalog(
        total=len(entries), task_count=len(rows), items=list(entries.values())
    )

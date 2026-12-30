"""按数据集编号登记和校验原始上传文件，生产环境只把索引写入 MySQL。"""

import hashlib
import json
import re
from pathlib import Path
from uuid import uuid4

from fastapi import HTTPException

from agent.artifacts import StorageError
from agent.mysql_store import MySQLStore
from agent.tabular import (
    FORMATS,
    MAX_BYTES,
    describe_upload,
    measures,
    parse_table,
    upload_modes,
)


class Datasets:
    def __init__(self, store, integrated=False):
        """输入任务存储，输出共享文件根目录的数据集仓库。"""
        self.db = store if isinstance(store, MySQLStore) else None
        self.integrated = integrated
        self.root = (store.files.root if self.db else store.root).resolve()

    def describe(self, table):
        """输入当前选表，输出与后端当前能力一致的描述。"""
        if self.integrated:
            return describe_upload(table)
        return {**table.describe(), "modes": ["diagnose"]}

    def path(self, uid, fmt):
        """输入服务端编号和格式，输出由白名单生成的路径。"""
        if not re.fullmatch(r"ds_[a-f0-9]{32}", uid):
            raise HTTPException(404, "数据集不存在")
        if fmt not in FORMATS:
            raise StorageError("未知文件类型")
        directory = self.root / "uploads" / fmt
        # uploads/json/ds_*.json 已用于离线索引，原始 JSON 单独放置，兼容旧索引。
        if fmt == "json":
            directory = directory / "raw"
        path = directory / f"{uid}.{fmt}"
        if path.resolve() != path:
            raise StorageError("数据集路径异常")
        return path

    def metadata_path(self, uid):
        """输入数据集编号，输出离线索引路径，始终与上传的原件分离。"""
        if not re.fullmatch(r"ds_[a-f0-9]{32}", uid):
            raise HTTPException(404, "数据集不存在")
        path = self.root / "uploads" / "json" / f"{uid}.json"
        if path.resolve() != path:
            raise StorageError("数据集索引路径异常")
        return path

    def upload(self, name, raw, index):
        """输入原始文件和选表参数，输出已完成解析和持久化的数据集描述。"""
        if not name or len(name) > 255 or re.search(r'[\\/:*?"<>|\x00-\x1f]', name):
            raise HTTPException(422, "文件名无效，请仅提供文件名")
        fmt = Path(name).suffix[1:].lower()
        if fmt not in FORMATS:
            raise HTTPException(
                415, "仅支持 CSV、TSV、XLSX、XLS、JSON、JSONL 或 NDJSON"
            )
        if not raw:
            raise HTTPException(422, "上传文件为空")
        if len(raw) > MAX_BYTES:
            raise HTTPException(413, "单个文件不能超过 10 MiB")
        table = parse_table(raw, fmt, index)
        uid = "ds_" + uuid4().hex
        path = self.path(uid, fmt)
        info = dict(
            dataset_id=uid,
            filename=name,
            file_type=fmt,
            size_bytes=len(raw),
            status="ready",
            **self.describe(table),
        )
        digest = hashlib.sha256(raw).hexdigest()
        relative = path.relative_to(self.root).as_posix()
        created = False
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
            with path.open("xb") as f:
                created = True
                f.write(raw)
            if self.db:
                with self.db.transaction() as cur:
                    cur.execute(
                        """INSERT INTO governance_datasets
                    (dataset_id,filename,file_type,file_path,file_size,sha256,row_count,column_count,metadata)
                    VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s)""",
                        (
                            uid,
                            name,
                            fmt,
                            relative,
                            len(raw),
                            digest,
                            info["rows"],
                            info["columns"],
                            json.dumps(info, ensure_ascii=False),
                        ),
                    )
            else:
                # 独立测试或离线模式用小型元数据文件替代数据库。
                meta = self.metadata_path(uid)
                meta.parent.mkdir(parents=True, exist_ok=True)
                meta.write_text(
                    json.dumps([info, relative, digest], ensure_ascii=False), "utf8"
                )
        except Exception as exc:
            if created:
                path.unlink(missing_ok=True)
            raise StorageError("登记数据集失败") from exc
        return info

    def list_uploads(self):
        """输入上传索引，输出默认工作表摘要。原件的完整校验留给预览与提交。"""
        if self.db:
            with self.db.transaction() as cur:
                cur.execute(
                    """SELECT metadata,file_path FROM governance_datasets
                       ORDER BY created_at DESC, dataset_id DESC"""
                )
                records = [(json.loads(meta), relative) for meta, relative in cur]
        else:
            records = []
            for meta in sorted((self.root / "uploads/json").glob("ds_*.json")):
                if meta.resolve() == meta and re.fullmatch(
                    r"ds_[a-f0-9]{32}", meta.stem
                ):
                    info, relative, _ = json.loads(meta.read_text("utf8"))
                    records.append((info, relative))
        for info, relative in records:
            try:
                path = self.path(info["dataset_id"], info["file_type"])
                available = (
                    relative == path.relative_to(self.root).as_posix()
                    and path.is_file()
                    and path.stat().st_size == info["size_bytes"]
                )
            except (OSError, StorageError, HTTPException):
                available = False
            modes = ["diagnose"]
            if self.integrated:
                modes = upload_modes(measures(info["types"]), info["rows"])
            yield {
                "dataset_id": info["dataset_id"],
                "name": info["filename"],
                "file_type": info["file_type"],
                "rows": info["rows"],
                "columns": info["columns"],
                "sheet_index": info.get("sheet_index"),
                "available": available,
                "reason": "" if available else "上传原件缺失或索引异常",
                "modes": modes if available else [],
            }

    def read(self, uid, index=None):
        """输入数据集编号和可选工作表，输出校验后的原始表和当前工作表描述。"""
        meta = self.metadata_path(uid)
        if self.db:
            with self.db.transaction() as cur:
                cur.execute(
                    "SELECT metadata,file_path,sha256 FROM governance_datasets WHERE dataset_id=%s",
                    (uid,),
                )
                row = cur.fetchone()
            if not row:
                raise HTTPException(404, "数据集不存在")
            info, relative, digest = json.loads(row[0]), row[1], row[2]
        elif meta.is_file():
            info, relative, digest = json.loads(meta.read_text("utf8"))
        else:
            raise HTTPException(404, "数据集不存在")
        path = self.path(uid, info["file_type"])
        try:
            if (
                relative != path.relative_to(self.root).as_posix()
                or path.stat().st_size > MAX_BYTES
            ):
                raise StorageError("文件索引异常")
            raw = path.read_bytes()
        except OSError as exc:
            raise StorageError("原始文件不可读") from exc
        if len(raw) != info["size_bytes"] or hashlib.sha256(raw).hexdigest() != digest:
            raise StorageError("文件内容校验失败")
        table = parse_table(
            raw, info["file_type"], info["sheet_index"] if index is None else index
        )
        return table, info | self.describe(table)


def validate_selection(task, info, records):
    """输入已解析上传表及请求，输出空值，错误参数在调用模型前拒绝。"""
    if task.mode not in info["modes"]:
        raise HTTPException(422, "该工作表没有足够的有效数值列或记录")
    fields = task.params.get("numeric_columns", info["numeric_columns"])
    if not set(fields) <= set(info["numeric_columns"]):
        raise HTTPException(422, "选列必须来自当前工作表的 numeric_columns")
    if task.mode == "completion":
        if task.params.get("rank", 1) > min(len(records), len(fields)):
            raise HTTPException(422, "rank 超过所选矩阵的较小维度")
        if "missing_rate" not in task.params:
            indexes = [info["fields"].index(k) for k in fields]
            if not any(not row[i] for _, row in records for i in indexes):
                raise HTTPException(
                    422, "所选数值列无缺失。如需评测，请传 missing_rate 和 seed"
                )
    if label := task.params.get("label_column"):
        if label not in info["fields"]:
            raise HTTPException(422, "未找到 label_column")
        if not set(fields) - {label}:
            raise HTTPException(422, "排除标签后缺少可用数值列")
        i = info["fields"].index(label)
        if any(row[i] not in ("0", "1", "0.0", "1.0") for _, row in records):
            raise HTTPException(422, "真实标签列必须逐行完整且为 0 或 1")

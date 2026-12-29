"""按数据集编号登记和校验原始上传文件，生产环境只把索引写入 MySQL。"""

import hashlib
import json
import re
from pathlib import Path
from uuid import uuid4

from fastapi import HTTPException

from agent.artifacts import StorageError
from agent.mysql_store import MySQLStore
from agent.tabular import FORMATS, MAX_BYTES, parse_table


class Datasets:
    def __init__(self, store):
        """输入任务存储，输出共享文件根目录的数据集仓库。"""
        self.db = store if isinstance(store, MySQLStore) else None
        self.root = (store.files.root if self.db else store.root).resolve()

    def path(self, uid, fmt):
        """输入服务端编号和格式，输出由白名单生成的路径。"""
        if not re.fullmatch(r"ds_[a-f0-9]{32}", uid):
            raise HTTPException(404, "数据集不存在")
        if fmt not in FORMATS | {"json"}:
            raise StorageError("未知文件类型")
        path = self.root / "uploads" / fmt / f"{uid}.{fmt}"
        if path.resolve() != path:
            raise StorageError("数据集路径异常")
        return path

    def upload(self, name, raw, index):
        """输入原始文件和选表参数，输出已完成解析和持久化的数据集描述。"""
        if not name or len(name) > 255 or re.search(r'[\\/:*?"<>|\x00-\x1f]', name):
            raise HTTPException(422, "文件名无效，请仅提供文件名")
        fmt = Path(name).suffix[1:].lower()
        if fmt not in FORMATS:
            raise HTTPException(415, "仅支持 CSV、TSV、XLSX 或 XLS")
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
            modes=["diagnose"],
            **table.describe(),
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
                meta = self.path(uid, "json")
                meta.parent.mkdir(parents=True, exist_ok=True)
                meta.write_text(
                    json.dumps([info, relative, digest], ensure_ascii=False), "utf8"
                )
        except Exception as exc:
            if created:
                path.unlink(missing_ok=True)
            raise StorageError("登记数据集失败") from exc
        return info

    def read(self, uid, index=None):
        """输入数据集编号和可选工作表，输出校验后的原始表和当前工作表描述。"""
        meta = self.path(uid, "json")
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
        return table, info | table.describe()

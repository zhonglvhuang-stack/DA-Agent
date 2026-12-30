"""服务端文件只由任务编号、用途、版本和格式定位。不信任数据库里的自由路径。"""

import hashlib
import os
import re
from pathlib import Path
from uuid import uuid4

FORMATS = {
    "reports": {"md", "json", "xlsx"},
    "traces": {"json", "html"},
    "snapshots": {"json"},
}
NAMES = {"reports": "report", "traces": "runtime", "snapshots": "task"}


class StorageError(RuntimeError):
    """对外隐藏文件路径与数据库信息。"""


class Artifacts:
    def __init__(self):
        """输入环境变量，输出独立于当前工作目录的文件根目录。"""
        base = Path(__file__).resolve().parents[1]
        self.root = (base / (os.getenv("STORAGE_ROOT") or "storage")).resolve()

    def path(self, task, category, fmt, version):
        """输入受限标识，输出规范化文件路径，拒绝路径穿越、软链接和目录联接。"""
        if not all(
            re.fullmatch("[0-9a-f]{32}", s) for s in (task, version)
        ) or fmt not in FORMATS.get(category, ()):
            raise StorageError("文件标识错误")
        p = self.root / category / task / f"{NAMES[category]}-{version}.{fmt}"
        if p.resolve() != p:
            raise StorageError("文件位置异常")
        return p

    def verify(self, task, category, fmt, row):
        """输入元数据，输出已校验大小与 SHA-256 的本机文件路径。"""
        version, relative, size, digest = row
        path = self.path(task, category, fmt, version)
        if relative != path.relative_to(self.root).as_posix():
            raise StorageError("文件索引不匹配")
        try:
            with path.open("rb") as stream:
                if (
                    os.fstat(stream.fileno()).st_size != size
                    or hashlib.file_digest(stream, "sha256").hexdigest() != digest
                ):
                    raise StorageError("文件校验失败")
        except OSError as exc:
            raise StorageError("索引对应文件不可读") from exc
        return path

    def lookup(self, cur, task, category, fmt):
        """输入事务游标和文件标识，输出经校验的路径或未登记异常。"""
        cur.execute(
            """SELECT file_id,file_path,file_size,sha256 FROM governance_files
                       WHERE task_id=%s AND category=%s AND file_type=%s FOR SHARE""",
            (task, category, fmt),
        )
        row = cur.fetchone()
        if not row:
            raise FileNotFoundError
        return self.verify(task, category, fmt, row)

    def put(self, cur, task, category, fmt, text, retired, created=None):
        """输入事务、文件内容和旧版本回收队列，输出已落盘并登记的新版本。"""
        version = uuid4().hex
        path = self.path(task, category, fmt, version)
        data = text if isinstance(text, bytes) else text.encode("utf8")
        row = (
            version,
            path.relative_to(self.root).as_posix(),
            len(data),
            hashlib.sha256(data).hexdigest(),
        )
        if category != "reports":
            cur.execute(
                """SELECT file_id FROM governance_files
                         WHERE task_id=%s AND category=%s AND file_type=%s FOR UPDATE""",
                (task, category, fmt),
            )
            if old := cur.fetchone():
                retired.append(self.path(task, category, fmt, old[0]))
                cur.execute("DELETE FROM governance_files WHERE file_id=%s", old)
        tmp = path.with_suffix(".tmp")
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
            with tmp.open("xb") as stream:
                stream.write(data)
                stream.flush()
                os.fsync(stream.fileno())
            tmp.replace(path)
            self.verify(task, category, fmt, row)
        except OSError as exc:
            raise StorageError("文件落盘失败") from exc
        finally:
            tmp.unlink(missing_ok=True)
        cur.execute(
            """INSERT INTO governance_files
            (task_id,category,file_type,file_name,file_id,file_path,file_size,sha256,created_at)
            VALUES (%s,%s,%s,%s,%s,%s,%s,%s,COALESCE(%s,UTC_TIMESTAMP(6)))""",
            (task, category, fmt, f"{NAMES[category]}.{fmt}", *row, created),
        )
        return path

"""停写期间运行。先备份再转移，事务提交前逐文件和原值比较。"""

import argparse
import json
from datetime import UTC, datetime, timedelta
from pathlib import Path

from dotenv import load_dotenv

from agent.artifacts import FORMATS, StorageError
from agent.mysql_store import MySQLStore, summary
from agent.store import FINAL


def migrate(store):
    """输入已备份的旧库，输出转移文件数。仅清空已成功转移的旧正文。"""
    total = 0
    with store.transaction() as cur:
        cur.execute("SHOW TABLES")
        tables = {r[0] for r in cur.fetchall()}
        cur.execute(
            "SELECT task_id,snapshot,updated_at FROM governance_tasks FOR UPDATE"
        )
        pending = [
            row
            for row in cur.fetchall()
            if json.loads(row[1]).get("storage_version") != 2
        ]
        for task, raw, updated in pending:
            state = json.loads(raw)
            if state["task_id"] != task or state["status"] not in FINAL:
                raise ValueError("存在未结束或不匹配的任务，请先处理后重试")
            items = [("snapshots", "json", raw, updated)]
            old = []
            for table, cols, category, formats in [
                (
                    "governance_reports",
                    "json_text,markdown_text,created_at",
                    "reports",
                    ("json", "md"),
                ),
                (
                    "governance_traces",
                    "trace_json,html_text,updated_at",
                    "traces",
                    ("json", "html"),
                ),
            ]:
                if table not in tables:
                    continue
                cur.execute(
                    f"SELECT {cols} FROM {table} WHERE task_id=%s FOR UPDATE", (task,)
                )
                row = cur.fetchone()
                if row:
                    old.append(table)
                    for fmt, value in zip(formats, row[:2], strict=True):
                        if value is not None:
                            items.append((category, fmt, value, row[2]))
            for category, fmt, value, stamp in items:
                store.files.put(cur, task, category, fmt, value, [], stamp)
                actual = store.files.lookup(cur, task, category, fmt).read_bytes()
                if actual != value.encode("utf8"):
                    raise StorageError("迁移校验失败")
                total += 1
            cur.execute(
                "UPDATE governance_tasks SET snapshot=%s,updated_at=%s WHERE task_id=%s",
                (summary(state), updated, task),
            )
            for table in old:
                cur.execute(f"DELETE FROM {table} WHERE task_id=%s", (task,))
    return total


def audit(store, clean=False):
    """输入存储与离线清理选项，输出校验数量与孤立文件数量。只清理超过一天的已知版本文件。"""
    live = set()
    with store.transaction() as cur:
        cur.execute(
            "SELECT task_id,category,file_type,file_id,file_path,file_size,sha256 FROM governance_files"
        )
        for task, cat, fmt, *row in cur.fetchall():
            live.add(store.files.verify(task, cat, fmt, row))
        cur.execute("SELECT task_id FROM governance_tasks")
        for (task,) in cur.fetchall():
            if not any(
                p.parent.name == task and p.parent.parent.name == "snapshots"
                for p in live
            ):
                raise StorageError("缺少任务快照")
    orphans = 0
    limit = (datetime.now(UTC) - timedelta(days=1)).timestamp()
    for cat, formats in FORMATS.items():
        for p in (store.files.root / cat).glob("*/*"):
            if p in live or not p.is_file() or p.suffix[1:] not in formats | {"tmp"}:
                continue
            version = p.stem.split("-")[-1]
            fmt = "json" if p.suffix == ".tmp" else p.suffix[1:]
            if p != store.files.path(p.parent.name, cat, fmt, version).with_suffix(
                p.suffix
            ):
                continue
            orphans += 1
            if clean and p.stat().st_mtime < limit:
                p.unlink()
    return len(live), orphans


if __name__ == "__main__":
    load_dotenv(Path(__file__).with_name(".env"))
    parser = argparse.ArgumentParser()
    parser.add_argument("action", choices=["migrate", "audit", "clean"])
    args = parser.parse_args()
    store = MySQLStore()
    if args.action == "migrate":
        store.initialize()
        print("迁移文件数量", migrate(store))
    print("有效文件、清理前孤立文件数量", audit(store, args.action == "clean"))

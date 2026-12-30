"""初始化业务库，按需导入旧版 outputs 快照。"""

import argparse
import json
import os
import re
import secrets
from pathlib import Path

from cryptography.fernet import Fernet
from dotenv import load_dotenv, set_key

from agent.mysql_store import MySQLStore, StorageError
from agent.store import FINAL, FileStore

ROOT = Path(__file__).resolve().parent


def import_records(store, directory):
    """输入：目标存储、旧任务根目录。输出：新导入的任务数，重复编号及未完成记录跳过。"""
    source = FileStore(directory)
    count = 0
    for path in sorted(directory.glob("*/task.json")):
        task_id = path.parent.name
        if not re.fullmatch(r"[0-9a-f]{32}", task_id):
            continue
        snapshot = source.read_record(task_id)
        if snapshot["task_id"] != task_id or snapshot["status"] not in FINAL:
            continue
        log = path.with_name("events.jsonl")
        events = [
            json.loads(line)
            for line in log.read_text(encoding="utf-8").splitlines()
            if line.strip()
        ]
        if any(event["task_id"] != task_id for event in events):
            raise ValueError(f"日志任务编号不一致，未导入 {task_id}")
        reports = None
        if snapshot["status"] in ("succeeded", "needs_review"):
            reports = {fmt: source.read_report(task_id, fmt) for fmt in ("json", "md")}
            if snapshot.get("excel_url") and snapshot["status"] == "succeeded":
                reports["xlsx"] = path.with_name("report.xlsx").read_bytes()
        trace = {}
        if store.trace_enabled:
            for fmt in ("json", "html"):
                runtime = path.with_name(f"runtime.{fmt}")
                if runtime.is_file():
                    trace[fmt] = runtime.read_bytes().decode("utf8")
        count += store.write(snapshot, events, reports, importing=True, trace=trace)
    return count


def init_secrets():
    """输入：本机环境和 .env。输出：无，只为缺失的管理令牌和加密密钥生成随机值。"""
    for name, generate in (
        ("MODEL_ENCRYPTION_KEY", Fernet.generate_key),
        ("MODEL_ADMIN_TOKEN", secrets.token_urlsafe),
    ):
        if not os.getenv(name):
            value = generate()
            set_key(
                str(ROOT / ".env"),
                name,
                value.decode() if isinstance(value, bytes) else value,
                quote_mode="never",
            )
            print("已生成", name)


def main():
    """输入：.env 及可选 --import-outputs 参数。输出：初始化和导入状态。"""
    parser = argparse.ArgumentParser(description="初始化 MySQL 任务表与模型配置表")
    parser.add_argument(
        "--import-outputs", action="store_true", help="显式导入 outputs 中已结束的任务"
    )
    parser.add_argument(
        "--init-secrets", action="store_true", help="首次部署时生成管理密钥"
    )
    args = parser.parse_args()
    load_dotenv(ROOT / ".env")
    if args.init_secrets:
        init_secrets()
    store = MySQLStore()
    try:
        store.initialize()
        print("数据库准备完成", store.database)
        if args.import_outputs:
            print("新增历史任务", import_records(store, ROOT / "outputs"))
    except StorageError as exc:
        raise SystemExit(str(exc)) from None


if __name__ == "__main__":
    main()

"""Local inspection only. Never overwrite existing output or contact the backend."""
import argparse
import json
from pathlib import Path

from .render import render_report


def main():
    parser = argparse.ArgumentParser(description="将已授权的任务 JSON 快照渲染到新目录")
    parser.add_argument("snapshot", type=Path)
    parser.add_argument("destination", type=Path)
    args = parser.parse_args()
    try:
        record = json.loads(args.snapshot.read_text(encoding="utf-8-sig"))
        if not isinstance(record, dict):
            raise ValueError("需要任务快照对象")
        reports = render_report(record)
        args.destination.mkdir(parents=True, exist_ok=False)
        for key, content in reports.items():
            with (args.destination / f"report.{key}").open("x", encoding="utf-8", newline="\n") as output:
                output.write(content)
    except FileExistsError:
        parser.error("输出目录已存在，请指定新目录。")
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        parser.error("生成失败，请核对任务快照、验证结论及输出位置。")


if __name__ == "__main__":
    main()

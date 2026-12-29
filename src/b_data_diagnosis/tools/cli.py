# -*- coding: utf-8 -*-
"""B 岗命令行：对任意 CSV/JSON 跑「加载 → 画像 → 规则诊断」，输出 JSON。

用法（在 data-governance-agent 目录下）：
    python -m tools.cli diagnose tests/fixtures/demo_quality_issues.csv
    python -m tools.cli diagnose tests/fixtures/demo_quality_issues.csv --out reports/
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from .loader import LoadError, load_table
from .profiler import profile_dataframe
from .rule_checks import run_rule_checks, summarize_issues


def cmd_diagnose(args: argparse.Namespace) -> int:
    path = Path(args.path)
    try:
        df, meta = load_table(path)
    except LoadError as exc:
        print(json.dumps({"status": "failed", "error": exc.to_dict()},
                         ensure_ascii=False, indent=2))
        return 1

    profile = profile_dataframe(df, meta["file"], case_id=args.case_id)
    profile.update({"size_bytes": meta["size_bytes"], "sha256": meta["sha256"],
                    "format": meta["format"], "encoding": meta["encoding"]})
    issues = run_rule_checks(df, profile)
    summary = summarize_issues(issues)

    out_dir = Path(args.out) if args.out else Path(__file__).resolve().parents[1] / "reports"
    out_dir.mkdir(parents=True, exist_ok=True)
    stem = path.stem
    p_profile = out_dir / f"{stem}_profile.json"
    p_issues = out_dir / f"{stem}_issues.json"
    p_profile.write_text(json.dumps(profile, ensure_ascii=False, indent=2), encoding="utf-8")
    p_issues.write_text(json.dumps({"file": meta["file"], "issues": issues,
                                    "summary": summary}, ensure_ascii=False, indent=2),
                        encoding="utf-8")
    print(f"[profile] {p_profile}")
    print(f"[issues ] {p_issues}")
    print(json.dumps({"file": meta["file"], "rows": meta["row_count"],
                      "columns": meta["column_count"], "summary": summary},
                     ensure_ascii=False, indent=2))
    return 0


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="tools.cli", description="B 岗数据诊断命令行")
    sub = ap.add_subparsers(dest="cmd", required=True)
    d = sub.add_parser("diagnose", help="加载文件 -> 数据画像 -> 四类规则检查")
    d.add_argument("path", help="CSV 或 JSON 文件路径")
    d.add_argument("--out", default=None, help="输出目录（默认 reports/）")
    d.add_argument("--case-id", default=None, help="可选：DCA-Bench 案例编号")
    d.set_defaults(func=cmd_diagnose)
    args = ap.parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())

# -*- coding: utf-8 -*-
"""按官方 pipeline/get_input.py 的逻辑，为指定的 case_id 生成 4 档 hint 输入。

用法（在 data-governance-agent 目录）：
    python scripts/prepare_baseline_inputs.py <case_id> [<case_id> ...]

输出：dca-bench/benchmark/platforms/<Scenario>/input/<case_id>/input_with_hint_{-1,0,1,2}.txt
（官方 get_input() 的 hint index 就是 -1,0,1,2）
"""
from __future__ import annotations

import os
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
DCA = HERE.parent / "dca-bench"
if not DCA.exists() and len(HERE.parents) >= 3 and (HERE.parents[2] / "dca-bench").exists():
    # DA-Agent 仓库布局：dca-bench 克隆在仓库根目录
    DCA = HERE.parents[2] / "dca-bench"
os.chdir(DCA)
sys.path.insert(0, str(DCA))

from benchmark.api import BenchmarkManager  # noqa: E402


def main(ids: list[str]) -> int:
    m = BenchmarkManager()
    tpl = open("prompts/response_placeholder_wo_docs.txt", encoding="utf-8").read()
    for cid in ids:
        scenario = m.get_issue_scenario(cid)
        hints, dataset_files, _ = m.get_test_case_info(cid, dest_dir="files", use_doc=False)
        print(cid, scenario, "hints:", len(hints), "files:", dataset_files)
        for k, hint in enumerate(hints):
            i = k - 1
            prompt = tpl.replace("<HINT>", str(hint)).replace("<UPLOAD_DATASET>", str(dataset_files))
            # 官方 write_input() 用系统默认编码(本机 GBK)写，run_inference 用 utf-8 读会炸；
            # 这里直接按 utf-8 写（内容一致）。
            p = Path("benchmark", "platforms", scenario, "input", cid) / f"input_with_hint_{i}.txt"
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_text(prompt, encoding="utf-8")
            print("  wrote hint_level", i, "len", len(prompt))
        in_dir = Path("benchmark", "platforms", scenario, "input", cid)
        print("  ->", [p.name for p in sorted(in_dir.glob("*.txt"))])
    return 0


if __name__ == "__main__":
    if len(sys.argv) < 2:
        raise SystemExit("usage: python scripts/prepare_baseline_inputs.py <case_id> ...")
    raise SystemExit(main(sys.argv[1:]))

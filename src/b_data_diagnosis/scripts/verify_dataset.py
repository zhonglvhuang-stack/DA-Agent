# -*- coding: utf-8 -*-
"""按 manifest_117_files.csv 校验已下载的 DCA-Bench 数据（存在性 / 大小 / sha256）。

用法（在 DA-Agent 仓库根目录）：
    python src/b_data_diagnosis/scripts/verify_dataset.py
    python src/b_data_diagnosis/scripts/verify_dataset.py --data-dir <platforms 目录>

通过时应输出：  OK 258/258
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
MANIFEST = ROOT / "src" / "b_data_diagnosis" / "manifest_117_files.csv"
DEFAULT_DEST = ROOT / "dca-bench" / "benchmark" / "platforms"


def sha256(p: Path) -> str:
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for c in iter(lambda: f.read(1 << 20), b""):
            h.update(c)
    return h.hexdigest()


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--data-dir", default=str(DEFAULT_DEST),
                    help="dca-bench/benchmark/platforms 目录")
    args = ap.parse_args()
    dest = Path(args.data_dir)
    rows = list(csv.DictReader(open(MANIFEST, encoding="utf-8-sig")))
    missing, bad, ok = [], [], 0
    for r in rows:
        p = dest / r["path"]
        if not p.exists():
            missing.append(r["path"]); continue
        if p.stat().st_size != int(r["bytes"]):
            bad.append((r["path"], "size")); continue
        if sha256(p) != r["sha256"]:
            bad.append((r["path"], "sha256")); continue
        ok += 1
    print(f"OK {ok}/{len(rows)} | missing {len(missing)} | mismatch {len(bad)}")
    for x in missing[:10]:
        print("  missing:", x)
    for x in bad[:10]:
        print("  mismatch:", x)
    return 0 if ok == len(rows) else 1


if __name__ == "__main__":
    sys.exit(main())

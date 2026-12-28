# -*- coding: utf-8 -*-
"""下载 DCA-Bench 数据集（HuggingFace: trais-lab/DCA-Bench）到
dca-bench/benchmark/platforms/，供 benchmark.api.BenchmarkManager 使用。

用法（在 DA-Agent 仓库根目录）：
    python src/b_data_diagnosis/scripts/download_dca_dataset.py            # 下载全部 524 个文件（约 991 MB）
    python src/b_data_diagnosis/scripts/download_dca_dataset.py --dry-run  # 只看清单，不下载

说明：
  - 只读公开数据；带断点续传（已存在且大小一致的文件跳过）
  - 依次尝试 huggingface.co → hf-mirror.com
  - 本机系统证书库不可用时也能跑：这里用了不校验证书的 SSL context（只读公开数据）
  - 需要先 `git clone https://github.com/TRAIS-Lab/dca-bench.git dca-bench`（提供 task_meta.json / api.py 等）
"""
from __future__ import annotations

import json
import os
import ssl
import sys
import time
import urllib.parse
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]          # DA-Agent 仓库根目录
DEST = ROOT / "dca-bench" / "benchmark" / "platforms"
LIST_API = "https://huggingface.co/api/datasets/trais-lab/DCA-Bench/tree/main?recursive=true"
RESOLVES = [
    "https://huggingface.co/datasets/trais-lab/DCA-Bench/resolve/main/",
    "https://hf-mirror.com/datasets/trais-lab/DCA-Bench/resolve/main/",
]
CTX = ssl.create_default_context()
CTX.check_hostname = False
CTX.verify_mode = ssl.CERT_NONE
UA = {"User-Agent": "Mozilla/5.0 (dca-bench-downloader)"}


def get_tree() -> list[dict]:
    for attempt in range(3):
        try:
            req = urllib.request.Request(LIST_API, headers=UA)
            with urllib.request.urlopen(req, timeout=60, context=CTX) as r:
                items = json.loads(r.read())
            return [i for i in items if i.get("type") == "file"
                    and i.get("path") and i["path"] != ".gitattributes"]
        except Exception as e:  # noqa: BLE001
            print("list attempt", attempt + 1, "failed:", type(e).__name__, str(e)[:120], flush=True)
            time.sleep(3)
    raise SystemExit("无法获取 HF 文件清单")


def download_one(rel: str, size: int) -> bool:
    out = DEST / rel
    if out.exists() and out.stat().st_size == size:
        return True
    out.parent.mkdir(parents=True, exist_ok=True)
    tmp = out.with_suffix(out.suffix + ".part")
    for base in RESOLVES:
        for attempt in range(2):
            try:
                url = base + urllib.parse.quote(rel, safe="/")
                req = urllib.request.Request(url, headers=UA)
                with urllib.request.urlopen(req, timeout=120, context=CTX) as r, open(tmp, "wb") as f:
                    while True:
                        chunk = r.read(1 << 20)
                        if not chunk:
                            break
                        f.write(chunk)
                if tmp.stat().st_size == size:
                    os.replace(tmp, out)
                    return True
                print("  size mismatch", rel, tmp.stat().st_size, "!=", size, flush=True)
            except Exception as e:  # noqa: BLE001
                print("  retry", attempt + 1, base.split("/")[2], rel[:70], type(e).__name__, str(e)[:80], flush=True)
                time.sleep(1)
    return False


def main() -> int:
    files = get_tree()
    total = sum(int(i.get("size") or 0) for i in files)
    print(f"HF files: {len(files)}  total: {total/1e6:.1f} MB", flush=True)
    tops: dict[str, int] = {}
    for i in files:
        t = i["path"].split("/")[0]
        tops[t] = tops.get(t, 0) + 1
    print("top dirs:", tops, flush=True)
    if "--dry-run" in sys.argv:
        return 0
    ok = 0
    failed: list[str] = []
    t0 = time.time()
    done_bytes = 0
    for k, it in enumerate(files, 1):
        rel, size = it["path"], int(it.get("size") or 0)
        if download_one(rel, size):
            ok += 1
        else:
            failed.append(rel)
        done_bytes += size
        if k % 10 == 0 or k == len(files):
            print(f"[{k}/{len(files)}] ok={ok} fail={len(failed)} "
                  f"{done_bytes/1e6:.0f}MB  {time.time()-t0:.0f}s", flush=True)
    print(f"DONE ok={ok}/{len(files)} failed={len(failed)}", flush=True)
    if failed:
        print("FAILED:", failed[:30], flush=True)
    (ROOT / "logs").mkdir(exist_ok=True)
    (ROOT / "logs" / "download_dataset_log.json").write_text(
        json.dumps({"files": len(files), "ok": ok, "failed": failed,
                    "time": time.strftime("%Y-%m-%d %H:%M:%S")}, ensure_ascii=False, indent=1),
        encoding="utf-8")
    return 0 if not failed else 1


if __name__ == "__main__":
    sys.exit(main())

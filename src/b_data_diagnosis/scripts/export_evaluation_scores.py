# -*- coding: utf-8 -*-
"""把官方 Evaluator 的逐条 result.json + 投票原始响应导出成便于查看的具体分数表。

产出（默认写到 evaluation 目录）：
  - scores_by_case_hint.csv : 468 行（117 case × 4 hint），每条最终 decision 与 token/耗时
  - scores_by_case_wide.csv : 117 行（每 case 一行，4 档 hint 的结果并排）
  - raw_vote_scores.csv    : 996 行（每次 judge 投票一行；m1/m2/m3/加权分仅高置信解析）
  - raw_scores.json        : 机器可读的 units + votes 明细
  - scores_README.md       : 口径与解析覆盖率说明
官方原始响应 txt 不做修改；解析列只是方便阅读，原文才是权威。
"""
from __future__ import annotations

import argparse
import csv
import json
import re
from collections import Counter
from pathlib import Path
from typing import Any

CODE_ROOT = Path(__file__).resolve().parents[1]
DCA_DIR = CODE_ROOT / "dca-bench"
if not DCA_DIR.exists() and len(CODE_ROOT.parents) >= 2 and (CODE_ROOT.parents[1] / "dca-bench").exists():
    DCA_DIR = CODE_ROOT.parents[1] / "dca-bench"

DEFAULT_EVAL_REL = Path("eval=deepseek-v4-pro/test=deepseek-flash/b-full117-eval")
PLATFORM_ORDER = ["BigBench", "FiveThirtyEight", "GLI", "HuggingFace", "Kaggle"]
WEIGHTS = {"1": 0.8, "2": 0.15, "3": 0.05}

DEC_RE = re.compile(
    r"\b(?:\*\*decision\*\*:\s*|decision:\s*)?"
    r"(\*\*(success|partially|partial|failed|fail)\*\*|(success|partially|partial|failed|fail))\b", re.I)

PAT_DIRECT = re.compile(r"(?i)^\s*(?:[-*•]|\d+[.)])?\s*m([123])\b[^:=\n]{0,100}?[:=]\s*(\d+(?:\.\d+)?)")
PAT_DASH = re.compile(r"(?i)^\s*(?:[-*•]|\d+[.)])?\s*m([123])\b[^—–\n]{0,100}?[—–]\s*(\d+(?:\.\d+)?)")
PAT_RATE = re.compile(r"(?i)^\s*(?:[-*•]|\d+[.)])?\s*m([123])\b[^\n]{0,180}?\brat(?:e|ing)\b[^0-9\n]{0,15}(\d+(?:\.\d+)?)")


def _now() -> str:
    import datetime
    return datetime.datetime.now().astimezone().isoformat(timespec="seconds")


def _find_eval_dir(arg: str | None) -> Path:
    if arg:
        return Path(arg)
    candidates = [
        CODE_ROOT / "results/evaluation" / DEFAULT_EVAL_REL,
        DCA_DIR / "pipeline/eval_log" / DEFAULT_EVAL_REL,
    ]
    for c in candidates:
        if c.exists():
            return c
    raise SystemExit("evaluation dir not found; use --eval-dir")


def _load_titles() -> dict[str, str]:
    titles: dict[str, str] = {}
    meta_path = DCA_DIR / "benchmark/task_meta.json"
    if meta_path.exists():
        for t in json.loads(meta_path.read_text(encoding="utf-8"))["tasks"]:
            titles[t["id"]] = t.get("title", "")
        return titles
    manifest = CODE_ROOT / "manifest_117_cases.csv"
    if manifest.exists():
        with open(manifest, encoding="utf-8-sig", newline="") as f:
            for r in csv.DictReader(f):
                titles[r.get("case_id", "")] = r.get("title", "")
    return titles


def _decision_from_text(text: str) -> str | None:
    matches = DEC_RE.findall(text.lower())
    if not matches:
        return None
    last = matches[-1]
    d = ""
    for x in last:
        if x:
            d = x.strip("*").lower()
            break
    if "partial" in d:
        return "partially"
    if "success" in d:
        return "success"
    if "fail" in d:
        return "failed"
    return None


def _parse_metrics(text: str) -> dict[str, float]:
    """高置信解析每条投票的 m1/m2/m3；支持 '1.0 × 0.8 = 0.8' 这种 rating×weight 写法。"""
    ms: dict[str, float] = {}
    for raw in text.splitlines():
        line = raw.replace("`", "").replace("*", "")
        for pat in (PAT_DIRECT, PAT_DASH, PAT_RATE):
            m = pat.search(line)
            if not m:
                continue
            idx = m.group(1)
            a = float(m.group(2))
            if not (0 <= a <= 1):
                break
            value = a
            rest = line[m.end():]
            mm = re.match(r"\s*[×xX*]\s*(?:weight\s*)?(\d+(?:\.\d+)?)", rest)
            if mm:
                b = float(mm.group(1))
                # "0.8 × 1.0 = 0.8" 是 weight×rating，实际 rating 是第二个数
                if abs(a - WEIGHTS[idx]) < 1e-9:
                    value = b
            if not (0 <= value <= 1):
                break
            if idx not in ms:  # 保留首次出现的评分行，忽略后面的加权合计行
                ms[idx] = value
            break
    return ms


def _bucket(score: float) -> str:
    if score >= 0.85:
        return "success"
    if score >= 0.45:
        return "partially"
    return "failed"


def _vote_key(name: str) -> tuple[int, int]:
    if name.startswith("first-round"):
        return (0, int(re.search(r"res(\d+)", name).group(1)))
    if name.startswith("second-round"):
        return (1, int(re.search(r"res(\d+)", name).group(1)))
    m = re.match(r"additional-(\d+)", name)
    return (2, int(m.group(1)) if m else 99)


def _vote_round(name: str) -> str:
    if name.startswith("first-round"):
        return "first"
    if name.startswith("second-round"):
        return "second"
    return "additional"


def _write_csv(path: Path, rows: list[dict[str, Any]], fields: list[str]) -> None:
    with open(path, "w", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, fieldnames=fields, extrasaction="ignore")
        w.writeheader()
        w.writerows(rows)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--eval-dir", default=None)
    ap.add_argument("--out-dir", default=None, help="默认写回 eval 目录")
    args = ap.parse_args(argv)
    eval_dir = _find_eval_dir(args.eval_dir)
    out_dir = Path(args.out_dir) if args.out_dir else eval_dir
    out_dir.mkdir(parents=True, exist_ok=True)
    titles = _load_titles()

    units: list[dict[str, Any]] = []
    def _unit_sort_key(p: Path):
        platform = p.parents[2].name
        return (PLATFORM_ORDER.index(platform) if platform in PLATFORM_ORDER else 9,
                p.parents[1].name, p.parent.name)

    for rp in sorted(eval_dir.rglob("result.json"), key=_unit_sort_key):
        r = json.loads(rp.read_text(encoding="utf-8"))
        platform, case_id = rp.parents[2].name, rp.parents[1].name
        hint = int(r["hint_level"])
        usage = r.get("usage", [])
        pt = sum(int(u.get("prompt_tokens") or 0) for u in usage)
        ct = sum(int(u.get("completion_tokens") or 0) for u in usage)
        rt = sum(int(u.get("reasoning_tokens") or 0) for u in usage)
        tt = sum(int(u.get("total_tokens") or 0) for u in usage)
        votes = []
        for vp in sorted((rp.parent).glob("*.txt"), key=lambda p: _vote_key(p.name)):
            if not vp.name.startswith(("first-round_res", "second-round_res", "additional-")):
                continue
            text = vp.read_text(encoding="utf-8", errors="replace")
            ms = _parse_metrics(text)
            decision = _decision_from_text(text)
            weighted = None
            status = "not_parsed"
            bucket = ""
            if len(ms) == 3:
                weighted_raw = 0.8 * ms["1"] + 0.15 * ms["2"] + 5e-2 * ms["3"]
                bucket = _bucket(weighted_raw)
                weighted = round(weighted_raw, 6)
                status = "complete_consistent" if bucket == decision else "complete_inconsistent"
            elif ms:
                status = "partial"
            votes.append({
                "vote_file": vp.name,
                "vote_round": _vote_round(vp.name),
                "judge_decision": decision or "",
                "m1": ms.get("1", ""),
                "m2": ms.get("2", ""),
                "m3": ms.get("3", ""),
                "weighted_score": weighted if weighted is not None else "",
                "score_bucket_from_metrics": bucket,
                "metrics_parse_status": status,
                "response_path": vp.relative_to(eval_dir).as_posix(),
                "response_text": text,
            })
        units.append({
            "platform": platform,
            "case_id": case_id,
            "case_title": titles.get(case_id, ""),
            "hint_level": hint,
            "final_decision": r["decision"],
            "judge_model": r.get("judge_model", ""),
            "judge_api_calls": len(usage),
            "votes_cast": len(votes),
            "elapsed_s": r.get("elapsed_s", ""),
            "prompt_tokens": pt,
            "completion_tokens": ct,
            "reasoning_tokens": rt,
            "total_tokens": tt,
            "completed_at": r.get("completed_at", ""),
            "result_path": rp.relative_to(eval_dir).as_posix(),
            "prompt_path": (rp.parent / "prompt.txt").relative_to(eval_dir).as_posix(),
            "votes": votes,
        })

    # 1) unit-level detail
    unit_rows = []
    vote_rows = []
    for u in units:
        first = [v for v in u["votes"] if v["vote_round"] == "first"]
        second = [v for v in u["votes"] if v["vote_round"] == "second"]
        extra = [v for v in u["votes"] if v["vote_round"] == "additional"]
        unit_rows.append({
            **{k: u[k] for k in ("platform", "case_id", "case_title", "hint_level",
                                 "final_decision", "judge_model", "judge_api_calls",
                                 "votes_cast", "elapsed_s", "prompt_tokens",
                                 "completion_tokens", "reasoning_tokens", "total_tokens",
                                 "completed_at")},
            "first_round_vote1": first[0]["judge_decision"] if len(first) > 0 else "",
            "first_round_vote2": first[1]["judge_decision"] if len(first) > 1 else "",
            "second_round_votes": ";".join(v["judge_decision"] for v in second),
            "additional_votes": ";".join(v["judge_decision"] for v in extra),
            "m1_votes": ";".join(str(v["m1"]) for v in u["votes"]),
            "m2_votes": ";".join(str(v["m2"]) for v in u["votes"]),
            "m3_votes": ";".join(str(v["m3"]) for v in u["votes"]),
            "weighted_votes": ";".join(str(v["weighted_score"]) for v in u["votes"]),
            "result_path": u["result_path"],
            "prompt_path": u["prompt_path"],
            "vote_files": ";".join(v["vote_file"] for v in u["votes"]),
        })
    for u in units:
        for v in u["votes"]:
            vote_rows.append({
                "platform": u["platform"],
                "case_id": u["case_id"],
                "case_title": u["case_title"],
                "hint_level": u["hint_level"],
                "final_decision": u["final_decision"],
                "vote_file": v["vote_file"],
                "vote_round": v["vote_round"],
                "judge_decision": v["judge_decision"],
                "m1": v["m1"],
                "m2": v["m2"],
                "m3": v["m3"],
                "weighted_score": v["weighted_score"],
                "score_bucket_from_metrics": v["score_bucket_from_metrics"],
                "metrics_parse_status": v["metrics_parse_status"],
                "response_path": v["response_path"],
            })

    unit_fields = ["platform", "case_id", "case_title", "hint_level", "final_decision",
                   "judge_model", "judge_api_calls", "votes_cast", "elapsed_s",
                   "prompt_tokens", "completion_tokens", "reasoning_tokens", "total_tokens",
                   "completed_at", "first_round_vote1", "first_round_vote2",
                   "second_round_votes", "additional_votes", "m1_votes", "m2_votes",
                   "m3_votes", "weighted_votes", "result_path", "prompt_path", "vote_files"]
    _write_csv(out_dir / "scores_by_case_hint.csv", unit_rows, unit_fields)

    vote_fields = ["platform", "case_id", "case_title", "hint_level", "final_decision",
                   "vote_file", "vote_round", "judge_decision", "m1", "m2", "m3",
                   "weighted_score", "score_bucket_from_metrics", "metrics_parse_status",
                   "response_path"]
    _write_csv(out_dir / "raw_vote_scores.csv", vote_rows, vote_fields)

    # 2) wide case table
    wide: dict[tuple[str, str], dict[str, Any]] = {}
    for u in units:
        key = (u["platform"], u["case_id"])
        row = wide.setdefault(key, {"platform": u["platform"], "case_id": u["case_id"],
                                    "case_title": u["case_title"]})
        row[f"hint_{u['hint_level']}"] = u["final_decision"]
    wide_rows = sorted(wide.values(), key=lambda r: (PLATFORM_ORDER.index(r["platform"]) if r["platform"] in PLATFORM_ORDER else 9, r["case_id"]))
    _write_csv(out_dir / "scores_by_case_wide.csv", wide_rows,
               ["platform", "case_id", "case_title", "hint_-1", "hint_0", "hint_1", "hint_2"])

    # 3) JSON detail (without giant response_text? include path + parsed; raw text already in txt)
    json_units = []
    for u in units:
        json_units.append({
            **{k: v for k, v in u.items() if k != "votes"},
            "votes": [{k: v for k, v in vote.items() if k != "response_text"} for vote in u["votes"]],
        })
    summary_counts = {
        "units": len(units),
        "votes": len(vote_rows),
        "judge_api_calls": sum(u["judge_api_calls"] for u in units),
        "final_decision_counts": dict(Counter(u["final_decision"] for u in units)),
        "metric_parse_status": dict(Counter(v["metrics_parse_status"] for v in vote_rows)),
        "metrics_parsed_complete_consistent": sum(1 for v in vote_rows if v["metrics_parse_status"] == "complete_consistent"),
        "metrics_parsed_complete_inconsistent": sum(1 for v in vote_rows if v["metrics_parse_status"] == "complete_inconsistent"),
    }
    (out_dir / "raw_scores.json").write_text(
        json.dumps({"generated_at": _now(), "eval_dir": DEFAULT_EVAL_REL.as_posix(),
                    "source_note": "官方原始响应 txt 为准；解析列为辅助信息，解析不出时留空",
                    "counts": summary_counts, "units": json_units},
                   ensure_ascii=False, indent=2), encoding="utf-8")

    # 4) README
    md = [
        "# 评分具体分数文件说明",
        "",
        f"- 生成时间：{_now()}",
        f"- 原始 evaluator 目录：`{DEFAULT_EVAL_REL.as_posix()}`（相对 results/evaluation 或 dca-bench/pipeline/eval_log）",
        "- `scores_by_case_hint.csv`：468 行（117 case × 4 hint），每行最终 `final_decision`、各轮投票、judge API 调用数、耗时、token、原始 prompt/结果路径。",
        "- `scores_by_case_wide.csv`：117 行，每 case 一行，`hint_-1/hint_0/hint_1/hint_2` 四档结果并排。",
        "- `raw_vote_scores.csv`：996 次 judge 投票原始响应逐条汇总；`m1/m2/m3/weighted_score` 是从响应文本**辅助解析**的数值，解析不出留空。",
        "- `raw_scores.json`：同样信息的机器可读版本（含每条 vote 的原始 txt 路径）。",
        "- **权威来源**：`<eval_dir>/<Scenario>/<case_id>/hint_level_<h>/first-round_res*.txt`、`second-round_res*.txt`、`additional-*_res*.txt` 的 judge 原文，以及 `result.json` 的最终 decision。解析列不覆盖原文。",
        "",
        "## 统计口径",
        "",
        "- 最终 decision：success / partially / failed，来自官方 Evaluator 多数投票，见每条 `result.json` 与 `res.json`。",
        "- 指标权重（官方 prompt）：m1 证据 0.8、m2 分析 0.15、m3 相关性 0.05；<0.45 failed，[0.45,0.85) partially，≥0.85 success。",
        "- `judge_api_calls` 是实际 API 调用数（含 judge 返回空 content 的失败重试）；`votes_cast` 是成功落盘的投票响应文件数。",
        "",
        "## 本次解析覆盖",
        "",
        f"- 成功落盘投票响应：{summary_counts['votes']} 条；judge API 调用：{summary_counts['judge_api_calls']} 次（差值为空响应重试）。",
        f"- 三指标完整解析且与投票 decision 一致：{summary_counts['metrics_parsed_complete_consistent']} 条；不一致：{summary_counts['metrics_parsed_complete_inconsistent']} 条。",
        f"- 解析状态分布：{summary_counts['metric_parse_status']}。",
        "- 其余投票为自由文本评分（如只写“Full score”或未给数字），原始 txt 保留可读；辅助表不臆造数值。",
    ]
    (out_dir / "scores_README.md").write_text("\n".join(md) + "\n", encoding="utf-8")
    print(json.dumps(summary_counts, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

# -*- coding: utf-8 -*-
"""用官方 DCA-Bench Evaluator 给 b-full117 的 468 份基线输出评分。

严格复用官方：
  - prompts/evaluate_with_metrics.txt 评分 prompt + metrics（不改）
  - benchmark.api.Evaluator / pipeline.evaluator.openai_evaluator.OpenAIEvaluator
  - Evaluator.evaluate(first_round_voters=2)：首轮 2 票；分歧则第二轮 2 票；
    仍平票则每轮加 1 票直到出现多数
  - 每条测试输出的 prompt 截断规则 usr_msg = prompt[:128000]
  - 结果目录结构 pipeline/eval_log/eval=<judge>/test=<test_model>/<stamp>/<scenario>/<id>/hint_level_<h>/
    （含 prompt.txt、first-round_res*.txt、second-round_res*.txt、additional-*_res*.txt）
本脚本只做并发调度、断点续跑、res.json 汇总与 token 统计；不修改评分语义。
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import time
import traceback
from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

CODE_ROOT = Path(__file__).resolve().parents[1]
DCA_DIR = CODE_ROOT / "dca-bench"
if not DCA_DIR.exists() and len(CODE_ROOT.parents) >= 2 and (CODE_ROOT.parents[1] / "dca-bench").exists():
    DCA_DIR = CODE_ROOT.parents[1] / "dca-bench"

ALLOWED = {"success", "partially", "failed"}
CFG: dict[str, Any] = {}
EV = None


def _now() -> str:
    return datetime.now(timezone.utc).astimezone().isoformat(timespec="seconds")


def _atomic_write_json(path: Path, obj: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(obj, ensure_ascii=False, indent=2), encoding="utf-8")
    os.replace(tmp, path)


def _eval_root(cfg: dict[str, Any]) -> Path:
    return (DCA_DIR / "pipeline" / "eval_log" / f"eval={cfg['eval_model_id']}"
            / f"test={cfg['test_model_id']}" / cfg["stamp"])


def _unit_dir(cfg: dict[str, Any], scenario: str, case_id: str, hint: int) -> Path:
    return _eval_root(cfg) / scenario / case_id / f"hint_level_{hint}"


def _result_path(cfg: dict[str, Any], scenario: str, case_id: str, hint: int) -> Path:
    return _unit_dir(cfg, scenario, case_id, hint) / "result.json"


def _read_result(path: Path) -> dict[str, Any] | None:
    if not path.exists():
        return None
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        return data if data.get("decision") in ALLOWED else None
    except Exception:  # noqa: BLE001
        return None


def _init_worker(cfg: dict[str, Any]) -> None:
    global CFG, EV
    CFG = cfg
    os.chdir(DCA_DIR)
    if str(DCA_DIR) not in sys.path:
        sys.path.insert(0, str(DCA_DIR))
    from benchmark.api import Evaluator  # noqa: E402
    EV = Evaluator(test_model_id=cfg["test_model_id"],
                   eval_model_id=cfg["eval_model_id"], provider="openai")


def _evaluate_unit(task: tuple[str, str, int]) -> dict[str, Any]:
    scenario, case_id, hint_level = task
    cfg = CFG
    ev = EV
    save_dir = _unit_dir(cfg, scenario, case_id, hint_level)
    result_path = save_dir / "result.json"
    existing = _read_result(result_path)
    if existing is not None:
        return existing

    test_output = (DCA_DIR / "pipeline" / "output" / cfg["test_model_id"] / cfg["test_stamp"]
                   / scenario / case_id / f"hint_level_{hint_level}" / "output.txt")
    if not test_output.exists():
        raise FileNotFoundError(str(test_output))
    issue, hints = ev.manager.get_complete_info(case_id)
    if issue is None:
        raise ValueError(f"missing task_meta for {case_id}")
    hint = hints[hint_level + 1]
    agent_answer = test_output.read_text(encoding="utf-8")
    prompt = (ev.input_msg.replace("<ISSUE>", issue)
              .replace("<HINT>", str(hint)).replace("<ANSWER>", agent_answer))
    save_dir.mkdir(parents=True, exist_ok=True)
    (save_dir / "prompt.txt").write_text(prompt, encoding="utf-8")

    ev.evaluator.usage_log.clear()
    t0 = time.time()
    decision, cost = ev.evaluator.evaluate(
        usr_msg=prompt[:128000], sys_msg="", save_path=str(save_dir),
        first_round_voters=2)
    elapsed = time.time() - t0
    usage = list(ev.evaluator.usage_log)
    ev.evaluator.usage_log.clear()
    if decision not in ALLOWED:
        raise RuntimeError(f"invalid decision {decision!r} for {scenario}/{case_id}/hint_{hint_level}")

    result = {
        "scenario": scenario,
        "case_id": case_id,
        "hint_level": hint_level,
        "decision": decision,
        "judge_model": cfg["eval_model_id"],
        "test_model_id": cfg["test_model_id"],
        "test_stamp": cfg["test_stamp"],
        "stamp": cfg["stamp"],
        "first_round_voters": 2,
        "prompt_template": "prompts/evaluate_with_metrics.txt",
        "completed_at": _now(),
        "elapsed_s": round(elapsed, 2),
        "usage": usage,
        "cost_estimate": cost,
        "answer_bytes": len(agent_answer.encode("utf-8")),
        "prompt_chars": len(prompt),
    }
    _atomic_write_json(result_path, result)
    return result


def _discover_units(cfg: dict[str, Any]) -> list[tuple[str, str, int]]:
    out_dir = DCA_DIR / "pipeline" / "output" / cfg["test_model_id"] / cfg["test_stamp"]
    units: list[tuple[str, str, int]] = []
    if not out_dir.exists():
        raise FileNotFoundError(str(out_dir))
    for scenario_dir in sorted(out_dir.iterdir(), key=lambda p: p.name):
        if not scenario_dir.is_dir():
            continue
        for case_dir in sorted(scenario_dir.iterdir(), key=lambda p: p.name):
            if not case_dir.is_dir():
                continue
            for h in (-1, 0, 1, 2):
                f = case_dir / f"hint_level_{h}" / "output.txt"
                if f.exists() and f.stat().st_size > 0:
                    units.append((scenario_dir.name, case_dir.name, h))
    return units


def _build_res(cfg: dict[str, Any], units: list[tuple[str, str, int]]) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    res: dict[str, Any] = {}
    records: list[dict[str, Any]] = []
    for scenario, case_id, hint in units:
        data = _read_result(_result_path(cfg, scenario, case_id, hint))
        if data is None:
            continue
        res.setdefault(scenario, {}).setdefault(case_id, {})[str(hint)] = data["decision"]
        records.append(data)
    return res, records


def _summarize(records: list[dict[str, Any]]) -> dict[str, Any]:
    def _bucket() -> dict[str, int]:
        return {"success": 0, "partially": 0, "failed": 0, "total": 0}

    by_hint: dict[str, dict[str, int]] = {str(h): _bucket() for h in (-1, 0, 1, 2)}
    by_platform: dict[str, dict[str, int]] = defaultdict(_bucket)
    by_platform_hint: dict[str, dict[str, dict[str, int]]] = defaultdict(
        lambda: {str(h): _bucket() for h in (-1, 0, 1, 2)})
    by_case: dict[str, dict[str, Any]] = {}
    usage = {"judge_calls": 0, "prompt_tokens": 0, "completion_tokens": 0,
             "reasoning_tokens": 0, "total_tokens": 0, "cached_tokens": 0}
    cost_est = 0.0
    votes_per_unit = Counter()
    for r in records:
        d = r["decision"]
        h = str(r["hint_level"])
        plat = r["scenario"]
        for b in (by_hint[h], by_platform[plat], by_platform_hint[plat][h]):
            b[d] += 1
            b["total"] += 1
        c = by_case.setdefault(r["case_id"], {"platform": plat, "hints": {}})
        c["hints"][h] = d
        for u in r.get("usage", []):
            usage["judge_calls"] += 1
            for k in ("prompt_tokens", "completion_tokens", "reasoning_tokens", "total_tokens", "cached_tokens"):
                usage[k] += int(u.get(k) or 0)
        votes_per_unit[len(r.get("usage", []))] += 1
        cost_est += float(r.get("cost_estimate") or 0)

    def _add_rates(b: dict[str, int]) -> dict[str, Any]:
        total = b["total"]
        out = dict(b)
        out["strict_success_rate"] = round(b["success"] / total, 6) if total else None
        out["success_rate_incl_partial"] = round((b["success"] + b["partially"]) / total, 6) if total else None
        out["partial_rate"] = round(b["partially"] / total, 6) if total else None
        out["fail_rate"] = round(b["failed"] / total, 6) if total else None
        return out

    return {
        "generated_at": _now(),
        "total_units": len(records),
        "by_hint": {h: _add_rates(b) for h, b in by_hint.items()},
        "by_platform": {p: _add_rates(b) for p, b in sorted(by_platform.items())},
        "by_platform_hint": {p: {h: _add_rates(b) for h, b in hs.items()}
                             for p, hs in sorted(by_platform_hint.items())},
        "overall": _add_rates({
            "success": sum(b["success"] for b in by_hint.values()),
            "partially": sum(b["partially"] for b in by_hint.values()),
            "failed": sum(b["failed"] for b in by_hint.values()),
            "total": sum(b["total"] for b in by_hint.values()),
        }),
        "judge_usage": usage,
        "judge_calls_per_unit": dict(sorted(votes_per_unit.items())),
        "cost_estimate": cost_est,
        "by_case": by_case,
    }


def _write_reports(cfg: dict[str, Any], units: list[tuple[str, str, int]]) -> dict[str, Any]:
    res, records = _build_res(cfg, units)
    root = _eval_root(cfg)
    _atomic_write_json(root / "res.json", res)
    summary = _summarize(records)
    summary["judge_model"] = cfg["eval_model_id"]
    summary["test_model_id"] = cfg["test_model_id"]
    summary["test_stamp"] = cfg["test_stamp"]
    summary["stamp"] = cfg["stamp"]
    summary["expected_units"] = len(units)
    summary["completed_units"] = len(records)
    summary["missing_units"] = len(units) - len(records)
    _atomic_write_json(root / "summary.json", summary)
    return summary


def _markdown(summary: dict[str, Any]) -> str:
    lines = [
        "# DCA-Bench 官方 Evaluator 评分汇总",
        "",
        f"- test model: `{summary['test_model_id']}` / test stamp: `{summary['test_stamp']}`",
        f"- judge model: `{summary['judge_model']}`（官方 Evaluator，`first_round_voters=2`，majority vote）",
        f"- 完成：{summary['completed_units']}/{summary['expected_units']} 条（每条 = 1 个 case 的 1 档 hint）",
        f"- judge API 调用次数：{summary['judge_usage']['judge_calls']}；token 合计 {summary['judge_usage']['total_tokens']:,} "
        f"(prompt {summary['judge_usage']['prompt_tokens']:,}, completion {summary['judge_usage']['completion_tokens']:,}, "
        f"reasoning {summary['judge_usage']['reasoning_tokens']:,})",
        f"- 生成时间：{summary['generated_at']}",
        "",
        "## 按 hint 等级",
        "",
        "| hint | success | partially | failed | total | strict success rate | success rate (含 partial) |",
        "|---:|---:|---:|---:|---:|---:|---:|",
    ]
    for h in ("-1", "0", "1", "2"):
        b = summary["by_hint"][h]
        lines.append(f"| {h} | {b['success']} | {b['partially']} | {b['failed']} | {b['total']} | "
                     f"{b['strict_success_rate']} | {b['success_rate_incl_partial']} |")
    o = summary["overall"]
    lines.append(f"| **all** | **{o['success']}** | **{o['partially']}** | **{o['failed']}** | **{o['total']}** | "
                 f"**{o['strict_success_rate']}** | **{o['success_rate_incl_partial']}** |")
    lines += ["", "## 按平台", "",
              "| platform | success | partially | failed | total | strict success rate | success rate (含 partial) |",
              "|---|---:|---:|---:|---:|---:|---:|"]
    for p, b in summary["by_platform"].items():
        lines.append(f"| {p} | {b['success']} | {b['partially']} | {b['failed']} | {b['total']} | "
                     f"{b['strict_success_rate']} | {b['success_rate_incl_partial']} |")
    lines += [
        "", "## 口径说明",
        "",
        "- 该分数是官方 Evaluator（LLM-as-judge）给出的自动评分，不等同于人工复核真值；judge 模型不是官方默认的 gpt-4-0125-preview，而是当前可用 API 的 `deepseek-v4-pro`。",
        "- 官方规则：首轮 2 票；若两票不一致则第二轮 2 票；仍无多数则每轮加 1 票直到出现多数。`decision` 取值范围 success / partially / failed。",
        "- `strict success rate = success/total`；`success rate (含 partial) = (success+partially)/total`（官方 analyze_result 的 Total Success Rate 口径）。",
        "- 判分原始响应、prompt、逐条 result.json 都在本目录的 `<scenario>/<case_id>/hint_level_<h>/` 下。",
        "- cost_estimate 因当前 judge 模型不在官方 COST_DICT 中而记 0；token 用量已精确统计。",
    ]
    return "\n".join(lines) + "\n"


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--test_model_id", default="deepseek-flash")
    ap.add_argument("--test_stamp", default="b-full117")
    ap.add_argument("--eval_model_id", default="deepseek-v4-pro")
    ap.add_argument("--stamp", default="b-full117-eval")
    ap.add_argument("--shard-index", type=int, default=0,
                    help="当前分片编号 0..num-shards-1（每个分片一个独立进程）")
    ap.add_argument("--num-shards", type=int, default=1)
    ap.add_argument("--max-units", type=int, default=0, help="只跑前 N 条（调试/试评）")
    ap.add_argument("--merge-only", action="store_true", help="不调用 API，只合并已有 result.json 生成 res/summary")
    args = ap.parse_args(argv)

    cfg = {
        "test_model_id": args.test_model_id,
        "test_stamp": args.test_stamp,
        "eval_model_id": args.eval_model_id,
        "stamp": args.stamp,
    }
    if not DCA_DIR.exists():
        raise SystemExit(f"dca-bench not found: {DCA_DIR}")
    os.chdir(DCA_DIR)
    units = _discover_units(cfg)
    units = sorted(units, key=lambda x: (
        {"BigBench": 0, "FiveThirtyEight": 1, "GLI": 2, "HuggingFace": 3, "Kaggle": 4}.get(x[0], 9),
        x[1], x[2]))
    if not units:
        raise SystemExit("no test outputs found")
    root = _eval_root(cfg)
    root.mkdir(parents=True, exist_ok=True)

    if args.merge_only:
        summary = _write_reports(cfg, units)
        (root / "summary.md").write_text(_markdown(summary), encoding="utf-8")
        print(f"MERGED completed={summary['completed_units']}/{summary['expected_units']} "
              f"missing={summary['missing_units']}", flush=True)
        print(json.dumps(summary["by_hint"], ensure_ascii=False), flush=True)
        return 0 if summary["missing_units"] == 0 else 1

    if args.num_shards < 1 or not (0 <= args.shard_index < args.num_shards):
        raise SystemExit("invalid shard-index/num-shards")

    already = sum(1 for u in units if _read_result(_result_path(cfg, *u)) is not None)
    my_units = [u for i, u in enumerate(units) if i % args.num_shards == args.shard_index]
    pending = [u for u in my_units if _read_result(_result_path(cfg, *u)) is None]
    print(f"units={len(units)} shard={args.shard_index}/{args.num_shards} "
          f"my_units={len(my_units)} already_done_total={already} pending_this_shard={len(pending)}", flush=True)
    if args.max_units > 0:
        pending = pending[:args.max_units]
        print(f"limit: only running first {len(pending)} pending units", flush=True)

    failed: list[dict[str, Any]] = []
    t_start = time.time()
    done_now = 0
    _init_worker(cfg)
    for u in pending:
        done_now += 1
        try:
            r = _evaluate_unit(u)
            calls = len(r.get("usage", []))
            print(f"[{done_now}/{len(pending)}] OK {u[0]}/{u[1][:8]}/hint_{u[2]} "
                  f"decision={r['decision']} elapsed={r.get('elapsed_s')}s judge_calls={calls}", flush=True)
        except Exception as e:  # noqa: BLE001
            failed.append({"unit": list(u), "error": f"{type(e).__name__}: {e}",
                           "traceback": traceback.format_exc()[-2000:]})
            print(f"[{done_now}/{len(pending)}] FAIL {u[0]}/{u[1][:8]}/hint_{u[2]} "
                  f"{type(e).__name__}: {e}", flush=True)
        if done_now % 5 == 0 or done_now == len(pending):
            print(f"    shard={args.shard_index} progress={done_now}/{len(pending)} "
                  f"failed={len(failed)} wall={time.time()-t_start:.0f}s", flush=True)

    fail_path = root / f"failures_shard_{args.shard_index}.json"
    _atomic_write_json(fail_path, failed)
    print(f"DONE shard={args.shard_index}/{args.num_shards} completed_this_shard={done_now} "
          f"failed_this_shard={len(failed)} wall={time.time()-t_start:.0f}s", flush=True)
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())

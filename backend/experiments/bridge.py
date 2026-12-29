"""官方输入、歌曲诊断插件与答卷导出。这里不读取 task_meta 或评审日志。"""

import csv
import hashlib
import json
import re
from collections import defaultdict
from dataclasses import dataclass
from pathlib import Path
from uuid import UUID

from agent.ports import Modules
from agent.store import FileStore
from agent.workflow import run_task
from contracts import Task

BACKEND_ROOT = Path(__file__).resolve().parents[1]
ROOT = BACKEND_ROOT.parent
REPO = ROOT / "dca-bench"
SONGS = "classic-rock-song-list.csv"
PLAYS = "classic-rock-raw-data.csv"


@dataclass(frozen=True)
class Case:
    platform: str
    case_id: str
    level: int
    hint: str
    files: dict[str, Path]
    question: str


def load_case(platform, case_id, level, repo=REPO):
    """输入平台、案例 UUID、提示等级和仓库，输出只包含公开输入的案例。"""
    if not re.fullmatch(r"[A-Za-z0-9_-]+", platform) or str(UUID(case_id)) != case_id:
        raise ValueError("非法平台或案例编号")
    if type(level) is not int or level not in (-1, 0, 1, 2):
        raise ValueError("当前版本的提示文件编号为 -1、0、1、2")
    base = repo / "benchmark/platforms" / platform
    folder = base / "files" / case_id
    files = {
        p.relative_to(folder).as_posix(): p
        for p in sorted(folder.rglob("*"))
        if p.is_file()
    }
    if not files:
        raise FileNotFoundError(folder)
    question = (base / "input" / case_id / f"input_with_hint_{level}.txt").read_text(
        "utf8"
    )
    match = re.search(r"<hint>\s*\{(.*?)\}\s*</hint>", question, re.DOTALL)
    if not match:
        raise ValueError("缺少官方提示")
    return Case(platform, case_id, level, match[1].strip(), files, question)


def save(path, obj):
    """输入路径和数据，输出 UTF-8 文件。"""
    path.write_text(
        obj if isinstance(obj, str) else json.dumps(obj, ensure_ascii=False, indent=2),
        encoding="utf8",
    )


def read_csv(path):
    """输入 CSV，输出带原始记录起始行及原文的行。兼容 CR、LF 与多行引号。"""
    with path.open(encoding="utf-8-sig", newline="") as stream:
        lines = stream.readlines()
    reader = csv.reader(lines, strict=True)
    header = next(reader)
    if len(set(header)) != len(header) or {"row_id", "_raw"} & set(header):
        raise ValueError("表头冲突")
    start = reader.line_num
    for values in reader:
        if values:
            yield dict(
                zip(header, values, strict=True),
                row_id=start + 1,
                _raw="".join(lines[start : reader.line_num]).rstrip("\r\n"),
            )
        start = reader.line_num


def key(row):
    """输入播放或歌曲记录，输出标准化艺人和歌名，仅用于召回候选。"""
    artist = " ".join(row["ARTIST CLEAN"].casefold().split())
    title = " ".join(row["Song Clean"].casefold().split()).removeprefix("the ")
    return artist, title


def detect(rows, plays):
    """输入汇总行和明细索引，输出所有疑似重复组，保留原文和跨表核查数值。"""
    groups = defaultdict(list)
    for row in rows:
        if all(key(row)):
            groups[key(row)].append(row)
    issues = []
    for k, group in groups.items():
        if len(group) < 2:
            continue
        ids = plays.get(k, [])
        total = sum(int(r["PlayCount"]) for r in group)
        titles = " / ".join(r["Song Clean"] for r in group)
        artist = group[0]["ARTIST CLEAN"]
        issues.append(
            {
                "issue": f"Possible duplicate song by {artist}: {titles}",
                "file": SONGS,
                "field": ["ARTIST CLEAN", "Song Clean"],
                "evidence": "\n".join(r["_raw"] for r in group),
                "description": (
                    f"{SONGS} lines {', '.join(str(r['row_id']) for r in group)}: "
                    f"{artist} has entries {titles} with the same normalized title "
                    f"after case, whitespace and initial article normalization. "
                    f"PlayCount sums to {total}; {PLAYS} has {len(ids)} matching rows "
                    f"and {len(set(ids) - {''})} distinct nonempty play IDs. "
                    "Check recording identity before merging."
                ),
            }
        )
    return issues


def song_modules(case):
    """输入已加载案例，输出注入现有 diagnose 控制器的真实歌曲工具。"""
    if not {SONGS, PLAYS} <= case.files.keys():
        raise ValueError("当前歌曲插件需要歌曲汇总和播放明细两张表")
    plays = defaultdict(list)

    def load(case_id):
        """输入任务编号，输出歌曲记录与画像元数据，明细索引留在本地。"""
        if case_id != case.case_id:
            raise ValueError("案例不匹配")
        plays.clear()
        for record in read_csv(case.files[PLAYS]):
            plays[key(record)].append(record["UNIQUE_ID"].strip())
        return list(read_csv(case.files[SONGS])), {
            "file": SONGS,
            "plays": sum(map(len, plays.values())),
        }

    def profile(rows, meta):
        """输入歌曲和元数据，输出画像及可供模型核查的候选。"""
        return {
            **meta,
            "rows": len(rows),
            "fields": [k for k in rows[0] if k not in ("row_id", "_raw")],
            "issues": detect(rows, plays),
        }

    def check(rows, profile):
        """输入工作副本及画像，输出重新计算的规则证据。"""
        return detect(rows, plays)

    def verify(context, result, checks):
        """输入控制器上下文和候选，输出原文、分组和明细统计的独立回读检查。"""
        rows = list(read_csv(case.files[SONGS]))
        index = defaultdict(list)
        for row in read_csv(case.files[PLAYS]):
            index[key(row)].append(row["UNIQUE_ID"].strip())
        source = {r["_raw"] for r in rows}
        flags = {
            "same_rows": rows == context["rows"],
            "same_play_ids": index == plays,
            "reproducible_groups": result["issues"] == detect(rows, index),
            "source_lines": all(
                i["evidence"]
                and all(line in source for line in i["evidence"].splitlines())
                for i in result["issues"]
            ),
        }
        return {
            "passed": all(flags.values()),
            "checks": flags,
            "continue": False,
            "reason": "核验分组、明细计数和原文，不确认录音身份，不自动合并。",
        }

    def report(record):
        """输入终态快照，输出实验报告。"""
        return {
            "json": json.dumps(record, ensure_ascii=False, indent=2),
            "md": "# 歌曲诊断\n\n"
            + record["message"]
            + "\n\n"
            + "\n\n".join(i["description"] for i in record.get("issues", [])),
        }

    def unsupported(*args, **kwargs):
        """输入非诊断工具调用，输出拒绝异常。"""
        raise ValueError("歌曲实验只接受诊断")

    return Modules(
        list_cases=lambda: [case.case_id],
        prepare_completion=unsupported,
        run_completion=unsupported,
        prepare_anomaly=unsupported,
        run_anomaly=unsupported,
        source="benchmark",
        load_dataset=load,
        profile_dataframe=profile,
        run_rule_checks=check,
        verify_result=verify,
        render_report=report,
    )


def export_answer(state, path=None):
    """输入成功且已核验的诊断任务，输出官方三字段答卷，拒绝未验证结果。"""
    if (
        state["status"] != "succeeded"
        or state["request"]["mode"] != "diagnose"
        or state["source"] != "benchmark"
        or not state["executions"]
        or state["executions"][-1]["status"] != "verified"
        or state["executions"][-1]["tool"] != "run_rule_checks"
    ):
        raise ValueError("未通过诊断验证")
    verdict = state["executions"][-1]["verification"]
    if (
        verdict.get("passed") is not True
        or not verdict.get("checks")
        or not all(v is True for v in verdict["checks"].values())
        or state["issues"] != state["result"]["issues"]
    ):
        raise ValueError("诊断证据与验证记录不符")
    answer = [
        {k: issue[k] for k in ("issue", "evidence", "description")}
        for issue in state["result"]["issues"]
    ]
    if state["profile"].get("method") == "pairs":
        # 仅导出模型引用过、且本地复核一致的证据。禁止事后补写问题。
        answer = [
            {
                "issue": c["hypothesis"],
                "evidence": i["evidence"],
                "description": c["suggestion"] + " " + i["description"],
            }
            for c in state["candidate_issues"]
            for i in answer
            if c["evidence"]["evidence"] == i["evidence"]
        ]
    if any(not isinstance(v, str) or not v.strip() for i in answer for v in i.values()):
        raise ValueError("答卷缺少有效证据")
    if path is not None:
        save(path, answer)
    return answer


async def diagnose(case, provider, out):
    """输入案例、模型和新目录，输出持久化的任务、实录、文件清单与答卷。"""
    out.mkdir(parents=True, exist_ok=False)
    save(out / "question.txt", case.question)
    save(
        out / "files.json",
        {k: hashlib.sha256(v.read_bytes()).hexdigest() for k, v in case.files.items()},
    )
    task = Task(
        case_id=case.case_id, goal=case.hint, mode="diagnose", model_id=provider.name
    )
    if {SONGS, PLAYS} <= case.files.keys():
        team = song_modules(case)
    else:
        from experiments.pairs import pair_modules

        team = pair_modules(case)
    store = FileStore(out)
    state = store.new_task(task, team.source, "live")
    save(
        out / "run.json",
        {
            "platform": case.platform,
            "case_id": case.case_id,
            "hint": case.level,
            "model": provider.model,
            "task_id": state["task_id"],
        },
    )
    await run_task(store, state, task, team, provider)
    state = store.read_record(state["task_id"])
    print(state["status"], state["message"], state["task_id"])
    export_answer(state, out / "output.txt")
    return state

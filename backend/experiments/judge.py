"""调用固定版本官方单例评价与投票函数，仅替换模型传输和用量记录。"""

import ast
import asyncio
import json
import os
import re
import subprocess
import time
from abc import ABC, abstractmethod

from openai import OpenAI

from agent.llm_client import check_destination
from agent.store import FileStore
from experiments.bridge import REPO, export_answer, save

REV = "f19b3077832802f65baaa25cd614c6bd5ae9602b"


def read(path):
    """输入 JSON 路径，输出对象。"""
    return json.loads(path.read_text("utf8"))


def official():
    """输入固定仓库，输出官方 manager、评测类和投票基类。仅加载已固定提交的相关定义。"""
    ns = {
        "os": os,
        "json": json,
        "time": time,
        "re": re,
        "ABC": ABC,
        "abstractmethod": abstractmethod,
        "print_colored": print,
        "__file__": str(REPO / "benchmark/api.py"),
    }

    def load(path, names):
        """输入文件和类名，输出编译后的官方类，跳过绘图、模型等可选依赖。"""
        source = subprocess.check_output(
            ["git", "-C", str(REPO), "show", REV + ":" + path]
        )
        tree = ast.parse(source.decode("utf8"))
        tree.body = [
            ast.ImportFrom(
                module="__future__", names=[ast.alias(name="annotations")], level=0
            ),
            *[n for n in tree.body if isinstance(n, ast.ClassDef) and n.name in names],
        ]
        exec(compile(ast.fix_missing_locations(tree), path, "exec"), ns)  # noqa: S102 - 只加载固定 Git 提交的官方类
        return [ns[name] for name in names]

    manager, evaluator = load("benchmark/api.py", ["BenchmarkManager", "Evaluator"])
    (voting,) = load("pipeline/evaluator/abstract_evaluator.py", ["Evaluator"])
    return manager(), evaluator.__new__(evaluator), voting


def compare_inputs(out, baseline, run):
    """输入两组实验目录和任务，输出只替换答卷的预期评审请求，条件不同则停止。"""
    ref = read(baseline / "result.json")
    files = {x["name"]: x["sha256"] for x in read(baseline / "files.json")}
    if (
        any(ref[k] != run[k] for k in ("case_id", "hint", "model"))
        or files != read(out / "files.json")
        or (baseline / "question.txt").read_text("utf8")
        != (out / "question.txt").read_text("utf8")
    ):
        raise ValueError("案例、提示、模型或文件不同，无法直接对比")
    ref_request = baseline / ref.get("evaluation_dir", "evaluation") / "1-request.json"
    expected = read(
        ref_request if ref_request.exists() else baseline / "2-request.json"
    )
    before = (baseline / "output.txt").read_text("utf8")
    after = (out / "output.txt").read_text("utf8")
    message = expected["messages"][1]
    if not before or message["content"].count(before) != 1:
        raise ValueError("基线评审请求与答卷不匹配")
    message["content"] = message["content"].replace(before, after)
    return expected


def evaluate(out, provider, baseline=None, *, curator=False):
    """输入已完成的运行目录、模型和可选基线，输出官方裁决、用量和对比。"""
    run = read(out / "run.json")
    state = None if curator else FileStore(out).read_record(run["task_id"])
    expected = compare_inputs(out, baseline, run) if baseline else None
    manager, judge, voting = official()
    case_id, level = run["case_id"], run["hint"]
    if (
        level not in (0, 1, 2)
        or (not curator and state["request"]["case_id"] != case_id)
        or manager.get_hints(case_id)[level + 1]
        != (run["goal"] if curator else state["request"]["goal"])
        or manager.get_issue_scenario(case_id) != run["platform"]
    ):
        raise ValueError("评测提示或案例不符，官方单例评测仅支持 0、1、2")
    if not curator and export_answer(state) != read(out / "output.txt"):
        raise ValueError("答卷与已验证结果不符")
    if (out / "result.json").exists():
        raise FileExistsError("该任务已有评审结果")
    folder = out / "evaluation"
    if folder.exists():
        # 中断后的再次评审单独归档，不与历史票混算。
        folder = out / f"evaluation-{time.time_ns()}"
    folder.mkdir(exist_ok=False)
    judge.manager = manager
    judge.input_msg = (REPO / "prompts/evaluate_with_metrics.txt").read_text("utf8")
    calls = []

    class Transport(voting):
        def _generate_response(self, system_msg, user_msg):
            """输入官方系统和用户指令，输出评审文本、占位费用，真实用量另存。"""
            n = len(calls) + 1
            if n > 8:
                raise RuntimeError("评审未收敛，停止付费调用")
            request = {
                "model": provider.model,
                "temperature": 0,
                "messages": [
                    {"role": "system", "content": system_msg},
                    {"role": "user", "content": user_msg},
                ],
            }
            if expected and request != expected:
                raise ValueError("评审请求除答卷外仍有差异")
            save(folder / f"{n}-request.json", request)
            start = time.perf_counter()
            response = client.chat.completions.create(**request)
            choice = response.choices[0]
            if not choice.message.content or choice.finish_reason != "stop":
                raise ValueError("评审回复不完整")
            content = choice.message.content.replace(secret, "[REDACTED]")
            entry = {
                "model": response.model,
                "elapsed": round(time.perf_counter() - start, 3),
                "usage": response.usage.model_dump() if response.usage else None,
                "content": content,
                "finish": choice.finish_reason,
            }
            save(folder / f"{n}-response.json", entry)
            calls.append(entry)
            return content, 0

    judge.evaluator = Transport()
    asyncio.run(check_destination(provider.base_url))
    secret = provider.api_key.get_secret_value()
    with OpenAI(
        api_key=secret, base_url=provider.base_url, max_retries=0, timeout=180
    ) as client:
        decision, _ = judge.run_single_evaluation(
            case_id, level, str(out / "output.txt"), str(folder)
        )
    if curator:
        attempts = [{"tokens": read(out / "1-response.json")["usage"]["total_tokens"]}]
    else:
        stages = [state["analysis"], *state["rounds"], state["explanation"]]
        attempts = [a for stage in stages for a in stage["attempts"]]
    counts = [a.get("tokens") for a in attempts] + [
        (c["usage"] or {}).get("total_tokens") for c in calls
    ]
    result = dict(
        **run,
        result=decision,
        evaluator=provider.model,
        revision=REV,
        evaluation_dir=folder.name,
        agent_calls=len(attempts),
        judge_calls=len(calls),
        agent_tokens=sum(counts[: len(attempts)])
        if None not in counts[: len(attempts)]
        else None,
        tokens=sum(counts) if None not in counts else None,
    )
    if baseline:
        result.update(
            baseline=read(baseline / "result.json"), identical_except_answer=True
        )
    save(out / "result.json", result)
    return result

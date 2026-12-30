"""面向 Vue 的业务事件。每个任务一个写入者，断线后可从本地日志继续读取。"""

import asyncio
import json
import re
import time
from collections import Counter
from datetime import UTC, datetime

from fastapi import HTTPException

from agent.artifacts import StorageError
from agent.upload_tools import totals as issue_totals

TITLES = {
    "analysis": "数据画像与质量分析",
    "plan": "治理计划",
    "execution": "工具执行结果",
    "verification": "结果验证",
    "conclusion": "治理结论",
    "report": "治理报告",
}
LABELS = {
    "execution": "工具执行成功",
    "mask": "可见掩码与输入一致",
    "finite_prediction": "预测值均为有限数",
    "visible_unchanged": "原有观测值保持不变",
    "special.evaluation_mask_ok": "评测范围正确",
    "special.imputation_mask": "补全位置正确",
    "special.mapping": "行号与列名一致",
    "special.validation": "补全专项检查通过",
    "binary_labels": "预测标签合法",
    "finite_scores": "分数与告警一致",
    "metric_scope": "评测指标与真值范围一致",
    "d_evidence": "原始行与字段证据有效",
    "required_input": "验证输入完整",
    "totals": "各类问题数量与画像一致",
    "record_count": "记录数一致",
    "source": "原始记录一致",
    "counts": "组合计数一致",
    "evidence": "证据可复现",
    "shape": "输出形状正确",
    "row_ids": "记录顺序一致",
    "length": "输出长度正确",
    "same_rows": "原始行一致",
    "same_play_ids": "播放编号一致",
    "source_lines": "原文一致",
    "reproducible_groups": "分组可复现",
}
TOOLS = {
    "run_rule_checks": "数据质量规则检查",
    "run_completion": "缺失值补全",
    "run_anomaly": "异常检测",
}


def location(store, task):
    """输入存储与编号，输出固定服务端日志路径。"""
    if not re.fullmatch("[0-9a-f]{32}", task):
        raise HTTPException(404, "任务不存在")
    root = (store.files.root if hasattr(store, "files") else store.root).resolve()
    path = root / "streams" / f"{task}.jsonl"
    if path.resolve() != path:
        raise StorageError("事件路径异常")
    return path


def metric(key, label, value, unit="", description=""):
    """输入指标原值，输出保留原始精度的紧凑展示字段。"""
    display = f"{value:.3g}" if isinstance(value, float) else str(value)
    if key == "missing_rate":
        display = f"{value:.2%}".rstrip("%").rstrip("0").rstrip(".") + "%"
    return {
        "name": key,
        "label": label,
        "value": value,
        "display_value": display + unit,
        "description": description,
    }


class Messages:
    def __init__(self, store, task, live_text=False):
        """输入任务存储、编号和文本模式，输出独立消息序列。"""
        self.task = task
        self.path = location(store, task)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.path.touch(exist_ok=False)
        self.seq = 0
        self.number = 0
        self.active = False
        self.meta = {}
        self.live_text = live_text
        self.sent = ""

    def emit(self, kind, **data):
        """输入事件类型与公开字段，输出一行可重放的 UTF-8 记录。"""
        self.seq += 1
        item = {
            "task_id": self.task,
            "event_id": self.seq,
            "event": kind,
            "time": datetime.now(UTC).isoformat(),
            **self.meta,
            **data,
        }
        with self.path.open("ab") as f:
            f.write(
                (json.dumps(item, ensure_ascii=False, allow_nan=False) + "\n").encode()
            )

    def start(self, stage, round_no=0):
        """输入阶段与轮次，输出新消息标识。同一阶段多轮时不会覆盖。"""
        self.number += 1
        self.meta = {
            "message_id": f"{self.task}-{self.number}",
            "stage": stage,
            "round": round_no,
        }
        self.active = True
        self.sent = ""
        self.emit("message.start", title=TITLES[stage], index=self.number)

    def data(self, **data):
        """输入阶段事实，输出合并到当前消息的结构化数据。"""
        self.emit("message.data", data=data)

    def text(self, text):
        """输入已允许公开的文字，输出可追加的短片段。"""
        for i in range(0, len(text), 6):
            part = text[i : i + 6]
            self.sent += part
            self.emit("message.delta", text=part)

    def end(self, status="completed", final=None):
        """输入完成状态与可选校验后正文，输出定稿文本并关闭本条消息。"""
        self.emit(
            "message.end", status=status, text=self.sent if final is None else final
        )
        self.active = False

    def profile(self, p):
        """输入画像，输出行数、重点字段及聚合统计，不传原始表。"""
        self.data(
            file=p.get("file"),
            fields=p["fields"],
            rows=p["rows"],
            metrics=[
                metric("rows", "数据记录", p["rows"], " 条"),
                metric("fields", "分析字段", len(p["fields"]), " 个"),
            ],
            missing=p.get("missing", {}),
            duplicates=p.get("duplicates"),
            iqr_outliers=p.get("iqr_outliers", {}),
            distribution=p.get("distribution", []),
            **(
                {
                    k: p[k]
                    for k in (
                        "columns",
                        "numeric_summary",
                        "missing_summary",
                        "missing_cells",
                        "duplicate_summary",
                        "format_checks",
                    )
                }
                if p.get("source") == "B"
                else {}
            ),
            **(
                {k: p[k] for k in ("sheet", "sheet_index", "types", "iqr_skipped")}
                if p.get("method") == "upload"
                else {}
            ),
        )
        self.text(f"本次读取 {p['rows']} 条记录，分析 {len(p['fields'])} 个字段。")

    def issues(self, candidates):
        """输入证据绑定后的候选，输出待核查问题和说明。"""
        items = []
        for c in candidates:
            evidence = c["evidence"]
            items.append(
                {
                    "id": c["evidence_id"],
                    "field": evidence.get("field"),
                    "count": evidence.get("count"),
                    "status": "pending",
                    "issue": c["hypothesis"],
                }
            )
        self.data(issues=items)
        self.text(
            "\n".join(c["hypothesis"] for c in candidates)
            or "当前画像未提出需要核查的问题。"
        )
        self.end()

    def plan(self, plan, p):
        """输入通过白名单的计划与上下文，输出真实参数和含义，省略选型理由。"""
        params = []
        for k, v in plan.params.items():
            if k == "missing_rate":
                params.append(
                    metric(
                        k,
                        "人工遮蔽比例",
                        v,
                        description="从可观测值中遮蔽的比例，用于测试补全。",
                    )
                )
            elif k == "seed":
                params.append(
                    metric(k, "随机种子", v, description="固定抽样过程，便于重复实验。")
                )
        for key, label, description in (
            ("rank", "分解秩", "控制低秩分解的复杂度。"),
            ("n_iter_max", "最大迭代次数", "达到上限前可提前收敛。"),
            ("numeric_columns", "数值列", "参与本次计算的字段。"),
            ("label_column", "真实标签列", "只在预测完成后用于评分。"),
        ):
            if key in plan.params:
                value = plan.params[key]
                params.append(
                    metric(
                        key,
                        label,
                        "、".join(value) if isinstance(value, list) else value,
                        description=description,
                    )
                )
        if not params:
            params = [
                metric("rows", "检查范围", p["rows"], " 条", "参与检查的原始记录数。"),
                metric(
                    "fields",
                    "分析字段",
                    "、".join(p["fields"]),
                    description="本轮纳入检查的字段。",
                ),
            ]
        self.data(
            tool=plan.tool,
            label=TOOLS[plan.tool],
            params=plan.params,
            parameters=params,
            context={"rows": p["rows"], "fields": p["fields"]},
        )
        if plan.tool == "run_completion":
            detail = (
                "只对人工遮蔽的已知值计算误差。"
                if "missing_rate" in plan.params
                else "对数值列中的真实缺失位置生成预测，保持原有观测值。"
            )
        elif plan.tool == "run_anomaly":
            detail = "按原始行号返回异常分数和预测标签。只有明确指定真实标签列才计算评测指标。"
        elif p.get("source") == "B":
            detail = "逐列统计空值，核对类型和格式，并按业务字段判重。"
            if p["iqr_outliers"]:
                detail += f"对 {len(p['iqr_outliers'])} 个适用数值列按 1.5 倍四分位距检查离群点。"
            else:
                detail += "没有适用的数值列，跳过离群检查。"
            if p["iqr_skipped"]:
                detail += f"有 {len(p['iqr_skipped'])} 列因样本不足、取值过少或四分位距为零而跳过。"
        elif p.get("method") == "pairs":
            detail = (
                "、".join(p["fields"])
                + " 为交叉统计字段。每个取值组合分别计数，保留样例行号，不改写原表。"
            )
        else:
            detail = (
                "".join(i["description"] for i in params)
                or "使用当前任务的字段和数据范围，未指定额外参数。"
            )
        self.text(detail)
        self.end()

    def executed(self, step, result, p):
        """输入刚执行的工具结果，输出待验证的规模摘要，隐藏预测值及未经复核的指标。"""
        tool = step["tool"]
        metrics = [
            metric(
                "elapsed_ms",
                "执行耗时",
                round(step["elapsed_ms"], 2),
                " ms",
                "仅计算工具执行时间",
            )
        ]
        extra = {}
        if tool == "run_rule_checks":
            if p.get("source") == "B":
                counts = issue_totals(result["issues"])
                extra["groups"] = result["issues"]
                for key, label, unit in [
                    ("missing", "缺失单元格", " 个"),
                    ("duplicate", "重复记录", " 条"),
                    ("type_or_format_error", "类型或格式规则命中", " 次"),
                    ("iqr_outlier", "可疑离群值", " 个"),
                ]:
                    if key != "iqr_outlier" or p["iqr_outliers"]:
                        metrics.append(metric(key, label, counts.get(key, 0), unit))
                detail = (
                    "，".join(
                        m["label"] + " " + m["display_value"] for m in metrics[1:]
                    )
                    + "。重复记录按首次出现之后的行数计算。每组最多列出 10 个源行标识。"
                )
            elif p.get("method") == "pairs":
                cells = result["issues"][0]["cells"]
                extra["distribution"] = cells
                metrics.append(
                    metric(
                        "pairs", "取值组合", result["issues"][0]["pair_count"], " 种"
                    )
                )
                detail = "组合计数表示两个字段同时取相应值的记录数。行号用于回查原表，表头计为第 1 行。"
                if len(cells) == result["issues"][0]["pair_count"]:
                    totals = Counter()
                    for cell in cells:
                        totals[cell["values"][0]] += cell["count"]
                    for cell in cells:
                        left, right = cell["values"]
                        if 1 < cell["count"] == totals[left] and len(totals) > 1:
                            detail += f" {left} 组共 {cell['count']} 条，第二列均为 {right}，组内占比 100%。"
                            metrics.append(
                                metric(
                                    "group_count", f"{left} 组", cell["count"], " 条"
                                )
                            )
            else:
                metrics.append(
                    metric("issues", "规则记录", len(result["issues"]), " 条")
                )
                detail = "规则记录数表示本次检查返回的条目数，不等同于异常行数。"
        elif result.get("source") == "C":
            extra["parameters"] = result["parameters"]
            extra["feature_names"] = result["feature_names"]
            extra["completion_mode"] = result["mode"]
            metrics.append(
                metric(
                    "imputed_cell_count",
                    "预测位置",
                    result["imputed_cell_count"],
                    " 个",
                )
            )
            detail = f"TensorLy 生成 {result['imputed_cell_count']} 个预测值。"
            if result["n_evaluated"]:
                detail += f"其中 {result['n_evaluated']} 个有已知真值，可用于评测。"
            else:
                detail += "真实缺失位置没有真值，无法评估误差。"
        elif result.get("source") == "D":
            stats = result["summary"]
            extra["summary"] = stats
            metrics.append(metric("total_rows", "输入记录", stats["total_rows"], " 行"))
            if result["verified"]:
                metrics.extend(
                    [
                        metric("alert_count", "优先核查", stats["alert_count"], " 行"),
                        metric(
                            "review_count", "全部待复核", stats["review_count"], " 行"
                        ),
                    ]
                )
                detail = f"共 {stats['review_count']} 行待复核，其中 {stats['alert_count']} 行优先核查。异常分数用于排序。"
            else:
                detail = result.get("reason") or "检测未得到可验证的预测。"
        elif tool == "run_completion":
            metrics.append(
                metric("rows", "返回行数", len(result.get("prediction", [])))
            )
            detail = "返回行数用于核对补全矩阵的规模，不能单独说明补全准确度。"
        else:
            metrics.append(metric("labels", "标签数", len(result.get("labels", []))))
            detail = "标签数用于核对记录与检测输出是否一一对应。"
        self.data(tool=tool, metrics=metrics, verification="pending", **extra)
        self.text(detail + " 执行已结束，结果待验证。")
        self.end()

    def verify(self, verdict, valid, action, result):
        """输入验证结论和控制器动作，输出验证明细及已通过验证的数值。"""
        checks = [
            {"name": k, "label": LABELS.get(k, k), "passed": v is True}
            for k, v in (verdict.get("checks") or {}).items()
        ]
        metrics = []
        if valid:
            labels = {
                "accuracy": "准确率",
                "n_evaluated": "参与评测的单元格数",
                "mae": "平均绝对误差",
                "rmse": "均方根误差",
                "f1": "F1 分数",
                "precision": "精确率",
                "recall": "召回率",
            }
            for k, v in (verdict.get("metrics") or result.get("metrics") or {}).items():
                if k.lower() in labels and type(v) in (float, int):
                    metrics.append(metric(k, labels[k.lower()], v))
        examples = {}
        if valid and result.get("source") == "C":
            examples["imputed_cells"] = result.get("imputed_cells", [])[:10]
        if valid and result.get("source") == "D":
            examples["relationships"] = result["relationships"]
            examples["review_rows"] = [
                {
                    k: i[k]
                    for k in ("row_id", "priority", "column", "anomaly_type", "score")
                }
                for i in result["issues"][:10]
            ]
        self.data(
            passed=valid, checks=checks, action=action, metrics=metrics, **examples
        )
        scope = (
            "统计可复现，字段赋值原因仍需结合业务规则核实。"
            if valid and "counts" in verdict.get("checks", {})
            else ""
        )
        self.text(
            (
                f"共 {len(checks)} 项检查，全部通过。" + scope
                if valid
                else "验证未通过，未验证结果不可作为治理结论。"
            )
            + action
            + "。"
        )
        self.end("completed" if valid else "rejected")

    def finish(self, state):
        """输入已提交的终态，输出最终报告入口和流结束信号。"""
        status = state["status"]
        if self.active:
            self.end(status)
        if status in ("succeeded", "needs_review"):
            self.start("report")
            self.data(
                kind="report" if status == "succeeded" else "review",
                downloads={
                    fmt: f"/api/tasks/{self.task}/report?format={fmt}"
                    for fmt in ("md", "json")
                }
                | (
                    {"xlsx": state["excel_url"]}
                    if status == "succeeded" and state.get("excel_url")
                    else {}
                ),
            )
            self.end()
        self.meta = {}
        self.emit(
            "task.end",
            status=status,
            message="任务已完成"
            if status == "succeeded"
            else "请人工复核，详见诊断说明"
            if status == "needs_review"
            else "任务失败，请查看任务状态。",
        )


async def subscribe(path, after):
    """输入事件文件和断点，输出 SSE 帧。读取端只负责展示，不触发任何模型调用。"""
    yield "retry: 1800\n\n"
    last = time.monotonic()
    with path.open("rb") as stream:
        while True:
            pos = stream.tell()
            line = stream.readline()
            if not line.endswith(b"\n"):
                stream.seek(pos)
                if time.monotonic() - last > 12:
                    yield ": keepalive\n\n"
                    last = time.monotonic()
                await asyncio.sleep(0.04)
                continue
            item = json.loads(line)
            seq, kind = item["event_id"], item["event"]
            if seq > after:
                yield f"id: {seq}\nevent: {kind}\ndata: {line.decode().strip()}\n\n"
                last = time.monotonic()
                if kind == "message.delta":
                    await asyncio.sleep(0.045)
            if kind == "task.end":
                break

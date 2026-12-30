"""将已校验的上传工作表绑定到当前任务，B 直接处理预置与上传两种输入。"""

from collections import Counter
from dataclasses import replace
from functools import partial

from tools.profiler import profile_dataframe
from tools.rule_checks import run_rule_checks
from tools.verifier import verify_result


def totals(issues):
    """输入分组问题，输出各类规则的命中总数。"""
    counts = Counter()
    for item in issues:
        counts[item["issue"]] += item["count"]
    return dict(counts)


def upload_modules(team, table, info, label_column=None):
    """输入已校验的上传表和通用模块，输出本次任务独享的数据源与规则工具。"""
    records = table.records
    prepare = team.prepare_anomaly
    if label_column:
        # 在画像、规则预检及模型分析之前隔离真值，D 的外层接口只在预测完毕后评分。
        i = info["fields"].index(label_column)
        truth = [int(float(row[i])) for _, row in records]
        records = [(n, row[:i] + row[i + 1 :]) for n, row in records]
        info = {
            **info,
            "fields": [k for k in info["fields"] if k != label_column],
            "types": {k: v for k, v in info["types"].items() if k != label_column},
            "columns": info["columns"] - 1,
            "numeric_columns": [
                k for k in info["numeric_columns"] if k != label_column
            ],
        }

        prepare = partial(team.prepare_anomaly, truth=truth)

    info = {
        **info,
        "padding": {k: v for k, v in table.padding.items() if k in info["fields"]},
    }

    def load(uid):
        """输入数据集编号，输出选表时绑定的记录和元数据。"""
        if uid != info["dataset_id"]:
            raise ValueError("数据集编号不一致")
        return records, info

    return replace(
        team,
        source="upload",
        export_table=table,
        load_dataset=load,
        profile_dataframe=team.profile_dataframe
        if team.integrated
        else profile_dataframe,
        run_rule_checks=team.run_rule_checks if team.integrated else run_rule_checks,
        prepare_anomaly=prepare,
        verify_result=team.verify_result if team.integrated else verify_result,
    )

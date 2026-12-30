"""按已验证的行号、字段名和掩码生成三种治理结果，不向模型传递原表副本。"""

import re
from pathlib import Path
from unicodedata import east_asian_width

from agent.excel_copy import with_details
from agent.tabular import MISSING_MARKERS, reserved_role, row_keys
from agent.xlsx import ALERT, FILLED, REVIEW, SCORE, column, workbook
from tools.rule_checks import run_rule_checks


def typed(value, numeric):
    """输入原始单元格和列类型，输出可计算的普通数字或保留前导零、精度和空白的文本。"""
    if not isinstance(value, str) or not numeric:
        return value
    if (
        re.fullmatch(r"-?(0|[1-9]\d{0,14})(\.\d+)?", value)
        and len(value.replace(".", "").lstrip("-")) <= 15
    ):
        number = float(value) if "." in value else int(value)
        return number if str(number) == value else value
    return value


def source(rows, profile, table):
    """输入已分析记录及本任务保留的源表，输出列和原序带源行号的原值。"""
    if table is not None:
        fields = table.fields
        raw = table.originals
    else:
        fields = list(rows[0])
        raw = [(n, [r[k] for k in fields]) for n, r in enumerate(rows, 2)]
    numeric = [
        profile["types"].get(k) in ("integer", "number")
        and reserved_role(k) != "identifier"
        for k in fields
    ]
    records = [
        (n, [typed(v, t) for v, t in zip(values, numeric, strict=True)])
        for n, values in raw
    ]
    return fields, records


def diagnosis(rows, profile, result, fields, records):
    """输入核验通过的问题分组，输出仅在核验命中位置标色的原表。"""
    upload = profile["method"] == "upload"
    ids = [n for n, _ in records] if upload else row_keys(rows, profile)
    positions = {key: i for i, key in enumerate(ids)}
    padding = {}
    for k, item in profile["padding"].items():
        j = fields.index(k)
        hits = [
            ids[i]
            for i, (_, values) in enumerate(records)
            if isinstance(v := values[j], str) and v.strip() and v.strip() != v
        ]
        padding[k] = dict(item, evidence=hits)
    groups = run_rule_checks(rows, dict(profile, padding=padding), limit=None)
    for full, verified in zip(groups, result["issues"], strict=True):
        hits = full["evidence"]
        if len(hits) != verified["count"] or dict(full, evidence=hits[:10]) != verified:
            raise ValueError("诊断明细与验证证据不一致")

        keys = full["field"] if isinstance(full["field"], list) else [full["field"]]
        indices = [fields.index(k) for k in keys]
        for key in hits:
            values = records[positions[key]][1]
            for j in indices:
                if not isinstance(values[j], tuple):
                    values[j] = (values[j], REVIEW)

    def details():
        """输入通过验证的分组，输出每一个命中位置及其原值，不受消息采样上限影响。"""
        for issue in groups:
            field = issue["field"]
            level = {"high": ("高", ALERT), "medium": ("中", REVIEW), "low": "低"}[
                issue["severity"]
            ]
            for key in issue["evidence"]:
                n, values = records[positions[key]]
                if isinstance(field, list):
                    ref, name, value = f"第 {n} 行", "整行（不含行标识）", "重复记录"
                else:
                    pos = fields.index(field)
                    ref, name, value = f"{column(pos + 1)}{n}", field, values[pos][0]
                    if issue.get("rule") == "whitespace" and len(str(value)) <= 32765:
                        value = f"「{value}」"
                    elif value in ("", None):
                        value = "（空白）"
                yield [
                    n,
                    ref,
                    name,
                    issue["description"],
                    value,
                    level,
                    issue["recommended_action"],
                ]

    return [
        (
            "问题明细",
            [
                "源行号",
                "原始数据位置",
                "字段",
                "问题",
                "原值（空白用括号标识）",
                "严重度",
                "核查建议",
            ],
            [12, 17, 26, 26, 34, 12, 48],
            details(),
        )
    ]


def completion(rows, profile, result, fields, records):
    """输入补全矩阵与掩码，输出仅对真实缺失格写入预测值并标色的原表。"""
    controlled = result["mode"] == "controlled_completion"
    selected = result["feature_names"]
    positions = [fields.index(k) for k in selected]
    details = []
    for i, (n, values) in enumerate(records):
        for j, filled in enumerate(result["imputed_mask"][i]):
            if not filled:
                continue
            field, pos = selected[j], positions[j]
            before = values[pos]
            clean = rows[i][1][pos] if profile["method"] == "upload" else rows[i][field]
            ref = f"{column(pos + 1)}{n}"
            prediction = result["prediction"][i][j]
            if controlled:
                # 只对照主动遮蔽的已知值。原表及真实缺失格均不改动。
                if clean:
                    truth = float(clean)
                    details.append(
                        [
                            n,
                            ref,
                            field,
                            truth,
                            (prediction, FILLED),
                            (abs(truth - prediction), SCORE),
                        ]
                    )
                continue
            original = "" if before is None else str(before).strip().lower()
            if clean or (original and original not in MISSING_MARKERS):
                raise ValueError("补全位置覆盖观测值")
            values[pos] = (prediction, FILLED)
            details.append(
                [
                    n,
                    ref,
                    field,
                    before if before not in (None, "") else "（空白）",
                    values[pos],
                    result["method"],
                ]
            )
    if len(details) != result["n_evaluated" if controlled else "imputed_cell_count"]:
        raise ValueError("补全位置与验证数量不一致")
    if controlled:
        return [
            (
                "遮蔽实验对照",
                ["源行号", "原始数据位置", "字段", "真实值", "预测值", "绝对误差"],
                [13, 18, 26, 18, 18, 18],
                details,
            )
        ]
    return [
        (
            "补全明细",
            ["源行号", "补全后位置", "字段", "原值", "补全值（预测）", "补全方法"],
            [13, 16, 22, 18, 20, 24],
            details,
        )
    ]


def width(text):
    """输入显示文本，输出供明细页使用的估计列宽。"""
    return sum(2 if east_asian_width(c) in ("W", "F") else 1 for c in str(text)[:50])


def anomaly(result, fields, records):
    """输入 D 的全量预测和复核证据，输出逐行标记表和按分数降序的清单，仅在原页标色证据格。"""
    items = {item["row_id"]: item for item in result["issues"]}
    positions = {k: i for i, k in enumerate(fields)}
    context = fields[:3]
    widths = [
        min(40, max(12, width(k) + 5, max(width(v[j]) + 3 for _, v in records[:100])))
        for j, k in enumerate(context)
    ]
    tagged, reviews = [], []
    for (n, values), key, pred in zip(
        records, result["row_ids"], result["predictions"], strict=True
    ):
        if pred["row_id"] != key:
            raise ValueError("逐行异常分数与原始行不匹配")
        item = items.get(key)
        high = bool(pred["predicted_label"])
        priority = (
            ("优先复核", ALERT) if high else ("建议复核", REVIEW) if item else "未列入"
        )
        score = (pred["score"], SCORE)
        tagged.append([n, priority, score, pred["predicted_label"], *values[:3]])
        if not item:
            continue
        more = item.get("additional_evidence", [])
        other = "、".join(
            dict.fromkeys(
                x["column"]
                for x in more
                if x.get("column") and x["column"] != item.get("column")
            )
        )
        reviews.append(
            [
                n,
                priority,
                score,
                *values[:3],
                item.get("column"),
                item.get("actual_value"),
                item.get("method"),
                item.get("expected_value"),
                item.get("difference"),
                other,
            ]
        )
        for evidence in [item, *more]:
            pos = positions.get(evidence.get("column"))
            if pos is not None and not isinstance(values[pos], tuple):
                values[pos] = (values[pos], ALERT if high else REVIEW)
    reviews.sort(key=lambda row: -row[2][0])
    return [
        (
            "异常标记",
            ["源行号", "复核优先级", "异常分数", "告警标记", *context],
            [12, 16, 15, 14, *widths],
            tagged,
        ),
        (
            "复核清单",
            [
                "源行号",
                "复核优先级",
                "异常分数",
                *context,
                "主要字段",
                "实测值",
                "检测方法",
                "预期值",
                "差值",
                "其他涉及字段",
            ],
            [12, 16, 15, *widths, 29, 14, 18, 14, 14, 38],
            reviews,
        ),
    ]


def export_result(rows, profile, result, table=None):
    """输入已核验结果、工作行和上传源表，输出二进制 XLSX，不改写任务输入。"""
    if table and (
        [n for n, _ in table.originals] != [n for n, _ in rows]
        or len(rows) != profile["rows"]
    ):
        raise ValueError("源表与治理结果行号不一致，禁止导出")
    data = source(rows, profile, table)
    if result["source"] == "B":
        sheets = diagnosis(rows, profile, result, *data)
    else:
        if result["row_ids"] != row_keys(rows, profile):
            raise ValueError("结果行标识与源数据不一致")
        if result["source"] == "C":
            sheets = completion(rows, profile, result, *data)
        else:
            sheets = anomaly(result, *data)
    fields, records = data
    if table and table.workbook_bytes:
        changes = {
            n: {j: v for j, v in enumerate(values, 1) if isinstance(v, tuple)}
            for n, values in records
        }
        return with_details(
            table.workbook_bytes, sheets, table, {n: v for n, v in changes.items() if v}
        )

    # CSV/TSV 只有数据。保留列名、源行号和文件名，不指定布局、字体及列宽。
    name = (
        table.sheets[table.sheet_index]
        if table and table.sheets
        else Path(profile.get("file") or "Sheet1").stem
    )
    name = re.sub(r"[\\/?*:\[\]\x00-\x1f]", "_", name)[:31].strip("'") or "Sheet1"
    header = table.header if table and table.header else fields
    original = workbook([(name, header, records, table.header_line if table else 1)])
    return with_details(original, sheets)

# D 岗异常检测与结果验证

在仓库根目录使用 Python 3.12 或更高版本运行 `python -m pip install -r requirements-d.txt`。
后端可直接导入 `tools`。如需更换包名，请将整个目录放进后端包，保留内部相对路径。

## A 岗如何调用

**直接检测**时调用 `detect_for_a`。下面假设后端已将用户表格读入 `frame`，A 岗提出了“总金额等于单价乘数量”的候选关系。

```python
from tools import detect_for_a

analysis = {"relationships": [
    {"type": "product", "target": "amount", "features": ["price", "qty"]}
]}
report_json = detect_for_a(frame, analysis, as_json=True)
```

`as_json=True` 返回可直接传给 A 岗的 JSON 字符串，无需再次编码。后端需要按字段读取或框架会自动序列化时，使用默认的 `report = detect_for_a(frame, analysis)` 获取 Python 字典。

**无真实标签时**，成功后从 `report["predictions"]` 读取每行的预测标签和异常分数，`report["metrics"]` 为 `None`（JSON 中为 `null`）。不要把告警率当成准确率。

**有真实异常标签时**，用 `label_column` 显式指定列名。例如 `labeled_frame` 包含名为 `is_anomaly` 的真实标签列。

```python
from tools import detect_for_a

report = detect_for_a(labeled_frame, label_column="is_anomaly")
if report["status"] == "succeeded":
    predictions = report["predictions"]
    metrics = report["metrics"]
```

该列在检测前被移除，完成预测后才用于评估。请确保所有行都有真实标签，正常为 `0`，异常为 `1`，也支持字符串 `"0"`、`"1"` 和布尔值。缺失或非法标签会导致评估报错。不要把业务分类、其他模型的预测或本次复核标记当作真实标签。程序不会按列名猜测真值。

**已有检测结果**时使用下面的方式，整理过程不会重新运行算法。

```python
import json
from tools import format_anomaly_result, run_semantic

result = run_semantic(frame, analysis)  # 已有完整 result 时跳过这一行
report = format_anomaly_result(frame, result)
report_json = json.dumps(report, ensure_ascii=False, allow_nan=False)
```

- 如果检测完成后才获得标签，先按 `row_id` 对齐并保持原始行序，再调用 `format_anomaly_result(labeled_frame, result, label_column="is_anomaly")`。若标签列可能已用于检测，整理函数会拒绝评估，请改用上面的 `detect_for_a` 重新检测。
- `frame` 是 pandas DataFrame，列名为非空且唯一的字符串，`row_id` 是逐行唯一的整数或非空字符串。整理时须传入检测时的原表，保持行序和原值不变。函数核对行号和顺序，不重新验证每个原值。
- `analysis` 可省略。候选关系支持 `sum`、`product`、`upper_bound`、`regression`。没有可用关系时自动沿用纯算法结果。可用 `detect_for_a(frame)` 处理没有语义信息的表。
- `detect_for_a` 与 `run_semantic` 都支持关键字参数 `reference`（对照表）、`schema`（字段角色和业务约束）、`numeric_columns`（显式数值列）。后两项不能同时指定。
- 需要排查细节时可查看原始 `result["semantic"]` 中的 `rows`、`evidence` 和 `log`。报告的统计取自最终复核结果，不能用基础检测的 `result["counts"]` 替代。

## A 岗如何读取报告

先检查 `status == "succeeded"` 且 `verified == True`。前端的**预测异常行数**直接读取 `summary.anomaly_count`，详情读取 `anomalies`。验证通过表示结果通过一致性检查，业务上是否有误仍需核实。

```python
from tools import detect_for_a

report = detect_for_a(frame)
if not report["verified"]:
    raise RuntimeError(report["reason"])

summary = report["summary"]
print(summary["anomaly_count"], f'{summary["anomaly_rate"]:.2%}')
alerts = report["anomalies"]             # 预测异常，按行展示
reviews = report["review_candidates"]    # 普通复核，按行展示
missing = report["missing_values"]       # 缺失位置，按单元格交给补全流程
```

| 字段 | 含义 |
| --- | --- |
| `status`、`verified`、`reason` | 成功时分别为 `succeeded`、`true`、`null`。`needs_review` 表示没有可用的检测方案，`failed` 表示结果验证失败。 |
| `summary.total_rows`、`summary.unflagged_count` | 输入总行数、三张清单中均未出现的行数。 |
| `summary.anomaly_count`、`summary.anomaly_rate` | 预测标签为 1 的行数及其占全部输入行的比例。比例取值为 0 至 1。 |
| `summary.statistical_review_count` | 普通复核行数。预测为 0，但有离群、关系偏差或对照缺口等其他线索。 |
| `summary.missing_rows`、`summary.missing_cells` | 含缺失的去重行数、缺失单元格总数。按检测计划检查空值和非有限数，排除标签、忽略列及自由文本。 |
| `summary.missing_only_count` | 仅有缺失、未进入普通复核或预测异常的行数。 |
| `summary.missing_and_review_count`、`summary.missing_and_anomaly_count` | 缺失与普通复核、缺失与预测异常分别重叠的行数。 |
| `missing_values` | 每个缺失位置一条，例如 `{"row_id": 3016, "column": "Sulfate"}`。同一行缺两列时返回两条。 |
| `review_candidates`、`anomalies` | 两张清单互斥，按输入顺序每行一条，分别对应普通复核与预测异常。主证据和补充证据均排除缺失项。 |
| `predictions` | 每行一个对象，保留 `row_id`、`predicted_label` 和 `score`。成功时长度等于 `total_rows`。 |
| `metrics` | 仅在检测成功且明确提供完整真值时计算。其余情况为 `null`。 |
| `relationships` | `proposed` 和 `accepted` 为提议与采纳的关系数，`fallback` 为回退原因，`checks` 按 `id` 记录各关系的采纳情况。 |
| `relationships.checks[]` | `accepted` 表示是否采纳。可解析时含 `type`、`target`、`features`。采纳后给出可检查行数 `eligible` 和命中行数 `flagged`，拒绝时给出 `reason`。 |

**避免重复计数。** 总行数等于未标记行、仅缺失行、普通复核行和预测异常行四项之和。缺失清单可以和后两项重叠，用 `row_id` 关联。例如[水质样例](../examples/dca-bench/README.md)第 3016 行在 `missing_values` 记录 `Sulfate` 缺失，在 `anomalies` 记录 `ph = 0`，只算一行预测异常。

**接入变更**

`detect_for_a` 和 `format_anomaly_result` 返回相同结构。原来读取 `issues` 的代码请按用途选择上面三张清单。预测异常数从 `summary.alert_count` 改为 `summary.anomaly_count`。普通复核数用 `summary.statistical_review_count`。如需原来 `summary.review_count` 的全部问题行数，可用 `total_rows - unflagged_count`。

当状态为 `needs_review` 或 `failed` 时，`verified` 为 `false`，`reason` 给出原因。除 `total_rows` 外的汇总值、`metrics` 和 `relationships` 均为 `null`，各明细列表为 `[]`。此时不能报告零异常。非法输入、行号错位或复用未通过验证的成功结果可能抛出 `ValueError`，调用方应停止生成结论。

### 预测与评价口径

`predicted_label` 沿用最终告警判定。`score >= 1.0` 时取 `1`，其余取 `0`。仅缺失和普通复核的记录仍为 `0`。分数不代表错误概率。时序等专用流程可能只返回 0 和 1，无法据此比较同类记录的严重程度。

评价时用**全部行**计算混淆矩阵，以异常为正类。指标取值为 0 到 1，分母为零的单项在 JSON 中为 `null`。

| `metrics` 字段 | 含义 | 计算方式 |
| --- | --- | --- |
| `accuracy` | 准确率，全部记录中预测正确的比例 | (TP + TN) / 总行数 |
| `precision` | 精确率，预测异常中真正异常的比例 | TP / (TP + FP) |
| `recall` | 召回率，真实异常中被检出的比例 | TP / (TP + FN) |
| `f1` | 精确率与召回率的调和平均 | 2TP / (2TP + FP + FN) |
| `tp`、`fp`、`tn`、`fn` | 混淆矩阵计数 | 依次为正确告警、误报、正确判为正常、漏报的行数 |

### 单条问题的字段

下面节选一条订单的 `anomalies` 记录。A 岗提出的关系 `h1` 和自动发现的 `relation_1` 都命中同一行。

```json
{
  "row_id": 1018,
  "priority": "high",
  "score": 10.0,
  "source": "semantic",
  "method": "h1",
  "anomaly_type": "formula_violation",
  "column": "amount",
  "actual_value": 450,
  "expected_value": 150.0,
  "difference": 300.0,
  "formula": "price * qty",
  "additional_evidence": [
    {
      "source": "base", "method": "relation_1",
      "anomaly_type": "formula_violation", "column": "amount",
      "actual_value": 450, "expected_value": 150.0,
      "difference": 300.0, "formula": "price * qty"
    }
  ]
}
```

| 字段 | 含义 |
| --- | --- |
| `row_id`、`column` | 原始行号和涉及的字段。只能定位到整行时，`column` 为 `null`。 |
| `priority`、`score` | `high` 表示优先核查，`review` 表示普通复核。分数用于排序，不能解释为错误概率。 |
| `source`、`method` | 证据来源为 `semantic`（A 岗候选关系）、`adaptive`（自适应评分）或 `base`（基础检查）。`method` 标识具体关系、信号或检测方法，可用 `h1` 等编号匹配 `relationships.checks[].id`。 |
| `anomaly_type` | 例如 `formula_violation` 表示公式不一致，`upper_bound` 表示超过上界，`regression_residual` 表示预测偏差。其他类型按具体检查或信号命名，如 `iqr`、`lof`、`cadence`。 |
| `actual_value`、`expected_value` | 实际值与公式结果、预测值或上界。采样间隔检查 `cadence` 的两项值均以分钟为单位。缺失、无穷或没有证据支持的值为 `null`。 |
| `difference`、`formula` | 有可比数值时，差值为实际值减预期值，保留正负号。公式仅供展示，不能执行。无法提供时为 `null`。 |
| `additional_evidence` | 同行其他证据，复用从 `source` 到 `formula` 的字段。自动推断的时间间隔提示与统计告警同时出现时，间隔提示放在这里。 |

对示例行可报告“订单 1018 的金额比单价乘数量的结果高 300”。仅凭这条证据无法判定单价、数量、金额中哪一项录错，也不能直接把金额改成 150。

## Python 文件与职责

下表的路径均相对于 `tools/`。跟读检测流程时，可以从 `run_semantic` 开始。它先调用 `run_adaptive`，后者通过 `run_auto` 完成基础检测和验证，再对适用的记录重新评分。最后，`run_semantic` 检验 A 岗提供的候选关系并生成最终复核清单。

| 文件 | 主要入口 | 作用 |
| --- | --- | --- |
| [`__init__.py`](__init__.py) | `from tools import …` | 集中导出后端常用的特征处理、检测和验证函数。 |
| [`anomaly/__init__.py`](anomaly/__init__.py) | `from tools.anomaly import …` | 导出异常检测子包的函数，便于单独查看字段画像、预览检测计划或分步执行。 |
| [`anomaly/report.py`](anomaly/report.py) | `detect_for_a`、`format_anomaly_result` | 输出逐行预测，分开整理缺失位置、普通复核和预测异常，有真实标签时计算指标，向 A 岗返回字典或 JSON 文本。 |
| [`anomaly/semantic.py`](anomaly/semantic.py) | `run_semantic` | 检验 A 岗提出的求和、乘积、上界和回归关系，记录采纳或拒绝原因，并给出逐行证据。 |
| [`anomaly/adaptive.py`](anomaly/adaptive.py) | `run_adaptive` | 对样本充足的普通数值表，结合字段自身的极端程度和其他字段对它的预测误差，调整复核优先级。 |
| [`anomaly/pipeline.py`](anomaly/pipeline.py) | `run_auto`、`run_detection` | 组织基础检测流程，依次生成计划、执行检测、汇总结果并调用验证器，返回任务状态。 |
| [`anomaly/profile.py`](anomaly/profile.py) | `profile_frame` | 推断字段角色，识别适合分组比较的列、时间轴和采样间隔。 |
| [`anomaly/features.py`](anomaly/features.py) | `prepare_features` | 校验行标识，识别标签和编号等保留字段，对选定的数值列按中位数填补缺失值，保留原行映射。 |
| [`anomaly/relationships.py`](anomaly/relationships.py) | `discover`、`discover_sum` | 从数据中发现倍数、线性、求和、乘积及跨表汇总关系，用独立子集验证候选关系。 |
| [`anomaly/selector.py`](anomaly/selector.py) | `build_detection_plan` | 根据字段画像、可用样本、发现的关系和已声明的业务约束选择检测方法，记录选择及跳过原因。 |
| [`anomaly/scenes.py`](anomaly/scenes.py) | `execute`、`evaluate_method` | 执行计划中的分组、时序、跨表、业务约束等检查，按原行序输出命中标记、证据和执行日志。 |
| [`anomaly/detectors.py`](anomaly/detectors.py) | `run_anomaly` | 校验单个算法的参数，运行孤立森林、局部离群因子（LOF）或 Z-score，输出逐行分数和标记。 |
| [`anomaly/fusion.py`](anomaly/fusion.py) | `fuse` | 合并同类方法的重复命中，结合规则、字段关系和多类算法的一致性，确定优先核查行及原因。 |
| [`verifier.py`](verifier.py) | `verify_result` | 统一验证单算法检测、组合检测、数据补全和问题诊断的结果，返回是否通过、检查明细及失败原因。 |
| [`anomaly/validation.py`](anomaly/validation.py) | `scene_checks` | 由统一验证器调用，从原表重新执行检测，核对行映射、阈值、逐行证据、融合结果和汇总数量。 |

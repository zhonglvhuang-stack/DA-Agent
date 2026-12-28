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

**已有检测结果**时使用下面的方式，整理过程不会重新运行算法。

```python
import json
from tools import format_anomaly_result, run_semantic

result = run_semantic(frame, analysis)  # 已有完整 result 时跳过这一行
report = format_anomaly_result(frame, result)
report_json = json.dumps(report, ensure_ascii=False, allow_nan=False)
```

- `frame` 是 pandas DataFrame，列名为非空且唯一的字符串，`row_id` 是逐行唯一的整数或非空字符串。整理时须传入检测时的原表，保持行序和原值不变。函数核对行号和顺序，不重新验证每个原值。
- `analysis` 可省略。候选关系支持 `sum`、`product`、`upper_bound`、`regression`。没有可用关系时自动沿用纯算法结果。可用 `detect_for_a(frame)` 处理没有语义信息的表。
- `detect_for_a` 与 `run_semantic` 都支持关键字参数 `reference`（对照表）、`schema`（字段角色和业务约束）、`numeric_columns`（显式数值列）。后两项不能同时指定。
- 需要排查细节时可查看原始 `result["semantic"]` 中的 `rows`、`evidence` 和 `log`。报告的统计取自最终复核结果，不能用基础检测的 `result["counts"]` 替代。

## A 岗如何读取报告

先检查 `status == "succeeded"` 且 `verified == True`，再按 `priority` 筛选问题。验证通过表示检测结果通过一致性检查，业务上是否有误仍需核实。

| 字段 | 含义 |
| --- | --- |
| `status`、`verified`、`reason` | 成功时分别为 `succeeded`、`true`、`null`。`needs_review` 表示没有可用的检测方案，`failed` 表示结果验证失败。 |
| `summary.total_rows` | 输入总行数。 |
| `summary.alert_count`、`summary.review_count` | 优先核查行数、全部待复核行数。后者包含前者，两项不能相加。 |
| `relationships` | `proposed` 和 `accepted` 为提议与采纳的关系数，`fallback` 为回退原因，`checks` 按 `id` 记录各关系的采纳情况。 |
| `relationships.checks[]` | `accepted` 表示是否采纳。可解析时含 `type`、`target`、`features`。采纳后给出可检查行数 `eligible` 和命中行数 `flagged`，拒绝时给出 `reason`。 |
| `issues` | 按输入顺序排列，每个待复核的 `row_id` 只出现一次。成功时列表长度等于 `review_count`。 |

当状态为 `needs_review` 或 `failed` 时，`verified` 为 `false`，`reason` 给出原因，两项复核计数和 `relationships` 为 `null`，`issues` 为 `[]`。此时不能报告零异常。非法输入、行号错位或复用未通过验证的成功结果可能抛出 `ValueError`，调用方应停止生成结论。

### 单条问题的字段

下面节选一条订单的 `issues` 记录。A 岗提出的关系 `h1` 和自动发现的 `relation_1` 都命中同一行。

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
| `anomaly_type` | 例如 `formula_violation` 表示公式不一致，`upper_bound` 表示超过上界，`regression_residual` 表示预测偏差，`missing` 表示缺失或非有限值。其他类型按具体检查或信号命名，如 `iqr`、`lof`、`cadence`。 |
| `actual_value`、`expected_value` | 实际值与公式结果、预测值或上界。采样间隔检查 `cadence` 的两项值均以分钟为单位。缺失、无穷或没有证据支持的值为 `null`。 |
| `difference`、`formula` | 有可比数值时，差值为实际值减预期值，保留正负号。公式仅供展示，不能执行。无法提供时为 `null`。 |
| `additional_evidence` | 同行其他证据，复用从 `source` 到 `formula` 的字段。只补充解释，不增加行数。 |

对示例行可报告“订单 1018 的金额比单价乘数量的结果高 300”。仅凭这条证据无法判定单价、数量、金额中哪一项录错，也不能直接把金额改成 150。

## Python 文件与职责

下表的路径均相对于 `tools/`。跟读检测流程时，可以从 `run_semantic` 开始。它先调用 `run_adaptive`，后者通过 `run_auto` 完成基础检测和验证，再对适用的记录重新评分。最后，`run_semantic` 检验 A 岗提供的候选关系并生成最终复核清单。

| 文件 | 主要入口 | 作用 |
| --- | --- | --- |
| [`__init__.py`](__init__.py) | `from tools import …` | 集中导出后端常用的特征处理、检测和验证函数。 |
| [`anomaly/__init__.py`](anomaly/__init__.py) | `from tools.anomaly import …` | 导出异常检测子包的函数，便于单独查看字段画像、预览检测计划或分步执行。 |
| [`anomaly/report.py`](anomaly/report.py) | `detect_for_a`、`format_anomaly_result` | 整理已验证的逐行证据，汇总待复核行，向 A 岗返回字典或 JSON 文本。 |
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

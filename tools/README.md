# D 岗异常检测与结果验证

在仓库根目录使用 Python 3.12 或更高版本运行 `python -m pip install -r requirements-d.txt`。
后端可直接导入 `tools`。如需更换包名，请将整个目录放进后端包，保留内部相对路径。

```python
from tools import run_semantic

def detect(frame, analysis=None):
    result = run_semantic(frame, analysis)
    if result["status"] != "succeeded":
        return result["status"], result["verification"]["reason"]
    return result["status"], result["semantic"]["rows"]
```

- `frame` 是 pandas DataFrame，列名为非空且唯一的字符串。`row_id` 必须逐行唯一，值为整数或非空字符串。非法输入可能抛出 `ValueError`。
- 可选的 `analysis` 是 A 岗提供的字典。`relationships` 列表中每项包含 `target`、`features` 和 `type`，支持 `sum`、`product`、`upper_bound`、`regression`。未提供或没有通过验证的候选关系时沿用自适应算法结果。
- 成功时按原顺序读取 `result["semantic"]["rows"]`。`alert` 表示优先核查，`review` 包含全部待复核行，`score` 用于排序。可从同层的 `log` 和 `evidence` 追溯关系验证与逐行证据。
- `needs_review` 表示没有可用的检测方案，`failed` 表示结果未通过验证。两者都不能当作零异常。

## Python 文件与职责

下表的路径均相对于 `tools/`。跟读检测流程时，可以从 `run_semantic` 开始。它先调用 `run_adaptive`，后者通过 `run_auto` 完成基础检测和验证，再对适用的记录重新评分。最后，`run_semantic` 检验 A 岗提供的候选关系并生成最终复核清单。

| 文件 | 主要入口 | 作用 |
| --- | --- | --- |
| [`__init__.py`](__init__.py) | `from tools import …` | 集中导出后端常用的特征处理、检测和验证函数。 |
| [`anomaly/__init__.py`](anomaly/__init__.py) | `from tools.anomaly import …` | 导出异常检测子包的函数，便于单独查看字段画像、预览检测计划或分步执行。 |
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

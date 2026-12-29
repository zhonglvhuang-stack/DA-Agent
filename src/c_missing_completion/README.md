# C：DCA-Bench 缺失值案例子集与补全实验

## 对应项目要求

C 在五人 Vue 版中的职责是缺失值补全与统一评分。只列出 DCA-Bench 的缺失问题案例还不够：还要实现补全工具和掩码，在已知值上做受控遮蔽，比较均值基线与 TensorLy，并计算 MAE/RMSE。本成果把真实数据问题案例筛选和受控算法实验分开，避免把 issue 发现结果误写成补全准确率或 DCA-Bench 官方分数。

## 新数据集子集

data/dca_missing_cases/ 是从仓库 benchmark/ 下载数据中抽取的 3 个 CSV。来源案例 ID、选择理由、文件大小和 SHA-256 见 data/dca_missing_cases/manifest.json。原始文件按字节复制，不修改源文件。

| DCA 案例 | 文件 | 缺失形态 | 用途 |
|---|---|---|---|
| d566c52d-fcff-4c77-b7ca-87fb5e41bfed | ozone_level.csv | 数值字段以 ? 标记缺失 | 典型可运行补全案例 |
| 21ca944c-cf82-4764-bb2c-4c8db0cee950 | diagnosis-of-covid-19-and-its-clinical-spectrum.csv | 临床字段原生缺失比例很高 | 缺失案例样本；过稀疏，不用于本次评分 |
| 741cf143-3c86-44e9-91e2-bfe502ab6356 | student_performance_prediction.csv | 数值字段有空单元，另有值质量问题 | 缺失案例样本，供后续扩展 |

DCA-Bench 中缺失列、缺失整行、单行格式错误、说明文档缺字段等案例，不是已知数值真值可遮蔽并计算补全误差的样本，不混入数值补全集。印度 COVID 缺失案例在本地下载版本中没有解析出的空/NA 单元；相关记录列在 manifest 的排除项中。

## 当前可运行内容

`completion.py` 提供真实缺失值补全入口和受控遮蔽/评分的底层函数。当前目录没有 `prepare_cases.py`、`run_experiment.py` 或预生成实验结果，因此不要按旧版实验命令引用这些文件，也不要把旧实验指标当作本工作区可复现的成果。数据集子集仅用于展示真实数据缺失案例；下面的接口说明才是当前可调用的补全方式。
## 真实补全模式（供 Agent/后端调用）

### 职责边界

CSV/JSON 的读取、缺失标记解析、字段画像和数值列选择由 B 的 Loader/Profiler 或后端编排层负责。C 的 `complete_missing_values` 不接收文件路径，也不直接读 CSV；它接收内存中的二维数值矩阵和观测掩码，返回补全矩阵、补全位置掩码及结构化验证报告。A 的 Router 在条件满足时调用该工具，E 可使用返回的报告字段展示和导出。

### 上游输入约定

上游需要准备：

- `values`：形状为“行数 × 数值特征数”的二维矩阵，原始缺失值可用 `numpy.nan` 表示。
- `observed_mask`：同形状布尔矩阵，`True` 表示原始值存在且可用于拟合，`False` 表示真实缺失。省略时工具按 `isfinite(values)` 推导。
- `feature_names`：与矩阵列一一对应的数值字段名。
- `row_ids`：与矩阵行一一对应的稳定原始行 ID，不能使用排序/筛选后的临时行号替代。
- 参数：`rank`、`random_state`、`n_iter_max`。首版默认 rank=5、seed=42、最多 250 次迭代。

ID、文本、类别标签等不送入数值矩阵，但上游应保留它们，并通过 `row_ids` 把预测映射回原始记录。工具会拒绝全空行、全空列、错误形状或不合理 rank；这些情况交给人工复核或其他处理流程，不静默生成结果。

### Python 调用示例

下面的示例模拟 Loader 已经解析完成的数据；实际集成时把 `values`、掩码、列名和行 ID 换成 Loader 的真实输出即可：

```python
import json
import numpy as np
from completion import complete_missing_values

values = np.array([
    [1.2, 10.0, np.nan],
    [1.5, 12.0, 5.0],
    [1.8, np.nan, 6.0],
    [2.1, 16.0, 7.0],
    [2.4, 18.0, 8.0],
    [2.7, 20.0, 9.0],
], dtype=float)

result = complete_missing_values(
    values,
    feature_names=["feature_a", "feature_b", "feature_c"],
    row_ids=["r001", "r002", "r003", "r004", "r005", "r006"],
    rank=2,
    random_state=42,
)

completed_matrix = result.completed_values
imputed_cells_mask = result.imputed_mask
report = result.report
report_json = json.dumps(report, ensure_ascii=False, indent=2)
```

在项目根目录运行自己的集成脚本时，建议用 DA 环境，并将 C 模块目录加入 Python 模块搜索路径：

```powershell
$env:PYTHONPATH = "src/c_missing_completion;$env:PYTHONPATH"
conda run -n DA python your_agent_or_test.py
```

然后使用 `from completion import complete_missing_values`。DA 环境需要安装 NumPy 与 TensorLy。

### 返回内容

- `result.completed_values`：与输入同形状的完整数值矩阵。原观测值保持不变，只有 `observed_mask=False` 的位置被写入 TensorLy 预测。
- `result.imputed_mask`：标记工具实际补全的位置，可和原始行 ID、字段名一起生成预测明细。
- `result.report`：可 JSON 序列化的结构化摘要，含状态、模式、方法、形状、参数、缺失数、逐单元预测、验证结果、警告和指标状态。

快速检查返回结果：

```python
assert result.report["status"] == "succeeded"
assert result.report["validation"]["shape_preserved"]
assert result.report["validation"]["observed_values_preserved"]
assert result.report["validation"]["predictions_finite"]
assert result.report["metrics"]["mae"] is None
```

真实缺失点没有真值，因此报告中的 `metrics.mae` 和 `metrics.rmse` 是 `null`，原因字段明确说明无法评分。不要拿模型预测值本身当“正确答案”。如需 MAE/RMSE，另跑受控遮蔽实验：保留隐藏真值作为评价专用数据，确保真值不传入工具，再在遮蔽坐标上评分。

### 报告落地建议

工具返回的是内存数据，不直接写项目报告文件。Agent/报告模块可将 `result.report` 合并到任务状态，使用同一 `task_id` 保存 JSON/Markdown；补全矩阵由后端导出为 CSV/Parquet 等结果文件，原始文件只读保留。报告建议呈现：案例/任务编号、输入文件与哈希、参与字段、方法与参数、缺失数量、输出文件位置、验证状态、指标（真实模式标注“不适用”）和人工复核建议。`imputed_cells` 很大时可另存明细文件，报告只保留数量和文件路径。

## 从 Loader 到报告的完整接入步骤

本节给 A/B/E 联调时使用。数据文件仍由 Loader 读取；下面的 `loaded_df` 表示 Loader 已读取并完成行 ID 保留后的 DataFrame。字段名由画像/规则模块挑选，C 不负责判断业务字段语义。

### 1. 上游准备数值矩阵

```python
import numpy as np
import pandas as pd

# loaded_df 是 B 的 Loader 返回值；row_id 是稳定的原始记录标识。
row_ids = loaded_df["row_id"].tolist()
feature_names = ["WSR0", "WSR1", "T0", "T1"]  # 由上游选出的连续数值字段
numeric_df = loaded_df[feature_names].apply(pd.to_numeric, errors="coerce")
values = numeric_df.to_numpy(dtype=np.float64)
observed_mask = np.isfinite(values)
```

如果源文件用 `?`、`NA` 等非空字符串表示缺失，应在 Loader 读取/标准化阶段统一转成 `NaN`，并在任务日志里记录采用的缺失标记规则。不要把 0 自动当作缺失，除非数据字典明确规定 0 代表缺失。

### 2. 调用 C 的工具

```python
from completion import complete_missing_values

completion = complete_missing_values(
    values,
    observed_mask=observed_mask,
    feature_names=feature_names,
    row_ids=row_ids,
    rank=5,
    random_state=42,
    n_iter_max=250,
)
```

Agent Router 只有在输入是适用的数值矩阵/张量、每行每列至少有观测值、缺失并非整列/整行且参数通过校验时才调用。若工具抛出 `ValueError`，上游应把该任务标为 `needs_review` 或失败并保存原因，不应伪装成成功，也不要自动覆盖原始数据。

### 3. 将结果映射回记录

```python
completed_df = loaded_df.copy()
for column_index, column_name in enumerate(feature_names):
    completed_df[column_name] = completion.completed_values[:, column_index]

# 生产集成中由后端按任务编号指定安全输出目录。
completed_df.to_csv(output_path, index=False, encoding="utf-8-sig")
```

`completed_df` 只写到实验/任务副本。`loaded_df` 和原始文件保持不变。除完整结果表外，可用 `completion.imputed_mask` 导出逐点明细：row_id、字段名、预测值；真实观测值不应列为“被补全”。如果矩阵行列经过筛选/排序，必须使用筛选前保存的 row_id 和字段顺序映射回去。

### 4. 合并任务报告

```python
report = {
    "task_id": task_id,
    "case_id": case_id,
    "input_file": input_file_name,
    "input_sha256": input_sha256,
    "output_file": output_path,
    "tool_result": completion.report,
}
```

将 `report` 保存为任务 JSON；Markdown 由 E/报告模块从同一份 JSON 生成，保证网页、JSON 和 Markdown 使用相同 task_id、参数、状态和计数。不要让 C 工具自行决定项目存储目录或覆盖源文件。

### 5. 验收报告要核对什么

至少核对以下字段：

| 报告项 | 真实补全模式的含义 |
|---|---|
| `status` / `mode` / `method` | succeeded / real_completion / TensorLy CP-ALS |
| `input_shape`、字段名、任务编号 | 说明处理对象，并能关联到输入案例 |
| `missing_cell_count`、`imputed_cell_count` | 原始缺失数量和实际预测数量应一致 |
| `parameters`、`normalization` | 保存 rank、随机种子、迭代上限及标准化方法 |
| `validation` | 形状不变、观测值不变、预测值有限数均为 true 才可通过 |
| `metrics` | MAE/RMSE 为 null，并注明无真实缺失值的 ground truth |
| `warnings` | 明确结果是预测值，提示业务/人工复核 |
| `imputed_cells` 或明细路径 | 能用 row_id + 字段名定位回源记录 |

### 常见问题

- **工具报告“没有缺失值”**：Loader 可能没把 `?`、空串等规范成 NaN，先检查缺失标记处理和 mask。
- **全空行/全空列被拒绝**：TensorLy 没有足够观测值推断这些记录/字段；由上游删除、拆分、规则补全或转人工复核，不能让模型猜测。
- **数值转换后出现 NaN**：可能是文本字段混入特征列或有非法字符；回到画像阶段检查列，不要静默把大量非法值当普通缺失。
- **真实补全报告没有 MAE/RMSE**：这是预期行为。真实缺失值没有可对照真值；要评估方法时使用单独的受控遮蔽任务。
- **TensorLy 结果形状不对或有 Inf/NaN**：工具验证失败，不发布结果，保留失败日志、输入摘要和参数供复测。

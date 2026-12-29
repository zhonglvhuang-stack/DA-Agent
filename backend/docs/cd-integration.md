# DA-Agent · C、D 联调说明

## 代码位置与启动

本次修改在 A 分支完成，基于 C 分支 `08b8692` 和 D 分支 `ced947d`。运行时只需保留 backend 目录及其内部的 tools 和依赖清单。

在 Python 3.12 项目环境中切换到 backend，执行 `python -m pip install -r requirements.txt` 和 `python main.py`。通过 `GET /health` 核对 source 为 integrated。上传任务记录的 source 继续是 upload，具体算法在 result.source 中标记为 C 或 D。demo.py 和未启用集成的测试实例仍用模拟实现。无需数据库迁移。

[main.py](../main.py) 将下列函数直接登记在现有 Modules 中。[tool_router.py](../agent/tool_router.py) 检查计划并调用工具，[workflow.py](../agent/workflow.py) 调用 D 验证并决定继续、发布或转人工复核。电影双列等独立实验继续使用专用验证逻辑。

### 相对组员分支的 Python 改动

- C 的 [completion.py](../tools/completion.py) 增加 prepare_completion。原 run_completion(values, visible_mask, rank, n_iter_max, random_state) 的矩阵计算保留为 _fit_controlled。现在 run_completion 接收 A 的遮蔽副本、可见掩码和参数字典，统一返回可序列化结果。seed 在这里映射到 random_state。直接使用旧矩阵接口的 Python 脚本需要更新，HTTP 请求保持不变。
- D 的 [report.py](../tools/anomaly/report.py) 增加 prepare_anomaly。原 detect_for_a 增加第三个位置参数 params，读取 numeric_columns 和 label_column，保留原来的关键字调用。A 的 run_anomaly 直接绑定此函数。detectors.py 中同名函数仅供 D 内部执行单算法检测。
- D 的 [verifier.py](../tools/verifier.py) 直接接收 A 的 context、result 和 checks，识别实际执行的工具。内部单算法和组合检测仍按 mode 验证。
- [tabular.py](../agent/tabular.py) 统一处理缺失标记、保留列、行号及 DataFrame 构造。D 的 features.py 与 C 和上传预览共用同一份 reserved_role。[datasets.py](../agent/datasets.py) 在请求入队前检查选列、标签与矩阵维度。

| A 岗调用 | 实际工具 | 输入与输出 |
|---|---|---|
| prepare_completion(rows, profile, params) | C 选列与遮蔽 | 返回 MaskedTable 和可见掩码，隐藏真值不会传入拟合 |
| run_completion(masked, mask, params) | C complete_missing_values 或 _fit_controlled | 真实缺失补全或遮蔽实验，返回预测、行列映射、掩码和参数 |
| verify_completion | D verify_result，C calculate_metrics | 重建掩码，检查维度、位置、有限值和可见值。通过后在人工遮蔽位置评分 |
| prepare_anomaly(rows, profile, params) | D prepare_anomaly | 返回 pandas DataFrame 及可选候选关系 |
| run_anomaly(frame, analysis, params) | D detect_for_a | D 内部执行检测、验证和关系复核。返回逐行预测、待复核证据与可选指标 |
| verify_anomaly | D 对完整输出再次校验 | 核对行号、预测标签、分数、待复核集合和计数 |
| verify_rules | D verify_result，原上传规则复算 | 适配列名、文件及源行证据。上传任务额外核对计数与样例 |

## 前端改动

继续用原上传、预览、提交、SSE、结果与下载接口。提交前以最近一次预览的 modes 和 numeric_columns 为准。切换工作表后重置选列和标签。保留原先的诊断模式，增加真实补全、遮蔽实验、异常检测三个操作。选列不传时使用自动选择，传入时应为非空、无重复列名的数组。不要将文本、编号、标签或日期作为补全特征。数值型类别的含义需人工确认，建议在界面让用户核对选列。

以下三个请求使用 POST /api/tasks，替换为实际 dataset_id 和列名。Excel 继续传 sheet_index，可选 model_id。预置 demo_01 仍可按原请求进行遮蔽实验和异常检测。

### 有真实缺失的数值表

~~~json
{"dataset_id":"ds_00000000000000000000000000000000","mode":"completion","goal":"预测缺失读数","params":{"numeric_columns":["x","y"],"rank":1,"seed":42,"n_iter_max":250}}
~~~

上传表不传 missing_rate 时，对真实缺失项进行补全。真实值未知，metrics 为 null。至少 2 行、2 个数值列，选中列必须有缺失。含 ?、NA、N/A、NaN、null 的列，仅在其余值可识别为数值且列名不受保护时才将这些标记视为空。整行或整列无可见值时停止补全。输入文件保持不变。

rank 默认取 5 与矩阵最小维度减 1 的较小值，允许 1 到矩阵最小维度。seed 映射到 C 的 random_state，取 0 至 4294967295 的整数，默认 42。n_iter_max 默认 250，范围 1 至 1000。

### 补全能力评测

~~~json
{"dataset_id":"ds_00000000000000000000000000000000","mode":"completion","goal":"评估遮蔽误差","params":{"missing_rate":0.2,"seed":42}}
~~~

missing_rate 仅允许 0.1、0.2、0.3，必须同时提供 seed。仅对已知值人工遮蔽。n_evaluated、mae、rmse 仅反映人工隐藏的位置。若随机抽样让某行或某列失去所有可见值，转人工复核，可更换种子或选择更多特征。

### 异常检测

~~~json
{"dataset_id":"ds_00000000000000000000000000000000","mode":"anomaly","goal":"核查异常订单","params":{"numeric_columns":["price","qty","amount"],"label_column":"is_anomaly"}}
~~~

无标签时删除 label_column，自动检测可传空对象 {}。只有明确选择真实标签列且全表为 0/1 时才计算 accuracy、precision、recall、f1 和混淆矩阵。标签在画像前隔离，不能同时作为检测字段。零分母指标和缺失指标显示为“不可用”。普通数值统计需要至少 10 行，算法依据可用字段和样本量选择方法。无适用方案时进入 needs_review，禁止显示成零异常。

异常分析可由模型提出 sum、product、upper_bound 或 regression 关系，D 自行检验并记录采纳结果。无关系时使用算法检测。当前接口处理单表，暂未暴露 D 的外部对照表与自定义 schema。

## SSE 与结果读取

保持现有消息名和轮次规则。直接成功时 6 条，先做规则预检再执行时 9 条。只在最后一条消息显示下载按钮。下列路径中的 data 指 message.data 事件内的 data，result 指 GET /api/tasks/{task_id}/result 返回对象中的 result。

- C 执行阶段提供 data.parameters、feature_names、completion_mode 和 metrics。验证通过后展示 data.imputed_cells 前 10 条预测及 data.metrics。完整结果读取 result.prediction、imputed_mask、row_ids、feature_names。真实补全还可读取 result.imputed_cells。按行号及列名定位，勿覆盖原表。
- D 执行阶段提供 data.summary，待验证时仅展示统计。通过后 data.review_rows 提供最多 10 条复核摘要，data.relationships 提供候选关系验证情况。完整结果读取 result.predictions、issues、summary、relationships 和 metrics。alert_count 已包含在 review_count 内，score 是排序分值，不能当概率。保留旧字段 row_ids、labels、scores。多算法没有统一的单算法 threshold。
- 有唯一非空 row_id 的上传表按业务行号映射，其他表按原始文件行号映射。规则检查证据固定为文件源行号。原始行、预测矩阵、逐行分数和标签值不传给模型，报告和结果包含数值信息，只应在受信任的环境中使用。
- 校验参数错误显示 HTTP 422 中的 message 或 detail。运行中需要复核时展示任务 message 和诊断说明，不渲染未通过验证的预测。

运行 `python -m pytest -q tests/test_cd.py` 可在本地验证真实算法、语义关系、证据、评分和 SSE。测试通过本地模型替身验证多轮编排，无外部模型费用。

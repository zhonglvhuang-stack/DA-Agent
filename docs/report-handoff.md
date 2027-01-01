# E 的正式报告与团队数据对接

## 给 A 的接入步骤

入口为 [reports/render.py](../reports/render.py) 中的 `render_report(record)`，仅使用 Python 标准库。它返回 `{"json": str, "md": str}`，已在 A 分支 `e1c8f4b` 的本地副本中通过 `agent.ports.Modules` 验证。JSON 和 Markdown 的明细使用同一份公开快照，渲染器不修改原始任务、写数据库或访问模型。现有 A 服务的配置未更改。

在集成分支合入根目录的 `reports/` 包，确保仓库根目录在 Python 搜索路径中。例如启动目录是 `backend/` 时，可以在启动进程的环境中将仓库根目录加入 `PYTHONPATH`。A 的 `fdbf94a` 在 `backend/main.py` 从 `agent.report` 导入报告函数，内置检测器仍输出旧版 `issues`。若采用 E 的渲染器，请替换相应导入，保留 `TEAM = Modules(..., render_report=render_report, ...)` 的现有绑定。若沿用 A 渲染器，请确保同样保留下述三份清单及分组计数。

```python
from reports.render import render_report
```

`workflow.publish` 继续负责生成状态快照，`store.save` 负责同一次保存，下载接口继续使用 `GET /api/tasks/{task_id}/report?format=json` 及 `format=md`。E 不新增 HTTP 服务。当前线上下载的仍是 A 服务中已入库的报告。

**兼容性注意事项**　A 的模拟测试 `test_full_path` 有一项断言要求整个 JSON 等于原始任务状态。正式渲染器会过滤模型尝试记录、原文和未公开字段，不保证与内部状态逐字段相等。接入正式模块时建议独立核对任务编号、来源、状态、公开结果和两种报告的同源性。保留现有 mock 断言供模拟模块使用。

## 输入与发布边界

| 场景 | 要求与处理 |
| --- | --- |
| 任务 | `task_id`、`status`、`request.mode`，以及 `request.case_id` 或 `request.dataset_id` 二选一。工作表序号从 0 开始。任务信息、画像和结果来源冲突时拒绝生成 |
| 正常完成 | `succeeded`。支持 `diagnose`、`completion`、`anomaly`。展示目标、问题、证据、模型规划、实际调用、算法结果、统一验证与风险提示。来源中的 mock 和 replay 独立标明 |
| 待复核 | `needs_review` 仅返回任务来源、公开诊断说明和问题依据。原始行、补全矩阵、预测值、工具执行日志及效果指标均不发布 |
| 失败或非终态 | 直接拒绝渲染。沿用控制器的状态流转，不生成成功报告 |
| 统一验证 | 算法结果必须有 `verification` 或最后一步 `executions[].verification`，要求 `passed=true` 且 `checks` 非空并逐项为真，最后一轮不能要求继续。规划记录和实际调用分开。Evaluator 结果不决定运行状态 |
| 内容安全 | 仅交接已获授权的公开任务快照。不要向报告传递原始提示、管理员实录、凭据或评测参考答案。文本过滤无法替代上游对业务内容的脱敏 |

## 上传诊断与核查统计

- 上传来源限定为 `source=upload`。匹配文件中的 `missing`、`duplicate`、`type_or_format_error` 和 `iqr_outlier` 保留原始 `evidence`。若证据全部是有效行号且无其他位置标识，公开快照增加按原顺序去重的 `source_lines`。JSON、JSONL、NDJSON 使用导出表的逻辑行号，从 2 开始。格式检查同时保留 `rule`。Markdown 正文和内嵌 JSON 使用同一快照。业务 `row_id` 单独保留。
- 新版 D 的成功结果需要 `status=succeeded`、`verified=true`、全量 `predictions`、`anomalies`、`review_candidates` 和 `missing_values`。允许没有 `source` 标记。摘要应包含 `total_rows`、`anomaly_count` 和 `statistical_review_count`。缺失和未标记小计可从完整清单复算，已给出的小计必须与明细一致。缺失按 `(row_id, column)` 唯一定位，可以与异常、复核交叠。异常与复核主证据、补充证据均按行归属。前端拒绝把不完整的新版清单降级为旧版结果。
- D 提供 `review_count` 时，正式报告验证待核查证据唯一，优先核查与正标签逐行一致，并输出 `ordinary_count = review_count - alert_count`。Markdown 同步展示全表、待核查、优先和普通行数，逐行标明级别。缺少分级数据时仅保留可验证的旧版标记统计。
- 本地用 A 的 `db07718` 订单样例响应核对了七组定位，以及三份已保存的异常检测响应。上线仍需由 A 确认报告入口、检测结果结构并实测下载，已入库的历史报告未改写。

## 对接 C 和 D

- C 分支 `08b8692`。支持 `result` 为 `CompletionResult`、其 `.report` 字典或 `{"report": ...}`。只从报告读取 `imputed_cells[].row_id/column_name/predicted_value`。调用 C 的补全工具时需要显式传原始行标识和列名，C 的位置索引不能作为稳定标识。原生缺失不计算 MAE、RMSE。受控遮蔽时将 `calculate_metrics` 返回的 `n_evaluated/mae/rmse` 合并到 `result.metrics`，没有正分母就不展示误差。不要传入隐藏真值矩阵。
- D 分支 `67e9be4`。接收 `detect_for_a(..., as_json=False)` 的字典，按上面的三份清单核对全表 `predictions` 中的 `row_id/predicted_label/score`。`additional_evidence` 保留为同一行的补充依据。兼容 D 旧版 `issues`、`rows[].label` 和 A 旧版 `row_ids/scores/labels`。
- A 的集成版 C 结果带有 `row_ids`、`feature_names`、`prediction` 和 `imputed_mask`。报告核对矩阵形状与预测位置总数。遮蔽评测以 `metrics.n_evaluated` 为分母，原始缺失位置不参评。
- D 的独立结果须声明真值。`e1c8f4b` 的上传任务也可通过末次调用确认。要求 `request.params.label_column` 与最后一个已验证的 `run_anomaly` 参数一致，`verification.checks.metric_scope` 和其余检查通过，D 返回已验证的成功结果和指标。显式无真值或声明冲突时隐藏效果指标。

## 本地复测

在 E 仓库根目录，用已配好 A 后端依赖的 Python 执行。把路径换成 A 分支副本的实际目录。第一次使用 E 的渲染器，第二次保留 A 原有渲染器。

```powershell
python -B scripts/check_a_integration.py ../DA-Agent-A/backend
python -B scripts/check_a_integration.py ../DA-Agent-A/backend --original
```

脚本使用 FastAPI TestClient、临时文件存储、模拟规划器和真实 C、D 算法，覆盖真实补全、遮蔽评测、带标签和无标签检测、待复核、规则诊断。逐项验证事件序号、终态、下载链接和两种报告的明细。数据只含合成记录，不连接团队 MySQL，不验证外部模型。团队部署需另行核对实际注入和入库下载。

## 本地复测

在仓库根目录执行，使用新的输出目录。输入为已授权的单个任务快照，不能使用评测器答卷、原始提示或单独的 CSV。

```powershell
python.exe -B -X utf8 -m unittest discover -s tests -v
python.exe -B -X utf8 -m reports path/to/task.json .tools/report-preview
```

成功后得到同目录下的 `report.json` 和 `report.md`。工具拒绝覆盖已有输出目录。测试源码见 [test_reports.py](../tests/test_reports.py)。

## B 的真实诊断回放

本轮使用 B 分支 `46b7e95` 的 `src/b_data_diagnosis/handoff_E`。在仓库根目录运行以下命令，最后一个参数替换为 B 的本地交接目录。

```powershell
python.exe -B -X utf8 scripts/prepare_b_handoff.py path/to/handoff_E
```

[本地准备脚本](../scripts/prepare_b_handoff.py) 校验同一案例的画像、问题清单与完整 CSV，检查源文件、列、行数、各列缺失量、重复标识及证据映射。生成 `.tools/b-handoff.json`，不会修改 B 的文件。Vite 开发模式只允许本机同源读取该文件。也可通过「读取交接文件」在浏览器内导入，手动读取的内容不会发送至 A。单文件离线版与公开演示构建不提供该入口。

- 打开[本地画像](http://localhost:5173/profile?source=b)，选择已准备的案例，核对字段、行数和缺失量。
- 进入[本地诊断](http://localhost:5173/diagnosis?source=b)，检查问题清单和重复组的原始记录。
- 在「字段画像」点击分布图例可进入对应问题清单。按文件与稳定 `row_id` 查找原行，`source_lines` 单独显示。多次引用同一行不等于多条不同记录，示例条数也不能代替实际缺失总数。这里展示的是 B 提供的规则检查结果，不能用于推断智能体基准成绩。

前端复测见 [handoff.spec.ts](../frontend/tests/handoff.spec.ts)。真实输入、缓存、报告样本与本机验收截图均留在 Git 忽略目录。

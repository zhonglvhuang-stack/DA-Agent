# B 数据读取、画像与规则检查接入说明

原始实现来自 B 分支 [49312f1](https://github.com/zhonglvhuang-stack/DA-Agent/tree/49312f15dd1894037f35a159fd92b275d1a57c53/src/b_data_diagnosis)。A 在 `main.py` 直接注册以下函数。B 的离线批处理、基线推理结果、下载脚本和 117 个案例清单不参与在线任务，目录不会因为存在画像文件就把缺少原件的案例标为可执行。

## 兼容改动

| 文件 | 适配内容 |
| --- | --- |
| [tools/loader.py](../tools/loader.py) | 将 B 的清单与文件读取改为 `list_cases()`、`load_dataset(case_id)`。从 A 的 fixtures/cases.csv 限定可读文件。上传复用 A 文件完整性校验、大小限制和选表后的记录，支持 CSV、TSV、XLSX、XLS。B 内部使用表索引定位证据 |
| [tools/profiler.py](../tools/profiler.py) | 改为 `profile_dataframe(rows, meta)`。同时提供 A 的 rows、fields、missing、duplicates 和 B 的逐列统计、缺失率、重复组与数值分布。省略文本样例、原始高频值。任务和报告由 A 统一存储 |
| [tools/rule_checks.py](../tools/rule_checks.py) | 改为 `run_rule_checks(rows, profile)`。同一条结果同时含 A 的 issue 与 B 的 issue_type。按字段和子规则统计，保留严重等级、说明、复核建议以及最多 10 个行标识。count 始终是完整命中数 |
| [agent/tabular.py](../agent/tabular.py)、[agent/upload_tools.py](../agent/upload_tools.py) | 读取时先记录首尾空白的次数和源行号，再按原策略清理文本。选定真值列后，在画像前剔除该列及其空白证据。移除旧上传诊断算法，沿用已有上传和预览接口 |
| [agent/analysis.py](../agent/analysis.py)、[agent/planner.py](../agent/planner.py) | 让异常日期、混合数值、首尾空白进入模型可引用的候选证据。外发使用允许字段清单，不传 B 的原值样例 |
| [agent/tool_router.py](../agent/tool_router.py)、[tools/verifier.py](../tools/verifier.py) | 规则结果标记 source=B。D 检查字段、文件、行号和分组计数，并用原始记录及清理时保留的摘要重跑规则核对。验证通过表示证据可复现，业务含义仍需确认 |
| [agent/messages.py](../agent/messages.py) | 复用原 SSE 事件。画像增加 columns、missing_summary、missing_cells、duplicate_summary、numeric_summary、format_checks。执行卡片的 groups 返回规则分组，验证卡片独立展示检查结果 |

## 结果口径

| issue | issue_type | 统计口径 |
| --- | --- | --- |
| missing | missing_values | 缺失单元格数，missing_rate 为 0 到 1 的比例 |
| duplicate | duplicate_rows | 每组首次出现之后的记录条数。duplicate_summary.duplicate_rows 统计所有涉及重复的行，duplicate_groups 为组数。除仅有一列 row_id 的情况，判重排除 row_id |
| type_or_format_error | type_or_format_error | 按子规则分别统计命中次数。rule 可为 mixed_numeric、invalid_date、whitespace。同一单元格可能命中多条规则 |
| iqr_outlier | numeric_outlier | 超出 1.5 倍四分位距围栏的可疑单元格。B 原版至少 8 个有效值，当前沿用 A 的至少 4 个。仅一两种取值、四分位距为零或范围过大时跳过。混合文本列至少八成可转数值时，使用可解析部分检查 |

预置案例保留原 row_id。上传表的 evidence 为源文件物理行号，包含表头及空行对行号的影响。业务 row_id 保留在上传列中，C/D 继续按既有规则选用行标识。原始文件不会被改写。首尾全为空白的单元格按缺失统计。数字编码、分档类别和业务特殊日期仍须人工复核，禁止仅凭规则命中直接覆盖数据。

## 联调复现

1. 使用 [测试代码](../tests/test_b.py) 中的 `sample_orders()` 生成模拟订单 CSV，文件名为 `orders.csv`。请求 `POST /api/datasets/upload`，表单字段名为 file。样例仅用于测试，没有新增预置案例。
2. 请求 `POST /api/tasks`，传入返回的 dataset_id、mode 为 diagnose、goal 为“检查四类数据质量问题”。在线模型可能产生调用费用。
3. 订阅 `GET /api/tasks/{task_id}/stream`。终态通过 `/result` 查看 profile、result.issues 和 executions 中的 verification。
4. 预期 10 行 5 列。金额缺失在第 4 行，重复涉及第 5、6 行，多出 1 行。第 7 行首尾空白，第 8 行金额混入文本，第 9 行日期非法。第 10、11 行各有一个可疑离群值。核对时按文件行号定位。

离线回归在 backend 目录运行 `python -m pytest -q tests/test_b.py tests/test_datasets.py tests/test_cd.py`。无需新建数据库表或更改前端请求参数。

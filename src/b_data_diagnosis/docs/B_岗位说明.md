# B 岗 · 数据诊断与基线推理

> 依据：《数据治理智能体五人分工与14天工程开发计划_Vue版》＋《数据治理智能体14天学生可执行开发手册_详细版》

## 1. 职责（原文）

> **B 数据诊断与基线推理**：维护唯一的案例清单，从真实文件找证据，运行原始基线。评分交给 C，系统测试交给 D。

要学的技术与上手练习：

- **数据读取**：用 pandas 读 CSV 与 JSON，练习保留原始行标识，统计缺失、重复、字段类型、分位数与极值。
- **证据定位**：实现缺失、重复、类型或格式、数值离群四类检查。练习从一条问题反查字段和原始记录。
- **基线运行**：阅读 DCA-Bench 的 Curator 示例，固定案例和提示等级运行一次，保存命令、模型与原始输出。

个人交付（原文）：

> `tools/loader.py`、`profiler.py`、`rule_checks.py`、案例筛选表和基线目录。每条可定位问题能查回原件，参考答案只送评分端。

## 2. 已经交付的代码（本目录）

| 文件 | 作用 |
|---|---|
| `tools/loader.py` | 读 cases.csv；读 CSV/JSON；加稳定 `row_id`；返回 meta（大小、sha256、编码、行列数）；错误码 |
| `tools/profiler.py` | `profile_dataframe(df, file_name)` → 画像 dict（可直接写 profile.json） |
| `tools/rule_checks.py` | `run_rule_checks(df, profile)` → 问题清单（四类检查，每条带 evidence） |
| `tools/cli.py` | 命令行：`python -m tools.cli diagnose <文件>` |
| `tests/` | 19 个 unittest 单测（合成样例，已全部通过） |
| `reports/*.json` | 用合成样例跑出来的样例输出 |
| `data/cases/cases.csv` | **唯一的案例清单**（目前只有表头，等 DCA-Bench 数据到位后填） |
| `benchmark/baseline/` | 基线运行记录模板与操作步骤 |

## 3. 给 A / E 的接口（函数签名）

```python
from tools.loader import load_table, load_registry, get_case, load_case, LoadError
from tools.profiler import profile_dataframe
from tools.rule_checks import run_rule_checks, summarize_issues
```

### 3.1 `load_table(path) -> (df, meta)`

- `df`：第一列是 `row_id`（1 起，按原始文件行序，不随排序/过滤变化）
- `meta`：`file, format, size_bytes, sha256, encoding, row_count, column_count, loaded_at`
- 失败抛 `LoadError`：`code` ∈ FILE_NOT_FOUND / UNSUPPORTED_FORMAT / EMPTY_FILE /
  CSV_PARSE_ERROR / JSON_PARSE_ERROR / ENCODING_ERROR / UNSUPPORTED_JSON_SHAPE

### 3.2 案例清单 `load_registry()` / `get_case(case_id)` / `load_case(case_id)`

`data/cases/cases.csv` 的列：

```
case_id, case_name, platform, source_url, license, case_dir, files,
available_modes, priority, status, notes
```

- `files` 用英文分号 `;` 分隔（如 `data.csv;README.md`）
- `available_modes` 取值：`diagnose;completion;anomaly`
- `priority`：`main` / `backup` / `candidate`；`status`：`selected` / `candidate` / `rejected`
- `load_case(case_id)` 返回 `{"case":…, "files":[{file,df,meta}], "errors":[…]}`；
  读不了的文件进 `errors`，不中断其它文件

### 3.3 `profile_dataframe(df, file_name, case_id=None) -> dict`

顶层字段：

```
profile_version, case_id, file, generated_at,
row_count, column_count, missing_cells,
columns:   [{name, kind, dtype, non_null, null_count, null_rate, unique_count,
             example_values, (numeric: min/max/mean/std; text: text_len_min/max, top_values)}],
missing_summary:   {列名: {null_count, null_rate, row_ids_sample}},
duplicate_summary: {duplicate_rows, duplicate_groups, row_ids, groups},
numeric_summary:   {列名: {count,min,q1,median,q3,max,mean,std}}
```

### 3.4 `run_rule_checks(df, profile=None, file_name=None) -> list[dict]`

每条问题：

```json
{
  "issue_id": "ISS-0001",
  "issue_type": "missing_values | duplicate_rows | type_or_format_error | numeric_outlier",
  "severity": "high | medium | low",
  "description": "字段「amount」有 1 个缺失值（缺失率 10.00%）",
  "evidence": {"file": "xxx.csv", "column": "amount", "row_ids": [3], "observed_value": null},
  "confidence": 1.0,
  "recommended_action": "先核对缺失原因与业务含义……",
  "missing_count": 1, "missing_rate": 0.1
}
```

`evidence.file / column / row_ids / observed_value` 四个字段**永远都有值**（证据完整率 100%）。
`summarize_issues(issues)` → `{"total", "by_type", "by_severity"}`。

四类检查的判定规则（写报告时要写清楚）：

| issue_type | 规则 |
|---|---|
| `missing_values` | 每个有缺失的列一条；severity：缺失率 ≥30% high，≥5% medium，否则 low |
| `duplicate_rows` | 除 row_id 外整行完全相同（按组列出 row_ids） |
| `type_or_format_error` | ① 文本列里 ≥50% 可转数值、但不是全部（如 `abc`）；② 日期列（列名含 date/time/日期 或 ≥60% 像日期）解析失败；③ 文本首尾有空格 |
| `numeric_outlier` | 数值列（或可转数值比例 ≥80% 的文本列），n≥8 且 IQR>0，落在 `[Q1−1.5·IQR, Q3+1.5·IQR]` 之外 → 仅“可疑”，必须人工复核 |

## 4. 怎么跑

在 `data-governance-agent/` 目录下：

```bash
# 全部单测（19 个，unittest，不需要 pytest）
python -m unittest discover -s tests -v

# 命令行：加载 → 画像 → 四类检查，输出到 reports/
python -m tools.cli diagnose tests/fixtures/demo_quality_issues.csv
python -m tools.cli diagnose tests/fixtures/demo_clean.json
```

样例输出（合成数据，**不是 Benchmark 成绩**）：

```
demo_quality_issues.csv：10 行 × 5 列，共 7 条问题
  missing_values 1 | duplicate_rows 1 | type_or_format_error 3 | numeric_outlier 2
demo_clean.json：8 行 × 4 列，0 条问题（干净对照）
```

## 5. 验收指标（手册原文目标）与当前状态

| 指标 | 目标 | 当前 |
|---|---|---|
| 解析成功率（预先列出的文件） | ≥95% | **尚未测**（没有 DCA-Bench 数据）；合成样例：CSV、JSON 成功，.txt 被正确拒绝 |
| 画像字段覆盖率 | ≥90% | 合成样例上 100%（字段：行/列/类型/缺失/重复/数值分布） |
| 四类质量检查 | 4 类 | ✅ 4 类已实现，19 单测通过 |
| 问题类型识别准确率（带标注测试集） | ≥85% | **尚未测**（合成样例上的 7 条与人工预期一致，可作冒烟；不能当正式成绩） |
| 证据字段完整率 | ≥90% | 100%（代码强制 file/column/row_ids/observed_value） |
| 基线推理 | 跑通一例 | ⛔ 未开始——缺 DCA-Bench 仓库和 API |

> 记住手册的红线：**目标不是成果**。上表“尚未测/未开始”要如实写进记录，不得改成达标。

## 6. 数据到位后要做的事（第 1–2 天）

1. 克隆官方仓库（外网）：
   `git clone https://github.com/TRAIS-Lab/dca-bench.git dca-bench`
   仓库里的 `benchmark/task_meta.json` 有 `id`、`hints`（4 档）等元数据；
   官网：huggingface.co/datasets/trais-lab/DCA-Bench 。
2. 按官方 README 建环境（DCA-Bench 依赖若与主环境冲突，单独一个环境，别硬合）。
3. 读 `task_meta.json`，挑 **10 个候选案例**，逐条填 `data/cases/cases.csv`（id、名称、平台、来源 URL、许可、目录、文件、可用模式），再选主案例 / 备选案例。**不能只看文件名**，要看元数据、文件、Hint 和问题类型。
4. 把案例文件复制到 `data/raw/<case_dir>/`（只读目录）。
5. 跑 `python -m tools.cli diagnose data/raw/<case_dir>/<file>.csv`，看真实画像与规则问题；
   对每条问题抽查能否按 `row_ids` 回到原文件的那一行。
6. 跑 Baseline：见 `benchmark/baseline/README.md`，把命令、模型、Hint、原始输出存进
   `benchmark/baseline/`，并填 `baseline_run_record.md`。
7. 把 `reports/` 里的真实输出交给 A（接进 API）和 E（展示画像/证据），给 D 一份正确+错误样例用于验证器回归。

## 7. 已知限制

- 目前**没有 DCA-Bench 数据、没有外网**：`data/raw/` 是空的，`cases.csv` 只有表头；
  仓库里所有样例输出均来自 `tests/fixtures/` 的**合成数据**，必须标注“样例，不计分”。
- 未接大模型：B 岗不做 LLM 调用（由 A 负责），本工具全部是确定性 Python 统计。
- `numeric_outlier` 是统计可疑标记，不是“错误”；报告中必须写“转人工复核”。
- JSON 只支持 UTF-8；CSV 支持 utf-8-sig / utf-8 / gb18030。

# B → E 对接材料（数据侧）

生成日期：2026-12-28　|　B 岗：数据诊断与基线推理
对应 E 的《需要向 B 获取的材料》四项：案例清单、数据样例、数据画像 JSON、问题清单与证据 JSON。
所有内容来自 **DCA-Bench 真实数据 + B 岗 `tools/` 的真实运行输出**（非编造、非模拟）。

## 文件一览

| 文件 | 对应需求 | 内容 |
|---|---|---|
| `01_主备案例清单.csv` | ① 案例清单 | main + backup 两行，7 个建议字段 + 附加字段 |
| `02_主案例数据_FIFA_2018_Stats_with_row_id.csv` | ② 数据样例（主案例） | 128 行 × 28 列（row_id + 27 原字段） |
| `02_主案例数据_FIFA_2018_Stats_前20行.csv` | ② 数据预览用 | 前 20 行（row_id 1–20） |
| `02_字段字典_FIFA_2018_Stats.csv` | ② 字段含义/类型/单位 | 27 个字段逐列说明 |
| `02b_四类问题样例数据_loan_test_with_row_id.csv` | ② 四类问题演示 | 367 行 × 12 列，同一文件命中四类问题 |
| `02b_字段字典_loan_test.csv` | ② 字段说明 | 11 个字段（按列名推断） |
| `03_profile_FIFA_2018_Stats.json` | ③ 数据画像 | 主案例真实 profile 输出 |
| `03_profile_loan_test.json` | ③ 数据画像 | 四类样例数据 profile |
| `04_issues_FIFA_2018_Stats.json` | ④ 问题清单 | 主案例真实输出（12 条） |
| `04_issues_loan_test.json` | ④ 问题清单 | 四类样例真实输出（10 条） |
| `04_四类问题各一条.json` | ④ 四类 + 复核 | 四类各 1 条 + 1 条需人工复核示例 |

---

## ① 案例清单 `01_主备案例清单.csv`

| 字段 | 含义 |
|---|---|
| `case_id` | 唯一案例编号（DCA-Bench 原始 UUID，全小写带连字符） |
| `name` | 案例名称（DCA-Bench 原始 title，英文） |
| `file` | 主数据文件名（前端预览用这个文件） |
| `source` | 来源（平台 + 原始 Kaggle 讨论链接） |
| `license` | 使用许可：`平台许可 / 数据集许可` |
| `modes` | 支持的模式，分号分隔：`diagnose;completion;anomaly` |
| `reason` | 不支持某模式的原因（两个案例都支持 3 种模式 → 为空） |
| `platform` `priority` `all_files` `n_rows` `n_cols` | 附加：平台 / main 或 backup / 该案例全部文件 / 行数 / 列数 |

`modes` 机器码 ↔ 前端中文：

| 机器码 | 中文显示 |
|---|---|
| `diagnose` | 诊断（真实诊断） |
| `completion` | 补全实验 |
| `anomaly` | 异常检测实验 |

| | case_id | name | file | 规模 |
|---|---|---|---|---|
| **main** | `40c5354a-bfa4-4ea4-a21b-0ad676278821` | typo at rows 17, 18 | FIFA_2018_Stats.csv | 128 × 27 |
| **backup** | `11697dfd-7492-4635-aee2-43ce574009d1` | Duplicate values | survey_lung_cancer.csv | 309 × 16 |

（另外 8 个候选案例不在本清单，见 `data/cases/cases.csv`。）

---

## ② 数据样例

### 2.1 主案例：`FIFA_2018_Stats.csv`（128 行 × 27 列）

- 数据来源：DCA-Bench 案例 `40c5354a…`，公开的 2018 世界杯比赛技术统计。
- **脱敏**：该数据是公开的球队/比赛统计，不含姓名、电话、证件号等个人身份信息，**未做修改**（原样 DCA-Bench 文件）。
- 文件 `02_主案例数据_FIFA_2018_Stats_with_row_id.csv` = 原文件 + 第一列 `row_id`（其余 27 列原样）。
- `02_主案例数据_FIFA_2018_Stats_前20行.csv` = 上面文件的前 20 行，适合前端先接。
- 字段字典见 `02_字段字典_FIFA_2018_Stats.csv`（列：字段名 / 数据类型 / 单位 / 含义 / 依据 / 缺失数 / 缺失率 / 示例值）。
  - 其中 23 个字段的说明来自案例自带的 `datacard.md`；
  - 最后 4 个（`PSO`、`Goals in PSO`、`Own goals`、`Own goal Time`）datacard 没写 → 标注 **“推断（datacard 未说明）”**，请勿当权威说明。
  - 例：`Date` 是文本 `DD-MM-YYYY`（不是 ISO）；`1st Goal` 是浮点（分钟，可空）；`Distance Covered (Kms)` 单位 km。

**空值如何表示**

- CSV 里：空单元格（两个逗号之间什么都没有）→ pandas 读入为 `NaN`（缺失）。主案例里 `1st Goal`、`Own goals`、`Own goal Time` 3 列有空。
- JSON 输出里：`null`（例：`evidence.observed_value: null`）。
- `missing_summary.*.null_count` 是缺失个数，`null_rate` 是比例（0–1）。
- 不要用 0 当缺失；我们的工具也不把缺失填 0。

**row_id 对应规则（重要）**

1. `row_id` 不是原始列，是 `tools/loader.load_table()` 读文件时**加在第一列的整数**：1 起，按原文件的数据行顺序。
2. CSV：表头占第 1 行，**CSV 第 2 行 ↔ row_id 1**，最后一行 ↔ row_id = 行数(128)。（按数据行序号，不按物理行号；有跨行字段时以 row_id 为准。）
3. JSON：数组里第 i 条记录的 row_id = i（1 起）。
4. 之后无论排序、过滤、抽样，row_id 跟着这条记录走，**永远用它回查原始记录**（问题定位、异常点、图表联动都靠它）。
5. 示例：`row_id = 1` → Date `14-06-2018`、Team `Russia`、Opponent `Saudi Arabia`、Goal Scored `5`。
6. `profile.missing_summary.*.row_ids_sample`、`profile.duplicate_summary.row_ids`、`issue.evidence.row_ids` 全部是同一套 `row_id`。

### 2.2 四类问题样例数据：`loan_test.csv`（367 行 × 11 列）

主案例 FIFA 的规则检查只命中 **缺失 + 离群** 两类（官方问题是 typo，不在四类规则里）。
如果你要一个**同时包含四类问题**的真实文件来做页面联调，用这份：

- `02b_四类问题样例数据_loan_test_with_row_id.csv`（367 行，含 row_id）
- 来源：DCA-Bench 案例 `45d16eed-b776-464b-9a11-9cc5437f4936`（Kaggle《Absence of target variable in test set》）
- 该文件命中四类：`missing_values`（5 个字段有缺失）、`duplicate_rows`（row_id 39 与 196 完全相同）、
  `type_or_format_error`（`Dependents` 列混有 `"3+"` 这类字符串）、`numeric_outlier`（3 个数值字段）
- 字段字典 `02b_字段字典_loan_test.csv`：**该案例 readme 没有字段说明 → 含义均“按列名推断”**，请勿当权威。
  金额类单位数据里没写 → 标“未说明”。

---

## ③ 数据画像 `03_profile_*.json`

**顶层字段**（实际输出）：

| 字段 | 含义 |
|---|---|
| `profile_version` | 版本，`"1.0"` |
| `case_id` / `file` / `generated_at` | 案例编号 / 文件名 / 生成时间 |
| `row_count` / `column_count` | 行数 / 列数（不含 row_id） |
| `missing_cells` | 全表缺失单元格总数 |
| `columns[]` | 每列一条：`name` `kind`(numeric/text) `dtype` `non_null` `null_count` `null_rate` `unique_count` `example_values`；数值列另有 `min` `max` `mean` `std`；文本列另有 `text_len_min/max`、`top_values`；也带 missing 列 |
| `missing_summary` | `{列名: {null_count, null_rate, row_ids_sample}}`（最多 20 个 row_id） |
| `duplicate_summary` | `{duplicate_rows, duplicate_groups, row_ids, groups}` |
| `numeric_summary` | `{列名: {count, min, q1, median, q3, max, mean, std}}` |
| `size_bytes` `sha256` `format` `encoding` | 文件元信息 |

**对照你建议的字段名**（名字不同，含义相同）：

| 你建议的字段 | 我们的实际字段 |
|---|---|
| `row_count` / `column_count` | 同名 |
| `duplicate_count` | `duplicate_summary.duplicate_rows`（另有 `.duplicate_groups`、`.row_ids`、`.groups`） |
| `columns[].missing_count` | `columns[].null_count` |
| `columns[].missing_rate` | `columns[].null_rate`（0–1） |
| `columns[].min / max / mean` | 同名（数值列有） |
| `columns[].dtype` | 同名（pandas dtype：`int64` `float64` `str`） |
| `columns[].name` | 同名 |

主案例数字：`row_count=128`、`column_count=27`、`duplicate_rows=0`、`missing_cells=266`；
缺失列：`1st Goal` 34（26.56%）、`Own goals` 116（90.62%）、`Own goal Time` 116。

---

## ④ 问题清单与证据 `04_issues_*.json`

顶层结构：

```json
{"case_id": "...", "file": "loan_test.csv", "issues": [ ... ],
 "summary": {"total": 10, "by_type": {...}, "by_severity": {...}}}
```

**每条 issue 的字段**（B 岗实际输出，前端可直接用）：

| 字段 | 类型 | 说明 |
|---|---|---|
| `issue_id` | str | 一次运行内唯一，`ISS-0001` 起 |
| `issue_type` | str | 四类之一：`missing_values` `duplicate_rows` `type_or_format_error` `numeric_outlier` |
| `severity` | str | `high` / `medium` / `low` |
| `description` | str | 中文描述（含字段、数量、比例） |
| `evidence` | dict | **必有**：`file`（文件名）`column`（字段，整行重复时是 `"(整行)"`）`row_ids`（原始 row_id 数组）`observed_value`（缺失为 null；离群为数值数组；重复为 {groups,duplicate_rows}） |
| `confidence` | float | 0–1（规则类：缺失/重复 1.0，类型格式 0.8–0.9，离群 0.75） |
| `recommended_action` | str | 建议（你的 `suggestion`） |
| 附加字段 | — | 不同类型的补充：missing 有 `missing_count`/`missing_rate`；outlier 有 `stats{q1,q3,iqr,lower,upper,outlier_count}`；duplicate 有 `duplicate_groups` |

`issue_type` ↔ 中文：

| 机器码 | 中文 |
|---|---|
| `missing_values` | 缺失值 |
| `duplicate_rows` | 重复行 |
| `type_or_format_error` | 类型或格式错误 |
| `numeric_outlier` | 数值离群（仅“可疑”，必须人工复核） |

注意：`evidence.row_ids` **最多列 20 个**（截断）；完整数量看 `missing_count` / description / `stats.outlier_count`。
`evidence.file` 是文件名（不是完整路径）。

### 两份真实输出 + 四类各一条

- `04_issues_FIFA_2018_Stats.json`：主案例 **12 条** = `missing_values` 3 + `numeric_outlier` 9（无重复、无类型格式）
- `04_issues_loan_test.json`：四类样例 **10 条** = 缺失 5 + 重复 1 + 类型格式 1 + 离群 3
- `04_四类问题各一条.json`：`issues` 数组里依次是
  1. `ISS-0001` missing_values（Gender，row_ids [23, 52, 107, 139, 210…]）
  2. `ISS-0006` duplicate_rows（(整行)，row_ids [39, 196]）
  3. `ISS-0007` type_or_format_error（Dependents，含 "3+" 的行）
  4. `ISS-0008` numeric_outlier（Applicant_Income，row_ids [82, 144, 280, 273, 264…]，confidence 0.75）
  - `needs_human_review_example`：主案例 `ISS-0004` numeric_outlier（Goal Scored，confidence 0.75，recommended_action 写“仅标记为可疑记录，转人工复核；不要直接删除或截断”）

### “证据不足、需要人工复核”的案例怎么来

- B 岗的四类规则每条都有可核对的 evidence（文件/字段/row_id/观测值），**不会产出没证据的结论**。
- 离群类（`numeric_outlier`）本身只是“疑似”，confidence 0.75，建议人工复核 → 上面 `needs_human_review_example` 就是这种。
- 真正“证据不足 → 标 needs_review”的结论主要来自 **A 的 LLM 分析层（Issue Analyzer）**：那部分需要 A 输出时加 `needs_review: true` / 原因字段。B 侧可以先按 `confidence < 1` + `recommended_action` 含“人工复核”来显示提示。

---

## 补充

- 主案例的官方问题是 **typo at rows 17, 18**（wrong-value 类）——**不在 B 岗四类规则里**，所以 `04_issues_FIFA_2018_Stats.json` 里看不到它；它属于 A 的 LLM 分析。
- 数据是 DCA-Bench 原始文件，未修改（sha256 见 profile）。
- 想看字段细节/原始数据：直接打开上述 CSV。若希望字段名改成中文别名或把 schema 改成你建议的字段名，告诉我即可。

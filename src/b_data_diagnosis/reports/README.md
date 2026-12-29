# reports/

这里的 JSON 是用 `tests/fixtures/` 的**合成数据**跑出来的样例输出，用于给 A/E 看结构、
用于单测冒烟。

- `demo_quality_issues_profile.json` / `demo_quality_issues_issues.json`
  —— 故意造了 7 个问题的 10 行订单表（1 缺失、1 组重复、3 个类型/格式、2 个离群）
- `demo_clean_profile.json` / `demo_clean_issues.json`
  —— 干净对照，0 条问题

> ⚠️ 这些不是 DCA-Bench 任何案例的结果，不能写进 Benchmark 成绩。
> 真实案例输出请写到 `reports/<case_id>_*.json`，并在报告里注明 case_id。

## 真实 DCA-Bench 数据画像（117 个本机可运行 case）

- `reports/profiles/<Platform>/<case_id>/<file>.profile.json`：每文件一份画像 JSON（由
  `scripts/profile_all_cases.py` 调用 `tools/loader.py` + `tools/profiler.py` 生成，不经过大模型）
- `reports/profiles/summary.md`：117 个 case 的画像汇总报告
- `reports/profiles/summary_cases.csv` / `summary_files.csv`：逐 case / 逐文件汇总表
- `reports/profiles/summary.json`：机器可读总览
- 口径：142 个表格文件中 132 个全量精确画像、10 个超大文件为 5000 行均匀随机抽样
  （`profile_scope=sample`，已显式标注）；116 个非表格文件不生成画像 JSON，在
  `summary_files.csv` 中逐文件记录跳过原因；19 个 case 仅有文档/代码/压缩包等非表格文件。
- 历史真实产出：`FIFA_2018_Stats_profile.json`、`survey_lung_cancer_profile.json`、
  `loan_test_profile.json` 及对应 issues（样例/候选阶段）。

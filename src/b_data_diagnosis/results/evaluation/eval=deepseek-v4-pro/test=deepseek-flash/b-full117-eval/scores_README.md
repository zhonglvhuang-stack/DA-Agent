# 评分具体分数文件说明

- 生成时间：2026-12-30T20:51:26+08:00
- 原始 evaluator 目录：`eval=deepseek-v4-pro/test=deepseek-flash/b-full117-eval`（相对 results/evaluation 或 dca-bench/pipeline/eval_log）
- `scores_by_case_hint.csv`：468 行（117 case × 4 hint），每行最终 `final_decision`、各轮投票、judge API 调用数、耗时、token、原始 prompt/结果路径。
- `scores_by_case_wide.csv`：117 行，每 case 一行，`hint_-1/hint_0/hint_1/hint_2` 四档结果并排。
- `raw_vote_scores.csv`：996 次 judge 投票原始响应逐条汇总；`m1/m2/m3/weighted_score` 是从响应文本**辅助解析**的数值，解析不出留空。
- `raw_scores.json`：同样信息的机器可读版本（含每条 vote 的原始 txt 路径）。
- **权威来源**：`<eval_dir>/<Scenario>/<case_id>/hint_level_<h>/first-round_res*.txt`、`second-round_res*.txt`、`additional-*_res*.txt` 的 judge 原文，以及 `result.json` 的最终 decision。解析列不覆盖原文。

## 统计口径

- 最终 decision：success / partially / failed，来自官方 Evaluator 多数投票，见每条 `result.json` 与 `res.json`。
- 指标权重（官方 prompt）：m1 证据 0.8、m2 分析 0.15、m3 相关性 0.05；<0.45 failed，[0.45,0.85) partially，≥0.85 success。
- `judge_api_calls` 是实际 API 调用数（含 judge 返回空 content 的失败重试）；`votes_cast` 是成功落盘的投票响应文件数。

## 本次解析覆盖

- 成功落盘投票响应：996 条；judge API 调用：1004 次（差值为空响应重试）。
- 三指标完整解析且与投票 decision 一致：852 条；不一致：0 条。
- 解析状态分布：{'complete_consistent': 852, 'not_parsed': 139, 'partial': 5}。
- 其余投票为自由文本评分（如只写“Full score”或未给数字），原始 txt 保留可读；辅助表不臆造数值。

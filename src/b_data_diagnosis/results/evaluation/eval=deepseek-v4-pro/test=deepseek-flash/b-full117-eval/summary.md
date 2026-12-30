# DCA-Bench 官方 Evaluator 评分汇总

- test model: `deepseek-flash` / test stamp: `b-full117`
- judge model: `deepseek-v4-pro`（官方 Evaluator，`first_round_voters=2`，majority vote）
- 完成：468/468 条（每条 = 1 个 case 的 1 档 hint）
- judge API 调用次数：1004；token 合计 4,945,121 (prompt 2,115,404, completion 2,829,717, reasoning 2,537,714)
- 生成时间：2026-12-30T18:07:02+08:00

## 按 hint 等级

| hint | success | partially | failed | total | strict success rate | success rate (含 partial) |
|---:|---:|---:|---:|---:|---:|---:|
| -1 | 44 | 9 | 64 | 117 | 0.376068 | 0.452991 |
| 0 | 64 | 12 | 41 | 117 | 0.547009 | 0.649573 |
| 1 | 65 | 16 | 36 | 117 | 0.555556 | 0.692308 |
| 2 | 87 | 13 | 17 | 117 | 0.74359 | 0.854701 |
| **all** | **260** | **50** | **158** | **468** | **0.555556** | **0.662393** |

## 按平台

| platform | success | partially | failed | total | strict success rate | success rate (含 partial) |
|---|---:|---:|---:|---:|---:|---:|
| BigBench | 69 | 22 | 33 | 124 | 0.556452 | 0.733871 |
| FiveThirtyEight | 9 | 0 | 19 | 28 | 0.321429 | 0.321429 |
| GLI | 16 | 1 | 3 | 20 | 0.8 | 0.85 |
| HuggingFace | 51 | 2 | 27 | 80 | 0.6375 | 0.6625 |
| Kaggle | 115 | 25 | 76 | 216 | 0.532407 | 0.648148 |

## 口径说明

- 该分数是官方 Evaluator（LLM-as-judge）给出的自动评分，不等同于人工复核真值；judge 模型不是官方默认的 gpt-4-0125-preview，而是当前可用 API 的 `deepseek-v4-pro`。
- 官方规则：首轮 2 票；若两票不一致则第二轮 2 票；仍无多数则每轮加 1 票直到出现多数。`decision` 取值范围 success / partially / failed。
- `strict success rate = success/total`；`success rate (含 partial) = (success+partially)/total`（官方 analyze_result 的 Total Success Rate 口径）。
- 判分原始响应、prompt、逐条 result.json 都在本目录的 `<scenario>/<case_id>/hint_level_<h>/` 下。
- cost_estimate 因当前 judge 模型不在官方 COST_DICT 中而记 0；token 用量已精确统计。

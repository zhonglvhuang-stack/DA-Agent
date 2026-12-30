# B 岗 · DCA-Bench 数据集访问清单（117 个有文件案例）

> 来源：HuggingFace `trais-lab/DCA-Bench`（DCA-Bench 官方配套数据集）
> 统计日期：2026-12-28　适用分支：B

## 这份清单是什么

DCA-Bench 的 `task_meta.json` 登记了 **221 个案例**，但 HuggingFace 上实际提供数据文件的只有 **117 个案例**。
整个数据集 **991.5 MB（524 个文件）**，超过 GitHub 的限制（单文件 >100 MB 会被拒：其中 `HuggingFace/files/be07e3fb…/glaive-function-calling-v2.json` 为 271.2 MB；仓库建议 <1 GB），
所以这里**不直接提交数据文件**，而是提交可复现的清单与脚本：

| 文件 | 内容 |
|---|---|
| `manifest_117_cases.csv` | 117 个案例：case_id、platform、title、url、type、tags、n_files、total_bytes、files |
| `manifest_117_files.csv` | 这 117 个案例在 `files/<case_id>/` 下的 **258 个数据文件**：path、bytes、sha256 |
| `scripts/download_dca_dataset.py` | 从 HuggingFace 下载（含断点续传 / 重试）；下载完整数据集 524 个文件 |
| `scripts/verify_dataset.py` | 按 `manifest_117_files.csv` 校验：存在、大小、sha256 |

## 117 个有文件案例的平台分布

| 平台 | 案例数 | 案例数据文件数 | 大小 |
|---|---:|---:|---:|
| Kaggle | 54 | 104 | 442.1 MB |
| BigBench | 31 | 59 | 19.1 MB |
| HuggingFace | 20 | 39 | 509.0 MB |
| FiveThirtyEight | 7 | 31 | 20.4 MB |
| GLI | 5 | 25 | 0.2 MB |
| **合计** | **117** | **258** | **990.8 MB** |

**没有文件的 104 个**：Kaggle 90、TensorFlow 8、OpenML 4、open-data-registry 2（HuggingFace 未提供这些文件）。

> 注：完整下载还包括 266 个辅助文件（各平台的 `input/` 预生成提示、`documents/`、`task_meta.json`），合计约 0.7 MB；
> 全部 524 个文件 = 991.5 MB。

## 恢复数据（3 步）

在仓库根目录（DA-Agent）下执行，Python ≥3.10，只依赖标准库：

```bash
# 1) 官方 DCA-Bench 仓库（含 benchmark/api.py、task_meta.json、pipeline/）
git clone https://github.com/TRAIS-Lab/dca-bench.git dca-bench

# 2) 下载 HuggingFace 数据集文件 → dca-bench/benchmark/platforms/
python src/b_data_diagnosis/scripts/download_dca_dataset.py
#    （可选 --dry-run 只看文件清单）

# 3) 校验 117 个案例的 258 个数据文件（大小 + sha256）
python src/b_data_diagnosis/scripts/verify_dataset.py
```

下载完成后目录结构应为：

```
dca-bench/benchmark/platforms/
├── BigBench/files/<case_id>/...、input/、documents/、task_meta.json
├── FiveThirtyEight/…
├── GLI/…
├── HuggingFace/…
└── Kaggle/…
```

## 常用速查

- 有文件的案例 id 集合：`manifest_117_cases.csv` 的 `case_id` 列（117 行）
- 某案例的文件：该行 `files` 列（`;` 分隔，相对 `platforms/<platform>/files/<case_id>/`）
- 判断下载是否完整：跑 `verify_dataset.py`，应输出 `258 / 258 通过`
- 本组选定的 10 个候选案例不在此清单里（在 B 工作区的 `data/cases/cases.csv`），其中 main=`40c5354a…`、backup=`11697dfd…`

## 许可提示

DCA-Bench 仓库为 Apache-2.0；各案例数据来自不同平台（Kaggle / HuggingFace / BigBench …），许可见 `task_meta.json` 的
`plarform_license` / `dataset_license` 字段。请勿把数据再分发到公开仓库。

## 基线推理与数据画像结果（2026-12-29）

### 基线推理（B 岗，live API，原始输出）

- 范围：**117 个有文件 case × 4 档 hint = 468 次推理**全部成功，`finish_reason=stop`
- 模型：`deepseek-flash`（`--provider langchain` → `ChatOpenAI`，temperature=0，`max_tokens=32768`），真实调用 DeepSeek API；无 Evaluator 评分
- 运行记录：`benchmark/baseline/baseline_run_record.md`
- 校验清单：`benchmark/baseline/baseline117_manifest.csv`（468 行：路径、SHA-256、token 用量、完成时间、来源）
- 原始输出归档：`results/baseline/deepseek-flash/b-full117/<Platform>/<case_id>/hint_level_{-1,0,1,2}/{output.txt,info.txt}`
- 历史阶段：`b-baseline10`（10 个 Kaggle 候选 case，其 40 份输出已并入 `b-full117`），清单见 `benchmark/baseline/baseline10_manifest.csv`
- 运行日志：`logs/full117_*.log`（中间废弃尝试日志也保留，仅作审计）

### 数据画像（`profile_dataframe()` 字段统计，不做规则检查）

- 范围：117 个 case 全部覆盖；258 个本地文件
- 结果：**142 个表格文件生成画像 JSON**（132 个全量精确 + 10 个超大文件均匀抽样并显式标记 `profile_scope=sample`）；**116 个非表格文件**逐文件在汇总表记录跳过原因；**0 失败**
- 逐文件画像：`reports/profiles/<Platform>/<case_id>/<file>.profile.json`
- 汇总报告：`reports/profiles/summary.md`
- 汇总表：`reports/profiles/summary_cases.csv`（117 行）、`reports/profiles/summary_files.csv`（258 行）、`reports/profiles/summary.json`
- 口径：只调用 `tools/profiler.py::profile_dataframe()` 输出字段统计（行列数、类型、缺失率、重复、数值分布等），**不调用 `run_rule_checks()`**，不是问题清单/得分
- 复现：安装 `requirements-b.txt`（含 Parquet 所需的 `pyarrow`），在 `src/b_data_diagnosis/` 下运行
  `python scripts/profile_all_cases.py --resume`（要求 `/dca-bench` 在仓库根目录按上面步骤克隆好）

### 代码与测试

- 代码：`tools/`（loader / profiler / rule_checks / cli）、`scripts/profile_all_cases.py`、`scripts/prepare_baseline_inputs.py`、`scripts/run_official_evaluation.py`
- 测试：`python -m unittest discover -s tests`（21 个通过，含 JSON 嵌套 list/dict/ndarray、重复列名等画像健壮性用例）
- API 密钥、`.env`、DCA-Bench 原始数据文件、虚拟环境均**未提交**

### 官方 Evaluator 评分结果（2026-12-30）

- **468/468 条** b-full117 输出已完成官方 DCA-Bench Evaluator 自动评分（0 缺失/失败）
- 配置：test model `deepseek-flash` / stamp `b-full117`；judge `deepseek-v4-pro`（当前可用 API 的最强模型；非官方默认 gpt-4-0125-preview）；评分 prompt/metrics `prompts/evaluate_with_metrics.txt` 和投票规则（首轮 2 票、分歧加票至多数）**未改**
- **总体**：success 260、partially 50、failed 158（共 468）
  - strict success rate = **55.56%**（success/total）
  - success rate（含 partial，官方 analyze_result 口径）= **66.24%**（(success+partially)/total）
- 按 hint：hint -1 / 0 / 1 / 2 的 strict success rate 分别为 37.61% / 54.70% / 55.56% / 74.36%；含 partial 为 45.30% / 64.96% / 69.23% / 85.47%
- Judge 调用 1004 次，token 合计 4,945,121（prompt 2,115,404；completion 2,829,717，其中 reasoning 2,537,714）；cost_estimate 为 0（当前 judge 模型不在官方 COST_DICT）
- 官方结果目录：`results/evaluation/eval=deepseek-v4-pro/test=deepseek-flash/b-full117-eval/`
  - `res.json`（官方 `{scenario:{case_id:{hint:decision}}}`）、`summary.json`、`summary.md`
  - 每条的 `prompt.txt`、`first-round_res*.txt`、必要的 `second-round_res*.txt` / `additional-*_res*.txt`、`result.json` 均归档
- 具体分数表（同一目录下）：
  - `scores_by_case_hint.csv`：468 行，逐 case/hint 最终 decision、各轮投票、耗时、token、原始路径
  - `scores_by_case_wide.csv`：117 行，每 case 四档 hint 结果并排
  - `raw_vote_scores.csv`：996 次 judge 投票明细（辅助解析 m1/m2/m3/weighted_score；解析不出留空，原始 txt 为准）
  - `raw_scores.json`、`scores_README.md`
- 评分脚本：`scripts/run_official_evaluation.py`（10 分片并发/断点续跑/合并统计；不改评分语义）
- 本地兼容补丁（供复现，见 `patches/`）：Evaluator 改 UTF-8 读写、DeepSeek OpenAI-compatible 接入、请求超时与 max_tokens/重试、usage 记录、`decision_extract` 日志截断；不修改 prompt/metrics/投票规则
- 口径提醒：LLM-as-judge 自动评分，不是人工复核真值；judge 非 GPT-4，绝对分数不能与论文 GPT-4 Evaluator 分数严格横比

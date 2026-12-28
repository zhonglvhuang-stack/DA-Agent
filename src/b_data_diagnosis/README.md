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

# benchmark/baseline · DCA-Bench 原始基线（B 岗）

> 状态：**尚未运行**。本机目前没有 DCA-Bench 仓库/数据，也没有外网和 API Key。
> 下面的命令以“克隆后 README 的说明”为准（手册：命令与参数以实际克隆版本的 README / `--help` 为准）。

## 要做的事（手册：第 1–2 天）

1. 克隆并建环境（DCA-Bench 依赖若冲突，单独建环境，通过文件交换结果，不硬合）：
   ```bash
   git clone https://github.com/TRAIS-Lab/dca-bench.git dca-bench
   # 按 dca-bench/README 安装依赖；记录 python 版本、commit
   git -C dca-bench rev-parse HEAD
   ```
2. 看元数据 `benchmark/task_meta.json`：每条案例有 `id`、`hints`（4 个等级）。
3. 看 Baseline Curator、Evaluator 的入口与 `--help`，记下入口命令。
4. 固定：**案例 id、Hint 等级、模型名称与版本、prompt 版本**，运行一次基线推理，保存原始输出（不要改写）。
5. 把输出交 **C**，由 C 用 Evaluator 评分并保存评分日志（B 不评分）。
6. 填下面的记录模板 `baseline_run_record.md`，一条运行一行记录。

## 记录口径（手册）

- 必须写：案例 ID、Hint 等级、模型名称、提示词版本、运行时间、Evaluator 版本
- 样本范围：跑了多少、哪些 case、什么 Hint；**不得把小样本说成全量成绩**
- `source`：live / replay / mock 要注明；mock 与 replay 不算实时成功

## 文件

| 文件 | 说明 |
|---|---|
| `README.md` | 本说明 |
| `baseline_run_record.md` | 运行记录（每跑一次追加一行，并在下方贴命令与输出路径） |

## 填写前的检查

- [ ] dca-bench 的 git commit 已记录
- [ ] 模型名称/版本已记录（不是只写“大模型”）
- [ ] 输出是原始输出，没有人工改分数
- [ ] 交 C 的评分输入与输出路径写明

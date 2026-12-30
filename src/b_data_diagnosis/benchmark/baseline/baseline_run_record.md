# DCA-Bench Baseline 运行记录（B 岗）

状态：**本机可运行的 117 个 case × 4 档 hint = 468 次推理全部成功（live API），468 份原始输出非空且 `finish_reason=stop`；尚无 Evaluator 分数**。
DCA-Bench 官方元数据共 221 个 case；本机有数据、可运行的 117 个已全部跑完，**不是官方 221 个的全量成绩**；评分是 C 岗的工作。

> 仓库归档说明：`b-full117` 原始输出在 `results/baseline/deepseek-flash/b-full117/`，官方 Evaluator 结果在 `results/evaluation/eval=deepseek-v4-pro/test=deepseek-flash/b-full117-eval/`，日志在 `logs/`，数据画像报告在 `reports/profiles/summary.md`，DCA-Bench 本地补丁在 `patches/dca-bench/`。正文中的 `dca-bench/...` 是 B 工作区原始路径。

## 0. 最新全量结果（`b-full117`，117 个 case，交 C 评分以此为准）

- **stamp**：`b-full117`
- **输出目录**：`dca-bench/pipeline/output/deepseek-flash/b-full117/<Platform>/<case_id>/hint_level_{-1,0,1,2}/`
  - `output.txt`：**117 × 4 = 468 份，全部非空（0 缺失、0 空文件）**，未人工改写
  - `info.txt`：468 份，均含 `finish_reason` 与 API token usage；**468/468 `finish_reason=stop`**
- **清单**：`benchmark/baseline/baseline117_manifest.csv`（468 行，含 platform/title/hint/输出路径/字节数/SHA-256/完成时刻/`finish_reason`/prompt、completion、reasoning tokens/`provenance`）
- **case 组成**：
  - 10 个 Kaggle 候选 case 复用 `b-baseline10` 的 40 份原始输出（整目录复制、内容未改，manifest 中 `provenance=b-baseline10 (reused)`）
  - 其余 107 个 case（93 个轻量 + 14 个超大文件/Parquet）在 `b-full117` 新跑 428 次调用
- **模型/参数**：`deepseek-flash`、`--provider langchain` → `ChatOpenAI`、`temperature=0.0`、`max_tokens=32768`、无 RAG、live API、`https://api.deepseek.com/v1`
- **Prompt**：`dca-bench/prompts/response_placeholder_wo_docs.txt`，SHA-256 `91FCBB26538C1C3294D58D72505556A697F11BF61476E15DA7CA5571D7A6C9CD`
- **运行时间（北京时间 2026-12-29）**：新增 107 个 case 于 20:02:51 开始、22:26:44 全部结束；10 个复用 case 原跑于 16:43–17:31
- **调度方式**：轻量 93 个 case 分 4 个互不重叠分片（W0–W3）双并发/交替调度；14 个超大文件或 Parquet case 最后单 worker 串行（每 case 独立进程，271MB JSON `be07e3fb` 单独放最后）。分片只影响调度，不改 prompt/模型参数。
- **本地新增依赖**：为读取 HuggingFace 的 Parquet 文件，在 `python311` 安装 `pyarrow 27.0.0`（已写入 `requirements-b.txt`）；否则含 Parquet 的 case 读取会失败。

### 分平台汇总

| 平台 | case 数 | 输出份数（=4×case） | 输出字节 | prompt tokens | completion tokens | 其中 reasoning tokens |
|---|---:|---:|---:|---:|---:|---:|
| BigBench | 31 | 124 | 277,277 | 3,300,805 | 760,154 | 690,547 |
| FiveThirtyEight | 7 | 28 | 59,066 | 1,479,845 | 259,386 | 242,243 |
| GLI | 5 | 20 | 34,005 | 202,025 | 55,824 | 47,396 |
| HuggingFace | 20 | 80 | 160,183 | 1,196,051 | 314,154 | 273,965 |
| Kaggle | 54 | 216 | 484,342 | 10,780,252 | 982,782 | 850,952 |
| **合计** | **117** | **468** | **1,014,873** | **16,958,978** | **2,372,300** | **2,105,103** |

- 总计 `total_tokens = 19,331,278`；成本仍未换算（缺当期单价，`run_inference` 的 `cost` 仍恒为 0）。
- 所有 468 份 `output.txt` 已逐一校验非空；SHA-256 与结构见 manifest。
- 运行日志：轻量分片 `logs/full117_light_W0.log`、`logs/full117_light_W1_r3.log`、`logs/full117_light_W2_r2.log`、`logs/full117_light_W3_r2.log`；重文件 `logs/full117_heavy_small.log`、`logs/full117_heavy_remaining.log`、`logs/full117_heavy_case_<id8>.log`。中途 killed/重试的旧日志保留作审计，不起评分作用。
- **仍无 Evaluator 分数**：这 468 份只是原始 Curator 输出；准确率/得分由 C 用官方 Evaluator 评。
- 已知口径/限制与第 5 节相同（`max_tokens=32768`、UTF-8 补丁、重试/超时补丁；大文件输入按现有代码只取前 128000 字符再按 tokenizer 截到 128000 token；没有 `.git` 固定 commit；`deepseek-flash` 是服务别名）。

---

以下第 1–7 节保留 10-case 阶段（`b-baseline10`）的详细记录；其 40 份输出已原样并入 `b-full117`。

## 1. 10-case 阶段结果（`b-baseline10`，历史）

- **stamp**：`b-baseline10`（2026-12-29）
- **输出目录**：`dca-bench/pipeline/output/deepseek-flash/b-baseline10/Kaggle/<case_id>/hint_level_{-1,0,1,2}/`
  - `output.txt`：Curator 原始输出，共 **40 份，全部非空**，未人工改写
  - `info.txt`：每份调用对应的 API `finish_reason`、token usage（部分较早写入的文件没有 `max_tokens` 这一元数据键，配置对本 stamp 全部一致）
- **清单**：`benchmark/baseline/baseline10_manifest.csv`（40 行：case/title/hint/输出路径/字节数/SHA-256/完成时刻/`finish_reason`/prompt、completion、reasoning tokens）
- **模型**：`deepseek-flash`（服务别名，API 未返回可固定的快照版本号）
- **调用链**：`--provider langchain` → `ChatOpenAI`，`temperature=0.0`，`max_tokens=32768`，无 RAG
- **Base URL**：`https://api.deepseek.com/v1`；**Source**：live（真实调用，非 mock / 非 replay）
- **Prompt**：`dca-bench/prompts/response_placeholder_wo_docs.txt`，SHA-256 `91FCBB26538C1C3294D58D72505556A697F11BF61476E15DA7CA5571D7A6C9CD`
- **输入 label**：`dca-bench/_b_baseline10_labels.json`（10 个 id × 4 档）
- **完成时刻范围**：2026-12-29 16:43:34 → 17:31:21（北京时间；中途有重试/重启，见第 5 节）
- **输出校验**：40/40 文件非空；40/40 `finish_reason=stop`；40/40 有 `info.txt`；无零字节文件
- **输出总字节**：70,470 bytes

> 注意：`b-smoke`（12-28 主案例冒烟）和 `b-subset10`（12-29 中途尝试）都保留作审计，**不要用于评分**；最终结果只看 `b-baseline10`。

## 2. 子集与 token 用量（按 case 汇总）

| case_id | 标题 | 4 档输出字节 | prompt tokens | completion tokens | 其中 reasoning tokens | 4 档完成时刻（h=-1/0/1/2） |
|---|---|---:|---:|---:|---:|---|
| 40c5354a-bfa4-4ea4-a21b-0ad676278821 | typo at rows 17, 18 | 8,365 | 44,191 | 19,012 | 15,949 | 17:30:31 / 17:30:54 / 17:31:08 / 17:31:21 |
| 11697dfd-7492-4635-aee2-43ce574009d1 | Duplicate values | 4,910 | 59,863 | 47,251 | 45,789 | 16:44:22 / 16:47:03 / 16:52:49 / 16:53:06 |
| 278a2859-e31e-4e98-98d7-b13a22680e9d | Some values are missing in sym_t.csv | 5,399 | 9,851 | 11,704 | 10,181 | 17:28:47 / 17:29:01 / 17:29:16 / 17:29:35 |
| 485ca8a2-9738-408b-bbea-c6704c8538fb | Duplicate Rows | 5,523 | 174,770 | 9,558 | 7,875 | 17:27:33 / 17:27:46 / 17:27:55 / 17:28:12 |
| 2219cd0b-4260-4c14-8739-f1cf09ff9cb7 | The csv file has two problem entries (typos) | 11,558 | 157,394 | 16,037 | 13,079 | 16:52:16 / 16:52:39 / 16:53:10 / 16:53:28 |
| 416122b4-c66e-40eb-a329-19a7799c5bda | check data | 2,734 | 5,120 | 5,179 | 4,308 | 16:53:39 / 16:54:10 / 16:54:18 / 16:54:20 |
| 5c1af0c8-56ef-495b-b137-15c7531270b9 | Wrong color code | 5,338 | 3,794 | 7,341 | 5,835 | 16:54:32 / 17:25:07 / 17:25:15 / 17:25:28 |
| 242d31e3-417d-485e-873c-7cd99ff9b3d3 | Inconsistent data | 9,083 | 352,220 | 45,720 | 43,134 | 16:54:14 / 17:25:35 / 17:27:42 / 17:28:27 |
| 3ba7445d-e4bf-48a3-9bf4-cd5538532f48 | 21 phones in the very high price range with no camera? | 6,543 | 420,973 | 29,658 | 27,602 | 16:53:30 / 17:25:21 / 17:25:56 / 17:27:15 |
| 21ca944c-cf82-4764-bb2c-4c8db0cee950 | Missing values on 'einstein' dataset | 11,017 | 233,623 | 16,112 | 12,705 | 16:51:52 / 16:52:26 / 16:52:44 / 16:53:07 |
| **合计** |  | **70,470** | **1,461,799** | **207,572** | **186,457** |  |

- token 数来自 API usage（`completion_tokens` 已包含 `reasoning_tokens`）；总计 `total_tokens = 1,669,371`。
- **成本未结算**：没有拿到该模型当期单价，不能把 token 数直接写成费用；`run_inference` 的 `cost` 字段仍恒为 0。
- reasoning token 占比很高（186,457 / 207,572），这是该模型 + 该 prompt 的真实行为，不应删掉。

## 3. 逐次运行记录（40 行，一条运行一行）

模型均为 `deepseek-flash`，stamp 均为 `b-baseline10`，source 均为 live；完成时刻为 `output.txt` 写入时间（北京时间 2026-12-29），括号内为 reasoning tokens。

| 编号 | case_id | Hint | 模型 | stamp | 完成时刻 | 输出字节 | completion tokens (reasoning) | finish_reason |
|---|---|---|---:|---|---|---:|---:|---|
| B10-001 | 40c5354a | -1 | deepseek-flash | b-baseline10 | 17:30:31 | 4221 | 10315 (8695) | stop |
| B10-002 | 40c5354a | 0 | deepseek-flash | b-baseline10 | 17:30:54 | 1785 | 3964 (3391) | stop |
| B10-003 | 40c5354a | 1 | deepseek-flash | b-baseline10 | 17:31:08 | 1185 | 2431 (1948) | stop |
| B10-004 | 40c5354a | 2 | deepseek-flash | b-baseline10 | 17:31:21 | 1174 | 2302 (1915) | stop |
| B10-005 | 11697dfd | -1 | deepseek-flash | b-baseline10 | 16:44:22 | 2339 | 6161 (5520) | stop |
| B10-006 | 11697dfd | 0 | deepseek-flash | b-baseline10 | 16:47:03 | 818 | 22529 (22261) | stop |
| B10-007 | 11697dfd | 1 | deepseek-flash | b-baseline10 | 16:52:49 | 1154 | 16192 (15810) | stop |
| B10-008 | 11697dfd | 2 | deepseek-flash | b-baseline10 | 16:53:06 | 599 | 2369 (2198) | stop |
| B10-009 | 278a2859 | -1 | deepseek-flash | b-baseline10 | 17:28:47 | 2342 | 3325 (2722) | stop |
| B10-010 | 278a2859 | 0 | deepseek-flash | b-baseline10 | 17:29:01 | 1126 | 2560 (2247) | stop |
| B10-011 | 278a2859 | 1 | deepseek-flash | b-baseline10 | 17:29:16 | 721 | 2444 (2208) | stop |
| B10-012 | 278a2859 | 2 | deepseek-flash | b-baseline10 | 17:29:35 | 1210 | 3375 (3004) | stop |
| B10-013 | 485ca8a2 | -1 | deepseek-flash | b-baseline10 | 17:27:33 | 1695 | 3135 (2553) | stop |
| B10-014 | 485ca8a2 | 0 | deepseek-flash | b-baseline10 | 17:27:46 | 1265 | 2145 (1773) | stop |
| B10-015 | 485ca8a2 | 1 | deepseek-flash | b-baseline10 | 17:27:55 | 704 | 1472 (1233) | stop |
| B10-016 | 485ca8a2 | 2 | deepseek-flash | b-baseline10 | 17:28:12 | 1859 | 2806 (2316) | stop |
| B10-017 | 2219cd0b | -1 | deepseek-flash | b-baseline10 | 16:52:16 | 4476 | 5878 (4679) | stop |
| B10-018 | 2219cd0b | 0 | deepseek-flash | b-baseline10 | 16:52:39 | 3036 | 3106 (2380) | stop |
| B10-019 | 2219cd0b | 1 | deepseek-flash | b-baseline10 | 16:53:10 | 2659 | 4271 (3608) | stop |
| B10-020 | 2219cd0b | 2 | deepseek-flash | b-baseline10 | 16:53:28 | 1387 | 2782 (2412) | stop |
| B10-021 | 416122b4 | -1 | deepseek-flash | b-baseline10 | 16:53:39 | 929 | 1398 (1123) | stop |
| B10-022 | 416122b4 | 0 | deepseek-flash | b-baseline10 | 16:54:10 | 883 | 2001 (1706) | stop |
| B10-023 | 416122b4 | 1 | deepseek-flash | b-baseline10 | 16:54:18 | 552 | 1400 (1223) | stop |
| B10-024 | 416122b4 | 2 | deepseek-flash | b-baseline10 | 16:54:20 | 370 | 380 (256) | stop |
| B10-025 | 5c1af0c8 | -1 | deepseek-flash | b-baseline10 | 16:54:32 | 1816 | 2009 (1563) | stop |
| B10-026 | 5c1af0c8 | 0 | deepseek-flash | b-baseline10 | 17:25:07 | 977 | 1581 (1286) | stop |
| B10-027 | 5c1af0c8 | 1 | deepseek-flash | b-baseline10 | 17:25:15 | 1027 | 1545 (1193) | stop |
| B10-028 | 5c1af0c8 | 2 | deepseek-flash | b-baseline10 | 17:25:28 | 1518 | 2206 (1793) | stop |
| B10-029 | 242d31e3 | -1 | deepseek-flash | b-baseline10 | 16:54:14 | 2424 | 3499 (2840) | stop |
| B10-030 | 242d31e3 | 0 | deepseek-flash | b-baseline10 | 17:25:35 | 2598 | 7694 (6876) | stop |
| B10-031 | 242d31e3 | 1 | deepseek-flash | b-baseline10 | 17:27:42 | 2292 | 25874 (25214) | stop |
| B10-032 | 242d31e3 | 2 | deepseek-flash | b-baseline10 | 17:28:27 | 1769 | 8653 (8204) | stop |
| B10-033 | 3ba7445d | -1 | deepseek-flash | b-baseline10 | 16:53:30 | 1581 | 2815 (2398) | stop |
| B10-034 | 3ba7445d | 0 | deepseek-flash | b-baseline10 | 17:25:21 | 1665 | 3699 (3145) | stop |
| B10-035 | 3ba7445d | 1 | deepseek-flash | b-baseline10 | 17:25:56 | 1916 | 6242 (5616) | stop |
| B10-036 | 3ba7445d | 2 | deepseek-flash | b-baseline10 | 17:27:15 | 1381 | 16902 (16443) | stop |
| B10-037 | 21ca944c | -1 | deepseek-flash | b-baseline10 | 16:51:52 | 3168 | 5160 (4278) | stop |
| B10-038 | 21ca944c | 0 | deepseek-flash | b-baseline10 | 16:52:26 | 2419 | 4483 (3809) | stop |
| B10-039 | 21ca944c | 1 | deepseek-flash | b-baseline10 | 16:52:44 | 1625 | 2412 (1916) | stop |
| B10-040 | 21ca944c | 2 | deepseek-flash | b-baseline10 | 16:53:07 | 3805 | 4057 (2702) | stop |

## 4. 实际执行的命令

```powershell
cd E:\deepseek-harness\data-governance-agent\dca-bench
$env:OPENAI_API_KEY = '<DeepSeek key>'          # 来自 data-governance-agent/.env（不入库）
$env:OPENAI_BASE_URL = 'https://api.deepseek.com/v1'
$env:OPENAI_MAX_TOKENS = '32768'                # 推理模型回答预算，见第 5 节
$env:OPENAI_REQUEST_TIMEOUT = '480'              # 秒
$env:OPENAI_MAX_RETRIES = '0'                    # 关闭 SDK 内层重试，由外层统一重试
$env:HF_HOME = 'E:\deepseek-harness\temp\hf'
$env:HF_HUB_OFFLINE = '1'
$env:MPLCONFIGDIR = 'E:\deepseek-harness\temp\mpl'

# 1) 生成 9 个新 case 的 4 档 UTF-8 输入（主案例已在 12-28 生成）
python scripts\prepare_baseline_inputs.py <9 个 case_id>   # 脚本在 scripts/，需在 data-governance-agent 下运行

# 2) 最终推理（等价于下面这条完整命令；实际执行时为缩短墙钟拆成 4 个互不重叠分片并行，
#    分片 label：_b_shard_A_labels.json ... _b_shard_D_labels.json，写入同一 stamp）
python -u -m pipeline.run_inference --provider langchain --model_name deepseek-flash `
    --stamp b-baseline10 --scenarios Kaggle --label_path _b_baseline10_labels.json
```

- **最终运行日志**：`logs/baseline10_shardA.log`、`logs/baseline10_shardB_r2.log`、`logs/baseline10_shardC_r2.log`、`logs/baseline10_shardD_r2.log`（均 0 error，成功调用均一次完成；A 分片 16:50:42–16:53:09，B 17:24:34–17:25:29，D 17:24:36–17:28:13，C 17:24:34–17:31:22）
- 分片只影响并发调度，不改变 prompt、模型参数或输出内容；40 份输出同属一个 stamp。
- 早期尝试日志（保留审计）：`logs/baseline_subset10_run.log`、`logs/baseline10_run.log`、`logs/baseline10_shardB.log / shardC.log / shardD.log`。

## 5. 本地改动与异常处理（必须记录）

### 5.1 为跑通做的本地补丁（除第 1 条外均为 12-29 本次新增）

1. **tokenizer 回退**（`pipeline/models/langchain/langchain_agent.py`，12-28 已有）：
   `Tokenizer.from_pretrained(model_id)` 对 API 别名 `deepseek-flash` 找不到 HF 仓库 → 回落 `deepseek-ai/DeepSeek-V3` tokenizer，仅用于数 token / 截断。
2. **输入 UTF-8**：官方 `write_input()` 用系统默认编码（GBK）写，`run_inference` 按 utf-8 读会炸；用 `scripts/prepare_baseline_inputs.py` 按 utf-8 写官方同款 prompt。
3. **输出 UTF-8**（`pipeline/run_inference.py`）：官方 `open(output_path,"w")` 用 GBK 写，模型输出含非 GBK 字符时报 `UnicodeEncodeError`；改为 `encoding="utf-8"` 写 `output.txt` / `info.txt`，输出内容本身不改。
4. **失败不整批退出 + 跳过空输出**（`pipeline/run_inference.py`）：单次调用失败记录到 `failed_calls` 并继续下一档，结束时若有失败以非零退出；空字符串输出视为失败不落盘。避免官方 `except: exit()`（退出码还是 0）让后续档全部丢失。
5. **瞬时失败自动重试**（`pipeline/models/langchain/langchain_agent.py`）：API 偶发返回 `None`（`'NoneType' object has no attribute 'model_dump'`）或空 `content` 时，最多重试 3 次，间隔 5s/10s；只有 `text` 非空才算成功。
6. **显式请求超时**（同上）：openai SDK 默认 read timeout=600s 且内层重试 2 次，连接卡死时一次调用会挂约 30 分钟。现设置 `request_timeout=480s`、`max_retries=0`，由外层重试循环接管。
7. **回答预算 `max_tokens=32768`**（同上；由环境变量 `OPENAI_MAX_TOKENS` 传入）：`deepseek-flash` 会先输出 `reasoning_content`。在大文件 case 上，API 默认预算会被 reasoning 全部吃掉，返回 `finish_reason="length"` 且 `content=""`（不可用的空输出）。因此显式给足输出预算，并在仍遇到空 `length` 时自动把预算翻倍至上限 65536 再重试。本 stamp 最终成功记录中 **40 次全部在 32768 内以 `stop` 结束，没有调用实际用到 65536**。
8. **元数据旁路**（同上）：`info.txt` 记录 `finish_reason`、API `token_usage`、`usage_metadata`；不改 `output.txt`。

> 对 baseline 口径的影响：`max_tokens=32768` 与 `request_timeout`/重试是相对官方默认配置的显式偏差，已在此完整披露；模型、temperature、prompt 模板、文件截断规则未改。`run_inference` 里 `cost` 恒为 0 未改。

### 5.2 中途遇到并已解决的问题（保留审计）

- **16:04–16:14 初步续跑（`b-subset10`）**：写 `21ca944c` hint 0 时因 GBK 编码崩溃（`UnicodeEncodeError: 'gbk' codec can't encode character '\xe3'`）；同 case hint -1 有一次 0 字节输出。已打 UTF-8 补丁，删除该 case 的空输出目录重跑，最终全部重跑于新 stamp。
- **16:15–16:20 再次续跑**：同一 hint 接口返回 `None`，LangChain 报 `AttributeError: 'NoneType' object has no attribute 'model_dump'`，官方脚本 `exit()`（退出码 0）。已加自动重试补丁。
- **16:33–16:40 重试**：出现 `ValueError: empty model output (finish_reason='length')`——reasoning 耗尽默认预算、`content` 为空。确认 API 返回含 `reasoning_content` 后，改为显式 `max_tokens=32768` 并重新开最终 stamp `b-baseline10`。
- **16:50–17:24 并发分片卡顿**：3 个分片因无显式超时挂在 HTTP 读等待（进程 CPU 不涨、无新输出，API 探活本身正常）。已给 ChatOpenAI 加 `request_timeout=480s` + 关闭 SDK 内层重试，杀掉重起 r2 分片后约 17:25 恢复；**r1 分片日志里此后没有任何新输出，作废**。最终 r2 分片日志 0 error。
- **未重跑已完成档**：已写入的合法输出（如 B 分片 5c1af0c8 hint -1）在 r2 中被官方脚本按“输出目录已存在”跳过；这两轮使用同一最终配置（`max_tokens=32768`、同一模型/prompt），不是混用配置。

### 5.3 已知限制 / 不要过度解读

- 只有 **10/221** 个 case，且全为 Kaggle；不是全量基线。不要把它说成 DCA-Bench 全量成绩。
- **没有任何准确率/得分数字**：`output.txt` 只是 Curator 的原始回答，可能含多报、漏报、格式不统一；是否命中官方问题需 C 用官方 Evaluator + 人工复核。
- `deepseek-flash` 只有服务别名，未固定不可变的模型快照；复现结果可能随服务端版本/采样变化。
- `dca-bench` 目录**没有 `.git`**，无法给出官方仓库 commit SHA；只能记录本地快照（12-27 下载）和上述本地补丁。
- 大文件输入按现有代码规则做了截断：每个文件读成文本后整体 `file_context` 先取前 128000 个字符、再按 tokenizer 截到 128000 token 内；大 case 的 prompt token 很高（最长 105k+），这是 token 成本高的主要原因。
- 成本未换算：token 用量已入 manifest，但缺当期单价且 `cost` 字段恒 0。

## 6. 下一步

- [x] **B**：本机可运行的 117 个 case 推理全部跑完（468/468 输出，`b-full117`；旧 `b-baseline10` 为 10-case 历史阶段）。清单见 `benchmark/baseline/baseline117_manifest.csv`。
- [x] **B**：117 个 case 的数据画像已完成：142 个表格文件产出 Profile JSON（132 全量 + 10 抽样），116 个非表格文件逐文件记录跳过原因，报告见 `reports/profiles/summary.md`（仅画像统计，不调用 `run_rule_checks()`，不是问题清单/得分）。
- [ ] **C**：以 `b-full117` 的 468 份 `output.txt`（配对 `info.txt`）为输入，用官方 Evaluator 评分并保存评分日志；评分须记录 evaluator 模型、hint、case_id。建议从 `benchmark/baseline/baseline117_manifest.csv` 起读。
- [ ] **B/C**：从 token usage 与账单换算成本（本表已给 prompt/completion/reasoning 分项）。
- [ ] 对 468 份原始输出做格式/可解析性统计（仅统计，不改原始输出）。
- [ ] 其余 104 个官方元数据 case 本机没有数据文件；若要跑官方 221 全量，需先补齐这些 case 的数据。

## 7. 历史记录（不影响最终结果）

- 2026-12-28：主案例 `40c5354a` 冒烟 4 档全部 succeeded，stamp `b-smoke`，耗时 -1 档 80.7s、2 档末条 43.96s，其余未逐条记录；输出保留在 `pipeline/output/deepseek-flash/b-smoke/`。该批无 Evaluator 分数，12-29 已用最终配置在 `b-baseline10` 重跑。
- 2026-12-29 16:04–16:20：`b-subset10` 中途尝试，仅 5 份有效 + 2 份 0 字节（已删），已作废；不要用于评分。

## 8. 官方 Evaluator 评分结果（2026-12-30）

状态：**b-full117 的 468 份原始输出已全部用官方 DCA-Bench Evaluator 完成自动评分，468/468 有结果、0 条缺失/失败**。这是 LLM-as-judge 自动评分，不是人工复核真值。

### 8.1 配置与产物

- **Evaluator 代码**：官方 `benchmark.api.Evaluator` + `pipeline.evaluator.openai_evaluator.OpenAIEvaluator` + `pipeline.evaluator.abstract_evaluator.Evaluator.evaluate`
- **评分 prompt/metrics**：官方 `prompts/evaluate_with_metrics.txt`（**未修改**）
- **投票规则**：官方 `first_round_voters=2`；首轮两票一致直接出结果；分歧则第二轮 2 票；仍无多数则每轮加 1 票直到出现多数（`decision ∈ {success, partially, failed}`）
- **test model / stamp**：`deepseek-flash` / `b-full117`
- **judge model**：`deepseek-v4-pro`（当前 DeepSeek API 可用的更强模型；**不是**官方默认的 `gpt-4-0125-preview`，因为当前只有 DeepSeek API 密钥）
- **judge 调用参数**：temperature=0、初始 `max_tokens=16384`、`request_timeout=480s`、SDK max_retries=0（由本地重试循环接管；遇到空 `length` 输出时自动把 judge 预算升到 32768/65536）
- **eval stamp**：`b-full117-eval`
- **结果目录**：`dca-bench/pipeline/eval_log/eval=deepseek-v4-pro/test=deepseek-flash/b-full117-eval/`
  - `res.json`：官方格式 `{scenario: {case_id: {hint: decision}}}`，共 117 case × 4 hint = 468 条
  - `summary.json` / `summary.md`：按 hint / 平台 / case 的统计与 token 用量
  - `<Platform>/<case_id>/hint_level_<h>/`：每条含 `prompt.txt`、`first-round_res*.txt`（及必要的 `second-round_res*.txt` / `additional-*_res*.txt`）、`result.json`
- **运行时间**：2026-12-30 16:34 试评；16:52:30–18:07:02 为最终 10 分片并行批次（约 75 分钟）；单条实测 17–952 秒（多数 30–100 秒）
- **评分脚本**：`scripts/run_official_evaluation.py`（只做 10 分片并发调度、断点续跑、结果合并/统计；不改官方 prompt/metrics/投票逻辑）
- **校验**：468/468 个 `result.json`；117×4 res 条目；0 missing；所有条目都有 `prompt.txt`、`first-round_res0.txt`、`first-round_res1.txt`；0 个最终失败

### 8.2 评分结果

**总体（468 条）：success 260、partially 50、failed 158。**

| 指标 | 数值 |
|---|---:|
| strict success rate（`success/total`） | **55.56%**（260/468） |
| success rate（含 partial，`(success+partially)/total`，官方 analyze_result 口径） | **66.24%**（310/468） |
| partial rate | 10.68%（50/468） |
| failed rate | 33.76%（158/468） |

**按 hint 等级：**

| hint 等级 | success | partially | failed | total | strict success rate | success rate（含 partial） |
|---:|---:|---:|---:|---:|---:|---:|
| -1（无提示） | 44 | 9 | 64 | 117 | 37.61% | 45.30% |
| 0 | 64 | 12 | 41 | 117 | 54.70% | 64.96% |
| 1 | 65 | 16 | 36 | 117 | 55.56% | 69.23% |
| 2 | 87 | 13 | 17 | 117 | 74.36% | 85.47% |

**按平台：**

| 平台 | success | partially | failed | total | strict success rate | success rate（含 partial） |
|---|---:|---:|---:|---:|---:|---:|
| BigBench | 69 | 22 | 33 | 124 | 55.65% | 73.39% |
| FiveThirtyEight | 9 | 0 | 19 | 28 | 32.14% | 32.14% |
| GLI | 16 | 1 | 3 | 20 | 80.00% | 85.00% |
| HuggingFace | 51 | 2 | 27 | 80 | 63.75% | 66.25% |
| Kaggle | 115 | 25 | 76 | 216 | 53.24% | 64.81% |

### 8.3 Judge 调用量 / token 用量

- judge API 调用次数：**1004**（468 条输出中：439 条首轮 2 票一致；20 条用了 4 票；8 条用了 5 票；1 条用了 6 票）
- prompt tokens：**2,115,404**
- completion tokens：**2,829,717**（其中 reasoning tokens **2,537,714**）
- total tokens：**4,945,121**；cached tokens：1,577,728
- 成本未换算：`deepseek-v4-pro` 不在官方 `COST_DICT` 中，`cost_estimate` 记 0；token 用量来自 API usage，已写入每条 `result.json` 的 `usage` 字段

### 8.4 为兼容当前环境做的本地补丁（不改评分语义）

1. **OpenAIEvaluator 指向 DeepSeek OpenAI-compatible API**：显式传 `api_key`、`base_url`（原版 `OpenAI()` 只读环境）；`max_tokens` 通过 `EVAL_MAX_TOKENS` 设置（默认 16384），重试 3 次、空 `length` 时预算升到 32768/65536。
2. **请求超时/重试**：`EVAL_REQUEST_TIMEOUT=480`、SDK `max_retries=0`，避免连接卡死；异常由本地循环重试并记录。
3. **UTF-8**：官方 Evaluator 读写 `prompt.txt`、`first-round_res*.txt`、`res.json`、测试输出等改用 `encoding="utf-8"`，避免 Windows GBK 写出 `UnicodeEncodeError`（此前基线输出含非 GBK 字符）。
4. **usage 记录**：原版 `_generate_response` 先把 response 覆写成字符串再访问 `.usage` 会异常导致 cost 恒 0；补丁按 API message 记录每次投票的 prompt/completion/reasoning tokens。
5. **并发/续跑**：`scripts/run_official_evaluation.py` 使用 10 个独立进程分片（Windows 沙箱禁止 multiprocessing 命名管道，故不用进程池）；每条独立落盘 `result.json`，可断点续跑；官方投票逻辑原样调用。
6. **日志**：仅把 `decision_extract` 的调试打印截断到前 1000 字符（不影响解析）。

### 8.5 解读限制（必须如实说明）

- **judge 不是官方默认 GPT-4**：使用 `deepseek-v4-pro`；绝对分数不能直接与论文 Tab.2/Fig.4 的 GPT-4 Evaluator 分数严格横比，只能作为同 judge/同配置下的基线评分。
- **LLM-as-judge 不是人工真值**：部分/失败判定存在模型偏差；报告里应同时保留 `res.json` 与每条投票原始响应，关键结论建议人工抽查复核。
- 自动评分基于官方 prompt 的指标（m1 证据 0.8 + m2 分析 0.15 + m3 相关性 0.05），权重和阈值未改。
- 没有给 Evaluator 提供 `label.json` 人工标签（我们评估的是 Curator 输出，不是评估 Evaluator 本身准确率）。

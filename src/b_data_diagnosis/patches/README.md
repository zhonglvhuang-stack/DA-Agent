# DCA-Bench 本地补丁说明（B 岗）

这里的 `dca-bench/` 是**官方仓库文件的本地覆盖版**（不是完整官方仓库）。复现时：

1. 按根目录 `README.md` 在仓库根克隆官方 `dca-bench`；
2. 把 `patches/dca-bench/` 下的文件按相同相对路径覆盖到克隆出的官方 `dca-bench/`。

## 覆盖的文件与改动

| 官方文件 | 本地改动 |
|---|---|
| `benchmark/api.py` | Evaluator 读写 prompt/答案/结果改用 UTF-8；其余接口逻辑未动 |
| `pipeline/evaluator/openai_evaluator.py` | 支持 DeepSeek OpenAI-compatible `api_key/base_url`；`max_tokens`（默认 16384，空 length 升 32768/65536）、超时/重试；记录每次 judge 调用 usage；不修改评分 prompt、指标或投票规则 |
| `pipeline/evaluator/abstract_evaluator.py` | 保存投票响应改 UTF-8；调试打印截断前 1000 字符（不影响正则提取/投票） |
| `pipeline/run_inference.py` | 输出 UTF-8 写入；单条失败不中断整批；空输出不落盘；结束后有失败则非零退出 |
| `pipeline/models/langchain/langchain_agent.py` | tokenizer 回退 DeepSeek-V3；API 空响应/异常自动重试；请求超时；`OPENAI_MAX_TOKENS` 输出预算与空 length 时升预算；usage 元数据记录 |

说明：
- 官方评分逻辑与 prompt/metrics/投票规则没有修改；上述补丁解决 Windows UTF-8、当前只有 DeepSeek API、推理模型 reasoning budget、连接超时/瞬时错误等问题。
- 评测运行命令与结果口径见 `benchmark/baseline/baseline_run_record.md` 第 8 节与 `results/evaluation/eval=deepseek-v4-pro/test=deepseek-flash/b-full117-eval/summary.md`。
- 任何 API 密钥、.env 均未进入仓库。

# DA-Agent · DCA-Bench 单案例实验

在后端根目录激活 DA-Agent 环境或已有的 Python 3.12 项目环境。需要同级 dca-bench 的 f19b307 Git 对象、benchmark/platforms 下的官方 files 和 input、benchmark/task_meta.json、prompts/evaluate_with_metrics.txt，以及后端 MySQL 已启用模型配置。命令使用 UTF-8 模式。两步都会产生模型用量。启动前用新目录名，避免覆盖历史实验。

```powershell
python -X utf8 -m experiments.run diagnose outputs/song_repeat --platform FiveThirtyEight --case-id 593fdcd3-3130-4570-9041-d161001bc465 --level 2 --model-id deepseek-flash
python -X utf8 -m experiments.run evaluate outputs/song_repeat --baseline ../song_run --model-id deepseek-flash
```

- [load_case](bridge.py) 从官方输入文件解析 Hint，列出本地案例文件。诊断阶段不访问官方标准答案。当前仅为歌曲表与播放明细表实现真实诊断插件，其他结构需要注册对应工具。工作流只读数据，不运行数据集脚本。使用现有 run_task 和 FileStore，任务不进入线上 MySQL 任务列表。
- [export_answer](bridge.py) 从已验证的 run_rule_checks 结果提取 issue、evidence、description 三个字段。保存所有规则候选，不按参考答案筛选。模型负责分析、规划和解释，英文描述由规则工具生成。重新读取原表验证证据可复现，不保证候选属于同一录音。
- [evaluate](judge.py) 加载固定 Git 提交的官方单例评测和投票类。仅适配 API 传输、记录和初始化。当前官方单例入口可用 0、1、2，-1 仅用于无提示诊断。传 --baseline 时需要与根目录 song_run 一致的归档结构，评审发送前检查文件、提示、模型和除答卷外的消息。中断重试会重新计票，最多 8 次请求，已完成的结果拒绝覆盖。单独评分可省略 --baseline。
- 运行目录保存 run.json、files.json、question.txt、output.txt、evaluation、result.json 及任务编号子目录的 task.json、runtime.html 等。实录含原数据和评审标准答案，保留在本地。本次额外制作的中文对照页位于 [index.html](../outputs/song_agent/index.html)。

## 双列案例

另支持 Hint 明确指定两个字段且能定位唯一 CSV 的诊断。使用 pairs.py 统计全部组合，最多展示 40 种，按频数升序，返回样例和精确计数。答卷包含模型提出且引用经复核证据的假设。双列工具只读取 CSV，不推断个体属性。跨文件、无列名等任务尚未适配。

本次 [传记电影盲测](../outputs/blind/index.html) 使用根目录 blind_curator.py 和 experiments/blind_score.py，后者在封存之前不初始化官方评审。outputs/blind/base 与 ours 是两组正式结果。agent 是网关未启动时的失败尝试。留档脚本绑定本次目录，请勿将本案例再次当作未见样本。

# DCA-Bench 批次汇总协议建议

**给 C 和 A 核对的草案**　截至本轮只读检查，C 分支未发现 `benchmark_summary.json`，A 分支有单案例实验脚本和 `result.json` 生成逻辑。以下是前端已支持的交换格式，仍需 C 确认。单案例实验记录、逐次评审和最终裁决分开提供。前端不会运行 Evaluator 或向智能体发送内容。

## 交付和查看

1. C 导出脱敏的 UTF-8 JSON。一个文件包含一个批次，或用 `{"batches": [批次对象, ...]}` 包装最多 50 个批次。每个文件不超过 10 MiB。不同版本要放在**同一批次**才能对比。
2. 在本地 Vue 工作台选择「实验评测 → 智能体基准评测 → 读取评测文件」。可直接访问 [本地分栏](http://localhost:5173/evaluation?tab=benchmark)，无需提交任务。批次切换、筛选、抽屉全部在浏览器内完成。新文件替换旧数据，读取失败时清空旧结果。刷新或清空批次后不保留评测记录。
3. 「查看合成样例」只展示虚构的库存数据。单文件离线版和 Pages 构建只提供这组合成样例，不提供本地导入入口。样例的上升、下降和分布仅验证界面。没有从真实任务推断成功率或生成改进版得分。
4. 只交脱敏后的问题、证据摘要、描述和评审结论。不要提供评测器参考答案、原始提示词、输入文件、调用日志、凭证和个人路径。自由文本由产出方先脱敏，前端白名单不能判断某段业务文本是否为私人材料。

## 最小示例

以下是一条合成、尚无终评的记录。没有另一版本时列表会标记为未配对。

```json
{
  "batch_id": "example-only",
  "evaluated_at": null,
  "config": { "id": "demo", "rubric_version": "example" },
  "cases": [
    {
      "case_id": "S-07",
      "version": "baseline",
      "prompt_level": 1,
      "task_id": "sample-S-07",
      "row_id": ["R7A", "R7B"],
      "run_source": "mock",
      "run_status": "completed",
      "verification_status": "passed",
      "issue": "批次待核对",
      "evidence": { "file": "模拟库存表", "row_id": ["R7A", "R7B"] },
      "description": "核对批次字段",
      "reviews": [],
      "final_score": null,
      "final_status": null
    }
  ]
}
```

## 字段与来源

| 字段 | 内容与约束 |
| --- | --- |
| `batch_id`、`evaluated_at` | 建议唯一批次编号、带时区 ISO 8601 时间。缺失时显示待提供 |
| `config` | 同一批次默认配置，案例可提供完整覆盖值。推荐包含唯一 `id`、`evaluator`、`revision`、`rubric_version`、`temperature`、`seed`。也可统一使用 `config_id`。编号变更或任何配置项不同均不配对。比较时忽略对象键序，保留数组顺序和字段类型。只在界面展示约定的标量 |
| `cases[]` | 每个案例、提示等级、配置、版本一条。空数组有效。缺少有效 `case_id` 或 `version` 的条目排除并计数 |
| `version`、`prompt_level` | 版本为 `baseline` 或 `improved`。提示等级支持 0，兼容 A 的 `level`。只传等级，不传提示内容 |
| `run_source`、`run_status`、`verification_status` | 来源为 `live`、`replay`、`mock`，兼容 `source`。缺来源单列未知。任务运行、统一验证器、Evaluator 互相独立。真实运行条数只统计明确声明 live 的有效记录，不计算运行成功率 |
| `task_id`、`row_id` | 保留原标识，推荐字符串。行标识可为数组，兼容 `row_ids`。证据中的 `source_lines` 是物理源行号，不能替代行标识 |
| `issue`、`description`、`evidence` | 前两项为脱敏文本。证据支持文本、数组或仅包含 file、field、column、row_id、row_ids、source_lines、basis、text 的对象 |
| `score`、`status`、`m1`、`m2`、`m3` | 案例层为最终裁决，显式 `final_score`、`final_status` 优先，包括 null。判定也兼容字符串 `result`，三个维度也可放在 `scores` 内。分值为 0 到 1 的 JSON 数字，0 有效。未知判定和无效分值保留缺失状态 |
| `reviews[]` | 每轮独立的 `review_id`、`score`、`status`、`m1`、`m2`、`m3`、`reason`。同编号同展示内容仅保留一次。同编号冲突保留并提示。无编号时逐条保留。评审次数不增加案例数 |
| `failure_reason`、`skip_reason` 或 `reason` | 脱敏的失败、跳过或核对说明。运行失败不能直接推断为评审失败 |

## 核对口径

- 概览和分布按当前所选版本计算。每个案例编号、提示等级、配置组合只应有一条该版本记录。重复项全部保留在明细，排除出该版本统计，双方都不配对。案例数包含跳过和待判定。实际参评包含有终评、有效分数或至少一次有效评审的非跳过案例。仅有独立评审时，终评仍待提供，不能取均值或票数代替 C 的裁决。
- 版本比较按同批次、同案例、同提示等级、同配置配对。前端另隔离不同运行来源，防止把回放或模拟与真实运行混算。两边均缺来源时标为未知，不归入 live。缺少等级或配置、跳过、重复、缺最终分或判定时列为未配对。分差按改进版减基线，按共同有效的案例对统计上升、持平和下降。每项维度仅对双方均有该项数值的配对求均值，图中分别标明分母。
- m1 上下文证据准确性权重 0.8，m2 问题分析详细程度权重 0.15，m3 推理相关性权重 0.05。仅在三项和总分均存在时核对 `0.8 × m1 + 0.15 × m2 + 0.05 × m3`，差值超过 0.000001 提示核对。
- 总分低于 0.45 对应 `failed`，从 0.45 起且低于 0.85 对应 `partially`，从 0.85 起对应 `success`。`skipped` 表示跳过。阈值检查不填补缺失判定，不覆盖 C 的结果。Evaluator 的 failed 可同时对应运行完成和验证通过。
- 旧任务的 `benchmark_summary[]` 算法误差与独立批次文件分别展示。基准评测不会向任务报告追加评审内容。

## 请团队确认

- C 请提供一个脱敏汇总，包含同配置的一对版本、一次多轮评审、一次跳过和一个未配对案例。确认字段名、配置唯一性、评审去重标识、裁决聚合、舍入精度及实际参评分母。若尚无改进版，只交基线即可。
- A 请确认单案例 `result` 的实际结构、`level` 到提示等级的映射、任务及验证字段和来源枚举。请勿将含参考答案的实验目录打包到前端。
- B、D 请确认行标识、源行号及验证结果如何对应案例和版本。任何涉及真实异常检测效果的指标还需要真值可用标记和标签来源。

[批次总览](benchmark-overview.png) · [案例详情](benchmark-case.png) · [未配对列表](benchmark-unpaired.png) · [手机布局](benchmark-mobile.png)

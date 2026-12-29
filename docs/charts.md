# 数据画像与算法图表

新接入 [B 的真实画像、C 的原生缺失补全和 D 的全量预测结构](report-handoff.md)。原生缺失无真值时不展示补全误差，缺失率不标作实验遮蔽率。D 的预测标签只用于标注疑似异常，效果指标仍需显式真实标签标记。

新增的[智能体基准评测](benchmark.md)使用独立文件和 Pinia 状态，复用 ChartSurface 绘制分组得分柱、结果分布环图与 m1 至 m3 维度均分图。当前任务中原有 `benchmark_summary[]` 仍按算法误差表处理。新的 DCA-Bench 批次对象不进入任务结果表。

## 本机预览

在[本机工作台](http://localhost:5173/)右上角选择「离线演示」。也可以用 Chrome 或 Edge 直接打开构建生成的 `frontend/offline/DA-Agent.html`。离线版和公开演示版只读取内嵌合成样例。

| 入口 | 可以核对的内容 |
| --- | --- |
| 数据画像 → 字段统计 | 电商订单共 18 行，订单金额缺失 2 行，缺失率 11.1%。问题分布共 5 项，选择缺失值跳转到两项诊断证据。 |
| 算法实验 → 缺失值补全 | 切换均值与中位数，勾选「只看缺失或遮蔽」，可定位第 3 和 12 行。对应的补全值分别为 289.25 和 160，合成参考值只用于核对。 |
| 算法实验 → 异常检测 | 四分位距法标记第 6、15 行。可切换 3σ 法、筛选疑似异常、查看原行证据。空值不绘点。 |
| 实验评测 → 改进结果对比 | 补全误差和有标签的检测指标分图展示。均值与中位数补全的 MAE 分别为 130.25 和 17。 |

## 后端联调

在「后端联调」选择对应案例，展开「按任务编号查询」，输入获准查询的任务编号。完成后查看各结果页。用「智能诊断 → 执行过程 → 读取后端时间线」单独读取时间线。详见[联调说明](integration.md)。

以下截图和字段来自[浏览器拦截的合成响应](../frontend/tests/charts.spec.ts)，其中 `QA-042` 只用于截图。真实任务的返回结构仍需用 A 提供的编号核对。

[数据画像](charts-profile.png) · [补全、检测与原始记录](charts-experiments-selected.png) · [手机端实验评测](charts-evaluation-mobile.png)

| 模块 | 建议核对的响应字段 | 展示规则 |
| --- | --- | --- |
| B 字段统计 | `profile.row_count`、`columns[].name`、`missing_count` 或 `missing_rate` | 优先用缺失数除以总行数，比例取 0 至 1。不会用局部预览行数推算全表。 |
| B 问题分布 | `issue_counts` 或 `issues[].type` | 优先用后端汇总。只有按清单逐项计数时才支持点击类型筛选。一个问题可涉及多行，同一行也可能存在多个问题。 |
| C 补全 | `completion.runs[]` 中的 `method`、`field`、`missing_rate`、对齐的 `row_ids/before/after/mask`，或 `cells[]` 逐条提供前后值 | 每个方案共用同一色阶。0 是有效值，空值和人工遮蔽单独标记。数组长度不一致或原行标识缺失时不按位置猜测。 |
| D 检测 | `anomaly.points[]` 中的 `row_id`、`score`、`value`、`is_anomaly`，可另给 `threshold` | 分数与原始观测值区分展示。阈值只作参考线，疑似异常依据显式标记。 |
| C、D 方法对比 | `comparison[]`、`metrics`、`benchmark_summary`，方法名和 MAE、RMSE，检测指标额外核对 `has_ground_truth` | 按数据集、字段、遮蔽率和单位分别展示。独立基准仅显示补全误差。没有明确真值时不展示检测精确率、召回率和 F1。 |

图表只读取已完成任务经筛选的结果。切换案例或重新查询会清空旧图。待复核和验证失败时隐藏处理结果及图表。定位使用文件与原行标识，若匹配不唯一或预览不包含目标行，会说明原因。图表缺少必要字段时保留可展示的原始明细。

## 复测

在 `frontend/` 下执行。浏览器测试均在本机运行，后端目录检查只发送四个 GET 请求。

```powershell
npm.cmd run build
npm.cmd run test:e2e -- tests/charts.spec.ts
npm.cmd run build:pages
npm.cmd run test:offline
npm.cmd run test:pages
npm.cmd run check:backend
```

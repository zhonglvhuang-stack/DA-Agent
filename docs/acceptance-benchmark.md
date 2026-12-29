# E 分支基准评测阶段验收记录

以下为基准评测开发阶段在本机 E 分支的验收记录，起始 HEAD 为 `eb2b176`。真实后端只核对已授权历史任务，模型管理、提交和上传相关的写操作全部使用本机拦截的模拟响应。

## 发布前本地复测

加入 B 的本地交接功能和正式报告模块后，生产构建通过。Chrome 全量浏览器测试 80/80 通过，Python 报告测试 11/11 通过。Chrome 和 Edge 的离线与 Pages 本地验证 4/4 通过。九张配图均使用样例，评审回归用例使用合成分数。

## 基准评测阶段本地复测

| 最终复测项目 | 结果 |
| --- | --- |
| Vue 类型检查与生产构建 | 通过 |
| Chrome 完整 Playwright | 76/76 通过，约 3 分钟，含基准专项 7 项 |
| 离线及 Pages 构建 | 两个产物均已生成 |
| Chrome、Edge 单文件与 Pages 本地验证 | 4/4 通过，无外部请求 |
| 真实任务只读核对 | 7 个任务 × 5 类接口，35/35 通过 |

首次完整回归有 1 项导航失败，新分栏出现两个二级标题。合并标题并保留返回工作台入口后，完整重跑通过。更早的定向测试还发现旧版只有完成状态的响应与显式空结果需要区分，已分别覆盖。

使用 Windows、Node.js 24.24.0 与 npm.cmd 11.21.3，在 `frontend/` 目录执行。Playwright 浏览器测试访问的是生产构建，修改前端后先重新构建。

```powershell
npm.cmd run build
$env:BROWSER_CHANNEL = 'chrome'
npm.cmd run test:e2e -- --workers=2 --timeout=60000
npm.cmd run build:pages
npm.cmd run test:offline
npm.cmd run test:pages
$env:BROWSER_CHANNEL = 'msedge'
npm.cmd run test:offline
npm.cmd run test:pages
```

- `build:pages` 包含 `build:offline`。单文件和 Pages 子路径检查覆盖六页导航、图表、基准分栏、抽屉、无导入入口、报告下载、刷新及网络隔离。Pages 额外检查窄屏导航。
- [基准专项](../frontend/tests/benchmark.spec.ts)覆盖两个评分边界、零分、原判不被重算、同案例多轮评审、同编号重放与冲突、不配对条件、分布分母和不同维度的成对样本量。另测文件解析、批次切换、任务隔离、图表数据、清空、搜索、分页及 360 像素窄屏。双评审样例仅用于本地测试，生产演示不含基线材料。
- [上传](../frontend/tests/upload.spec.ts)、[任务校验](../frontend/tests/task-safety.spec.ts)、[后端兼容](../frontend/tests/backend.spec.ts)覆盖工作表切换时旧响应失效、文件与报告来源、源行号不连续或重复、缺字段、待复核、失败、空信封、报告错号和无真值效果指标过滤。仅含完成状态的历史响应仍可查询报告，显式空结果信封不能下载。
- [流式任务](../frontend/tests/stream.spec.ts)使用本地 EventSource 验证事件去重、Last-Event-ID 恢复、刷新重放、切换案例和迟到消息。既有 [诊断测试](../frontend/tests/diagnosis.spec.ts) 和 [图表测试](../frontend/tests/charts.spec.ts) 验证稳定行标识、证据、规划、调用、验证及真值限制。
- 静态检查覆盖 15 个前端构建文件，18 个选定敏感标记均未命中。标记包含测试哨兵、历史文件任务及数据集编号、私人路径片段等。此检查不能代替 C 对自由文本的脱敏。

## 真实后端只读复核

Chrome 通过本地 Vite 的 `src/api/tasks.ts` 读取 A 的 7 个已授权任务，仅放行下列 5 类 GET 请求。未创建任务，未触发模型，未重传文件，未改动模型配置。未把真实响应或报告写入公开目录。

| 检查 | 结果 |
| --- | --- |
| 任务进度与结果 | 7 组均匹配来源和编号。5 个既有案例完成。同一中文 CSV 的两个任务分别为完成和待复核 |
| 时间线 | 7 个均被适配器接受，状态与任务相符 |
| JSON 报告 | 7 个均通过任务、案例或数据集、状态核对 |
| Markdown 报告 | 7 个均可读取。6 个内嵌 JSON 与独立 JSON 内容相同，另 1 个双列报告只有纯文本与任务编号，不能单独验证案例编号 |

A 分支 `7285055` 的报告调用链为 `backend/agent/workflow.py` → `team.render_report` → 存储 → `backend/api/routes.py`。代码可见的实现位于 `backend/mocks/team.py`，未发现独立的 `reports/render.py`。E 后续已经补充[正式报告模块与接入说明](report-handoff.md)，仍待 A 在集成环境中接入。

## 未完成的真实验收

1. 现有授权任务没有多工作表 Excel 诊断、运行失败或含有完整问题证据的待复核样本。需要 A 提供现成编号，B 确认行号映射。真实网络中断、刷新重放及切表竞态本轮只测了本机响应。
2. C 分支 `851243a` 尚未提供正式汇总，A 的单例脚本输出不能直接代替批次结果。需要 C 核对[文件协议](benchmark.md)、终评分母、配对范围、配置标识及脱敏规则。当前没有可报告的真实改进幅度、成功率或聚合结论。
3. 补全前后热力图还需 C 给出同坐标原值、遮蔽与预测。检测效果还需 D 的真实标签、验证样例及记录映射。没有真值时仅核对异常分数。
4. 基准评测阶段未验证真实管理员写入或新模型调用。公开部署结果以对应提交的 Pages 工作流为准。

## 本轮文件清单

下表按本次编辑范围列出文件。原工作区已有的未跟踪文件在表中也按修改计算。

| 范围 | 修改或新增 |
| --- | --- |
| 上传和报告 | 修改 `frontend/src/api/datasets.ts`、`api/tasks.ts`、`components/TaskReport.vue`、`utils/taskResults.ts` |
| 分栏入口 | 修改 `frontend/src/router/index.ts`、`views/SectionPreview.vue`、`views/BackendResults.vue` |
| 基准逻辑 | 新增 `frontend/src/types/benchmark.ts`、`utils/benchmark.ts`、`stores/benchmark.ts`、`mocks/benchmark.ts` |
| 基准界面 | 新增 `frontend/src/views/BenchmarkView.vue`、`components/BenchmarkCharts.vue`、`components/BenchmarkDrawer.vue` |
| 验证 | 新增 `frontend/tests/benchmark.spec.ts`。修改同目录下的 `upload.spec.ts`、`task-safety.spec.ts`、`backend.spec.ts` 及 `frontend/scripts/check-offline.mjs` |
| 文档 | 新增 `docs/benchmark.md` 和本文。更新 `frontend/README.md` 及 `docs/` 下的 `integration.md`、`stream-upload.md`、`charts.md`、`day2-api.md`、`next-steps.md` |
| 合成样例截图 | [批次概览](benchmark-overview.png) · [失败案例](benchmark-case.png) · [未配对](benchmark-unpaired.png) · [移动端](benchmark-mobile.png) |

本机生成的 `frontend/dist/`、`frontend/offline/DA-Agent.html`、`frontend/pages/index.html` 和 `.tools/stage9-qa/` 仅用于本地验证。

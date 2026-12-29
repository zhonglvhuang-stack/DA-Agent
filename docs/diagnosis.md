# 智能诊断与执行过程

本地版已支持 [B 的真实交接数据](report-handoff.md)。画像图例可按案例与问题类型跳转。缺失总数与证据示例条数分别展示。D 返回的逐行复核项支持展示异常类型、实际值、预期值与差值，待复核任务继续隐藏原始记录。

## 怎样复核

在工作台选择「离线演示」，打开「智能诊断」。以电商订单为例，筛选「重复标识」后点击「查看证据」，可以同时查看第 7 行和首次出现的第 2 行。两个订单编号都会高亮。用左右箭头按钮切换筛选范围内的问题，按 Esc 关闭。切换到「证据定位」可从完整问题清单选择条目。

离线样例按行号定位。演示用的严重程度按疑似异常、重复标识、缺失值分别设为高、中、低。执行过程展示固定规则和本地计算，未调用模型。联调版的严重程度与执行步骤均以服务响应为准。

在「后端联调」中按授权编号查询，点击「查看任务结果」或「查看执行过程」。查询中也能看执行阶段。暂停查询只停止前端读取。切换案例后必须重新选择任务。原始实录不在普通页面的请求范围内。

进度查询结束后，可以点击「读取后端时间线」，单次读取 `GET /api/tasks/{task_id}/timeline`。页面区分阶段和工具调用次数。响应为空、编号不符或请求失败时，保留已有进度并显示原因。模拟样例使用 `timeline.stages` 和 `timeline.tool_stats`，真实字段待 A 确认。

## 给 A、B 的字段对照

以下是前端用模拟响应验证的建议结构，真实任务仍待核对。进度和结果沿用 `GET /api/tasks/{task_id}` 和 `GET /api/tasks/{task_id}/result`，可在 `result`、`data` 或 `output` 内返回以下内容。

```json
{
  "task_id": "sample-042",
  "case_id": "demo_01",
  "status": "completed",
  "diagnosis": {
    "issues": [
      {"issue_id":"Q1","issue_type":"missing_value","severity":"high","field":"grade","suggestion":"核对原始登记表"}
    ],
    "evidence": [
      {"issue_id":"Q1","file":"scores.csv","row_ids":[0,"S-17"],"statistics":{"missing_count":2,"total":40}}
    ]
  },
  "original_rows": [
    {"file":"scores.csv","row_id":"S-17","values":{"grade":null}},
    {"file":"scores.csv","row_id":0,"values":{"grade":null}}
  ],
  "plan": {"steps":[{"title":"检查缺失","tool":"check_missing"}]},
  "tool_calls": [
    {"name":"检查成绩列","tool":"check_missing","input_summary":{"field":"grade"},"duration_ms":125,"status":"completed"}
  ],
  "verification": {"passed":true,"conclusion":"已核对两条记录的标识"}
}
```

- 问题与证据可以嵌套，也可以通过唯一的 `issue_id` 关联。独立证据没有唯一对应问题时单列。请保留稳定的 `row_id` 或 `row_ids`，跨文件时要给每条记录提供文件名。行索引、表格排序和预览位置都不能代替标识。
- 只在允许查看原件的任务中返回已脱敏的 `original_rows` 或 `profile.preview`。预览可不完整。未找到、标识有歧义或仅有统计证据时不补造记录。概览统计的是已收到的问题、字段与文件内去重的行标识，不能推断整表错误率。
- `needs_review` 只保留允许复核的字段、定位信息、判定依据和建议，不展示原始行及处理结果。验证失败时不展示问题明细、评测和下载入口。服务端仍需按权限裁剪响应。
- 规划只表明意图。执行记录按服务给出的顺序展示，状态、工具、耗时、参数摘要和失败原因按需返回。请用 `input_summary` 提供简短的公开参数摘要，以 `failure_reason` 提供可公开的失败原因。不要发送原始参数、提示词、密钥或工具原始输出。复核及失败状态不展示参数摘要。
- 建议在每次轮询和最终结果里给出当前完整的执行摘要。最终结果可覆盖进度中对应的分组。单纯的任务完成不能代表验证通过。

## 本机验证

在 `frontend/` 下用项目的 Node 24 执行以下命令。

```powershell
npm.cmd run build
npm.cmd run test:e2e -- tests/diagnosis.spec.ts tests/task-safety.spec.ts --workers=1
npm.cmd run build:pages
npm.cmd run test:offline
npm.cmd run test:pages
```

浏览器用例在本机拦截请求，测试数据见[诊断用例](../frontend/tests/diagnosis.spec.ts)。真实联调需要 A 提供可查询的任务编号和脱敏响应，并由 B 确认文件名与原行标识的对应关系。

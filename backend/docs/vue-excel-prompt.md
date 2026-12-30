# DA-Agent 前端适配提示词

请在 DA-Agent 的 Vue 3 + TypeScript 前端实现三种治理模式的 Excel 下载。沿用现有任务、轮询、SSE、报告预览和下载组件，不修改后端。用户点击时直接保存服务端返回的二进制文件，禁止用前端数据重建工作簿、改写单元格或重新运行任务。

## 接口和展示时机

沿用 `POST /api/tasks` 和 `GET /api/tasks/{task_id}/stream`。同一任务可以多轮规划和验证，按 stage 和事件名识别报告卡，不要写死第六条。最后一个报告阶段的 `message.data` 事件示例如下，实际 ID 由后端返回。

```json
{
  "event": "message.data",
  "stage": "report",
  "task_id": "a4283e60346e48af8b7611bbc0191d41",
  "data": {
    "kind": "report",
    "downloads": {
      "md": "/api/tasks/a4283e60346e48af8b7611bbc0191d41/report?format=md",
      "json": "/api/tasks/a4283e60346e48af8b7611bbc0191d41/report?format=json",
      "xlsx": "/api/tasks/a4283e60346e48af8b7611bbc0191d41/report?format=xlsx"
    }
  }
}
```

1. 仅在当前任务终态为 `succeeded`（前端 `complete`）且有有效下载地址时，在最终报告卡内添加一个按钮。保持 Markdown 预览、JSON 和 Markdown 下载原样。不要新增 SSE 连接、独立消息或自动下载。
2. 刷新、历史详情、断线恢复时，读取 `GET /api/tasks/{task_id}` 或 `GET /api/tasks/{task_id}/result` 顶层可选字段 `excel_url`。优先使用同一任务的 `data.downloads.xlsx`，缺失时回退至 `excel_url`。两个都没有就隐藏按钮，禁止拼接地址猜测旧任务已有文件。复核、失败和进行中的任务一律隐藏。任务切换时清理上个任务的链接和请求。
3. 按请求 mode 显示下列按钮文案。请求中如有 params.missing_rate 或 result.mode 为 controlled_completion，使用实验文案。

| 模式 | 按钮 | 对用户的说明 |
| --- | --- | --- |
| diagnose | 下载诊断标记 Excel | 问题格标黄，原值保留。附「问题明细」。 |
| completion | 下载补全后 Excel | 绿色表示补入的预测值，原有观测值保留。附「补全明细」。 |
| completion 遮蔽实验 | 下载实验对照 Excel | 原始数据页保留真值，另附「遮蔽实验对照」。 |
| anomaly | 下载异常复核 Excel | 红色优先复核，黄色建议复核。附「异常标记」和「复核清单」。分数表示异常程度，不能当作概率或已确认错误。 |

上传 XLSX 时，下载的是原工作簿副本。仅在目标页标记命中格，保留原有布局和其他工作表。明细页追加到末尾，同名自动加序号。蓝色表头、筛选和冻结首行只用于明细页。CSV、TSV、JSON、JSONL、NDJSON、旧版 XLS 导出的是所选表对应的默认网格 XLSX，旧版 XLS 不保留其他页和原格式。不要对用户宣称所有格式均可无损转换。

## 对照现有前端代码修改

- `frontend/src/api/http.ts` 将 RequestOptions.report 扩展到 `'json' | 'md' | 'xlsx'`。xlsx 的 Accept 设为 `application/vnd.openxmlformats-officedocument.spreadsheetml.sheet`，复用 apiUrl、AbortSignal 和现有 Blob 下载分支。保留现有 API 基址和代理，防止重复拼 /api。无需管理员令牌。
- `frontend/src/api/tasks.ts` 增加通用 ReportFormat 类型并扩展 ReportContext.downloads 和 report()。在 progressOf 和 result 中透传可选的 excel_url。Excel 必须有服务端下发的地址，严格匹配当前任务的 `/api/tasks/{task_id}/report?format=xlsx`。沿用路径检查，拒绝跨域、其他任务及错误格式。直接 GET 该相对路径。在现有 `file.text()` 之前加入专门分支，保留 md/json 原有校验。示意代码如下。

```ts
if (format === 'xlsx') {
  const expected = '/api/tasks/' + pathId(context.id) + '/report?format=xlsx'
  if (context.review || context.downloads?.xlsx !== expected) {
    throw new ApiError('当前任务没有可下载的 Excel 文件。')
  }
  const file = await request(expected, { signal, report: 'xlsx', timeout: 60000 })
  const mime = 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet'
  if (!(file instanceof Blob) || !file.size || file.type.split(';')[0].toLowerCase() !== mime) {
    throw new ApiError('未收到有效的 Excel 文件。')
  }
  return file
}
```

- `frontend/src/stores/tasks.ts` 的 downloads 目前只取 md 和 json。加入 xlsx，非流式恢复时也允许从正确任务的 excel_url 得到 xlsx。不要让该回退路径丢失原有 md/json 下载能力。保持 SSE 的任务 ID 校验、事件去重和历史恢复逻辑。
- `frontend/src/components/TaskReport.vue` 扩展 props、read(format) 和下载按钮。文件使用现有 createObjectURL、a.download、URL.revokeObjectURL，扩展名为 .xlsx。下载期间禁用重复点击，取消或卸载时终止请求，finally 中恢复按钮。禁止预览二进制。检查 `StreamFeed.vue`、`BackendResults.vue` 两处调用，传递 mode 和实验标识，用户只看到一个下载入口。
- 错误状态 404 提示文件不存在，409 提示当前无可下载 Excel，503 提示存储暂不可用。返回 JSON、HTML、空文件、地址不符或下载失败时禁止保存，提供可读提示，允许重试下载，不得重提任务。

请完成代码修改并运行项目已有的类型检查、测试和构建。至少覆盖三种模式、遮蔽实验、复核失败、无链接旧任务、跨任务地址、断线恢复、重复点击及错误响应。最后列出改动文件与验证结果。

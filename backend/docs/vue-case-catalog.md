# Vue 案例目录与治理过程回放

## 从案例找到任务

普通任务表单继续用 `GET /api/cases` 获取已注册案例。上传时用 `POST /api/datasets/upload` 获取 `dataset_id`。

管理员的案例总览页使用 `GET /api/cases/all`，需要在请求头传入现有的 `X-Admin-Token`。在 Swagger 的 Authorize 中可以临时填入后端配置的 `MODEL_ADMIN_TOKEN`。前端复用管理员输入的令牌，避免写入代码或 URL。权限错误返回 401，后端未配置令牌时返回 503。这个目录跨用户，拿到编号的获准设备能继续查询相应的预览和任务。

| 查询 | 响应 |
| --- | --- |
| `GET /api/cases/all` | `total` 为案例总数，`task_count` 为运行总次数，`items` 含所有案例及各自最近更新的任务 |
| `GET /api/cases/all?include_tasks=true` | 每个案例额外带 `tasks` 数组，按 `updated_at` 从新到旧排列，时间为 UTC。未运行返回空数组 |

同一案例重复运行只增加 `task_count`。同名上传按不同的 `dataset_id` 分开。目录仅含索引，原始行、任务目标、报告、实录和服务器路径均不在响应里。

| items 中的 kind | 展示和操作 |
| --- | --- |
| `preset` | 已注册案例，含可用的扩展案例。提交任务使用 `case_id` |
| `upload` | 上传过的文件，包括从未运行的文件。行列数和模式基于上传时选定的工作表。调用 `GET /api/datasets/{dataset_id}/preview?limit=20` 获取当前可用模式，可传 `sheet_index` 换表。提交任务使用 `dataset_id` 和所选工作表编号 |
| `history` | 只在历史任务中存在的案例。保留历史查询，禁用发起新任务 |

展示 `name`、`task_count`、`modes` 和 `latest_task?.status`。当 `available=false` 时展示 `reason` 并禁用提交。上传文件在目录中仅检查原件位置和大小，预览和提交时再校验内容。没有任务时省略 `latest_task`。有任务时，`latest_task` 和 `tasks[]` 中的每一项均含 `task_id`、`mode`、`status`、`stage`、`updated_at`。

## 从任务展示治理过程

新任务用 `POST /api/tasks` 返回的 `task_id`。历史任务用所选 `tasks[i].task_id`，查看历史无需重复提交，也不会再次调用模型。

| 任务接口 | 用途 |
| --- | --- |
| `GET /api/tasks/{task_id}/stream` | 用 EventSource 订阅或回放消息，收到 `task.end` 后关闭连接 |
| `GET /api/tasks/{task_id}` | 读取当前状态、阶段和说明，必要时轮询 |
| `GET /api/tasks/{task_id}/timeline` | 用 `events` 画阶段时间线，`rounds` 和 `tools` 展示轮数、耗时和验证状态 |
| `GET /api/tasks/{task_id}/result` | 终态后查看完整结果。执行中返回 409，失败时不提供未验证的工具输出 |
| `GET /api/tasks/{task_id}/report?format=md` | 仅在最后的报告卡片展示下载。支持 md 和 json，待复核时下载诊断说明，失败无报告 |

按 `message_id` 新建消息，合并 `message.data` 中的 data，追加 `message.delta` 的 text，收到 `message.end` 后用完整 text 替换。一次成功执行通常有画像与分析、计划、执行、验证、结论、报告六条消息。再次规划会追加一轮计划、执行、验证。按消息编号渲染，避免同类卡片互相覆盖。

恢复已缓存的消息时用 `?after=最后的事件编号` 续传。空页面从头订阅。旧任务缺少流式记录会返回 404，可用状态、时间线和终态结果恢复可用内容。管理员调试用的 `/trace` 可能含原始数据，不接入普通展示页。具体字段见 [Vue 流式接入说明](vue-stream-prompt.md)。

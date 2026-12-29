# DA-Agent 前端开发任务 · 治理过程流式展示与全量案例查询

请直接在现有 Vue 3、TypeScript、Pinia 前端中实现以下需求，完成代码修改、联调和测试。只修改前端，保留现有视觉风格、离线演示、模型选择、任务表单和报告下载能力。按当前分支实际代码调整文件位置。下文已经给出所需的后端接口契约。

## 1. 用户要看到的效果

用户提交治理任务后，立即进入“治理过程”。先出现一张“数据画像与质量分析”卡片，画像出来就展示行数、字段和统计，稍后把质量问题补进同一张卡片。第一张卡片完成后保留在页面上，下一张“治理计划”开始加载。工具执行、验证、结论、报告以同样方式按到达顺序追加。用户可以随时翻看已完成的内容。

每张卡片独立显示标题、轮次、状态、结构化数据和“详细解读”。文字随服务端推送逐段出现。不要等整个任务结束后统一渲染，不要在前端用定时器模拟进度。用户向上滚动时停止自动跟随，回到底部再恢复。只给最终报告或诊断说明提供下载按钮。

管理员可以打开“全部案例”，查看每个案例运行过几次，展开历史任务，点击一次运行即可回放同一个治理过程页面。查看历史禁止重新提交任务。

## 2. 先找到真正的在线入口

- 检查 `frontend/src/stores/tasks.ts` 的 `useTasks`、`submit`、`track`、`recover`、`pause`，以及 `views/BackendWorkspace.vue`、`BackendWorkbench.vue`、`BackendResults.vue`。在线新建和恢复任务共用一套订阅与卡片状态，别只改离线演示用的 `stores/workbench.ts`。
- 复用 `src/api/http.ts` 的 `apiBase`、`pathId` 和普通 JSON 请求方法。接口路径以下均以站点根为准，注意代理前缀，避免拼成两次 /api。不要写死 localhost 或端口。
- 普通用户继续用 `GET /api/cases`、`GET /api/models`。只保留后端现有的 diagnose、completion、anomaly 三种模式。若前端使用 impute、outlier 等内部名称，沿用 `api/catalog.ts` 的映射。

## 3. 一次提交，一条 SSE 连接，多条独立消息

1. 用户主动提交时只调用一次 `POST /api/tasks`，沿用现有请求体和防重复提交逻辑。收到 HTTP 202 后取 `task_id`，立即订阅 `GET /api/tasks/{task_id}/stream`，响应为 `text/event-stream`，无需管理员令牌。
2. 推荐用浏览器原生 EventSource。它是长连接，不能走现有等待完整 JSON 响应和短超时的 request 方法。若有代理，检查是否开启响应缓冲。普通状态轮询可作为兜底，不能阻塞首条消息或在回放尚未完成时提前清屏。
3. 每个 SSE 帧都有 `task_id`、`event_id`、`event`、`time`。除 task.end 外还有 `message_id`、`stage`、`round`。用 addEventListener 监听下表的自定义事件，解析 `JSON.parse(event.data)` 得到 e。不能只绑定 onmessage。

| 事件 | 必须执行的 UI 更新 |
| --- | --- |
| message.start | 按 e.index 创建新卡片，唯一键为 e.message_id，标题用 e.title。记录 e.stage、e.round，显示进行中 |
| message.data | 将 e.data 浅合并到当前卡片的 data。保留旧字段，同名数组直接替换。一个卡片会多次收到该事件 |
| message.delta | 仅向这张卡片的详细解读追加 e.text，保留换行，按纯文本渲染 |
| message.end | e.text 是完整定稿，替换已拼接文字，避免重复。按 e.status 更新本卡片，停止其加载动画，保持 SSE 连接 |
| task.end | 此事件没有 message_id。读取 e.status、e.message，关闭连接，按需拉取终态结果。不要新增卡片 |

示意代码仅演示事件的分发。请结合现有 store 完成生命周期管理、类型校验和错误处理。

```ts
activeStream?.close()
const stream = new EventSource(apiBase + '/api/tasks/' + pathId(taskId) + '/stream')
activeStream = stream
let lastEventId = 0
const names = ['message.start', 'message.data', 'message.delta', 'message.end', 'task.end']
for (const name of names) {
  stream.addEventListener(name, event => {
    const e = JSON.parse((event as MessageEvent).data)
    if (stream !== activeStream || e.task_id !== taskId || e.event_id <= lastEventId) return
    applyEvent(e)
    lastEventId = e.event_id
    if (name === 'task.end') stream.close()
  })
}
```

activeStream 要在开始订阅时指向当前连接，lastEventId 按任务独立维护。卡片使用响应式数组或 Map。若沿用 shallowRef，更新时替换引用，确保每段文字都能触发界面更新。不要把后端文字直接交给 v-html。

## 4. 六类卡片怎么展示

| stage | 标题 | 展示字段与交互 |
| --- | --- | --- |
| analysis | 数据画像与质量分析 | 先展示 file、rows、fields、metrics、missing、duplicates、iqr_outliers，按需用 distribution 绘图。后续合并 issues，保留画像。缺少统计时显示“暂无数据” |
| plan | 治理计划 | 展示 label、tool、params、parameters、context，清楚列出实际参数、取值和含义。不要展示工具选型理由，不补造默认参数 |
| execution | 工具执行结果 | 开始展示 tool、params，执行完成补充 metrics、distribution 等。verification 为 pending 时标记“已执行，待验证”，不能提前标为通过 |
| verification | 结果验证 | 单独展示 passed、checks、metrics、action。用同轮验证结果更新工具卡角标。通过后按实际返回展示 C 的 imputed_cells 或 D 的 review_rows、relationships。样例最多 10 条，不能把样例数当总数 |
| conclusion | 治理结论 | 逐段展示结论与复核建议。允许只有文字、没有 message.data |
| report | 治理报告 | 读取 data.downloads.md 和 data.downloads.json，只在该卡片提供原文件下载。kind 为 review 时改为“待人工复核 · 诊断说明” |

- 数字优先使用 display_value，图表用原始 value，名称、说明用 label、description。不要重复添加单位，0 和 false 都是有效值。长表默认折叠。文案统一使用“详细解读”，不出现“AI 解读”、模型身份、原始提示词、调试实录或整段 JSON。
- 正常单轮成功通常是 6 张卡片。第二轮会再次出现 plan、execution、verification，形成 9 张卡片。按 message_id 追加，按 round 关联同一轮，不能用 stage 当唯一键。失败、拒绝或复核按实际事件展示，不补齐不存在的卡片。
- 报告路径来自后端，复用现有下载方法，限定当前任务的 `GET /api/tasks/{task_id}/report?format=md` 或 `format=json`，避免拼错代理前缀。失败任务不提供下载。不要给普通用户展示 /trace。

## 5. 全量案例查询与历史回放

在管理员区域增加“全部案例”入口。普通用户的案例下拉框保持不变，全量查询失败也不能阻塞普通任务。

| 请求 | 用途 |
| --- | --- |
| GET /api/cases/all | 全量案例摘要，含每个案例最近更新的一次任务 |
| GET /api/cases/all?include_tasks=true | 同一目录，额外返回每个案例的 tasks 数组，按更新时间倒序 |

两个请求都需要请求头 `X-Admin-Token`。复用已有管理员令牌输入和安全传输限制。当前 `api/http.ts` 的 adminToken 白名单可能仅允许 /api/model-configs。请保留原有规则，只为 GET 且路径名精确等于 /api/cases/all 的请求增加许可，判断时分离查询字符串。不要向其他接口或 SSE 发送令牌，不要将令牌放进源码、URL、日志或持久化存储。401 提示核对令牌，403 提示访问受限，404 提示核对后端地址和版本，503 根据错误信息提示配置或服务问题。

响应类型可以参考以下定义。注意这个接口返回对象，原 /api/cases 返回数组，两者的解析逻辑应分开。

```ts
type Run = {
  task_id: string
  mode: 'diagnose' | 'completion' | 'anomaly'
  status: 'queued' | 'running' | 'succeeded' | 'needs_review' | 'failed'
  stage: string
  updated_at: string
}
type CatalogItem = {
  kind: 'preset' | 'upload' | 'history'
  name: string
  source: string
  case_id?: string
  dataset_id?: string
  available: boolean
  reason: string
  modes: Run['mode'][]
  file_type?: string
  rows?: number
  columns?: number
  sheet_index?: number
  task_count: number
  latest_task?: Run
  tasks?: Run[]
}
type CaseCatalog = { total: number, task_count: number, items: CatalogItem[] }
```

- 管理页需要展示历史时直接请求 include_tasks=true 即可，无需为每行再发请求。显示案例总数 total、运行总次数 task_count。每行显示名称、来源、可用模式、运行次数、最近状态和更新时间。按 dataset_id 或 case_id 标识案例，同名文件分开显示。未运行的显示“暂无任务”，允许 latest_task 缺省、tasks 为空。
- preset 用 case_id。upload 用 dataset_id，按需通过 `GET /api/datasets/{dataset_id}/preview?limit=20` 预览，可传 sheet_index，提交时以预览返回的 modes 为准。两个编号不能同时提交。history 或 available=false 时显示 reason 并禁用新建，保留查看已有任务的入口。
- 展开案例后显示每次运行的模式、状态、阶段、时间和“查看过程”。点击时使用所选行的 task_id，调用与新任务共用的恢复逻辑。运行中的任务会从头补齐已产生的事件并继续实时更新，已结束的任务回放到 task.end。不要默认跳至最近任务，不要重新 POST。管理员退出时清理目录和相关缓存。

## 6. 断线、刷新与旧任务

- 一次只维护当前任务的一条连接。切换任务、暂停或离开任务工作区时关闭旧连接，取消旧请求并忽略过期回调。关闭连接仅停止收看，不能把后端任务标记为取消。
- 刷新时恢复 task_id。若卡片为空，从头订阅。只有已保留卡片及游标才用 `?after=最后处理成功的事件编号`。EventSource 短暂断线会自动携带 Last-Event-ID 重连，用 task_id 与 event_id 去重，避免同时创建第二条连接。
- 原生 EventSource 的 onerror 不能直接读取 HTTP 状态。连接持续失败或历史任务没有流式记录时关闭连接并降级。用 `GET /api/tasks/{task_id}` 查询状态，用 `GET /api/tasks/{task_id}/timeline` 展示 events、rounds 和 tools。终态后调用 `GET /api/tasks/{task_id}/result` 读取完整结果，409 表示尚未结束。保留已收到的卡片，不伪造缺失的过程。历史无流时仅在终态确认有报告或诊断说明后显示最终下载入口。
- 将后端 succeeded、needs_review、failed 映射到项目已有的完成、待复核、失败状态。分清消息状态与任务状态，单条 message.end 不代表任务结束。

## 7. 验收并交付

1. 用已有任务回放，或用测试事件逐段验证。第一张卡先出现画像，随后补充问题，第二张卡出现前第一张已可阅读。只在 task.end 后结束订阅。检查长任务不会被普通请求超时截断。
2. 覆盖单轮 6 张、两轮 9 张、验证失败、待复核、下载、刷新、断线重连和快速切换任务。确保文字不重复、不同轮次不覆盖、旧任务不串入新页面。
3. 核对全量目录的同名上传、零次运行、历史不可重跑及权限错误。用浏览器 Network 确认回放只发 GET，普通请求不携带管理员令牌。优先使用现有历史任务，避免测试时产生新的付费模型调用。
4. 在 frontend 下运行 npm run build 和项目可用的相关测试。交付时列出改动文件、测试结果、未验证项和联调步骤。若运行中的后端缺少 /api/cases/all，保留实现并注明需要加载新版后端，不要用假数据冒充联调结果。

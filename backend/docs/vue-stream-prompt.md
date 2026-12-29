# DA-Agent · Vue 任务页适配提示词

自定义数据集的上传、预览、选表和提交方式见 [上传适配提示词](vue-upload-prompt.md)，创建任务后共用下面的消息流。

请在现有 Vue 工程中直接实现以下改动并运行构建和测试。保留现有 API 基地址、代理、任务表单、案例与模型选择、下载逻辑和整体视觉风格。只改前端，不创建另一套后台或模拟进度。

## 交互目标

用户提交一次任务，后台按执行顺序推送多条独立消息。每条消息有独立标题、状态、结构化数据和可逐段追加的「详细解读」。保留已完成的消息，当前消息显示加载态。仅当用户本来就在底部时自动跟随。允许查看上一条、展开表格、切换任务。只在最后一条报告消息显示下载按钮。不要展示 AI 身份、选型理由、原始模型请求、内部调试实录或 JSON 大段原文。所有内容按纯文本渲染，禁止将任意输出传给 v-html。

## 接口变更

沿用 POST /api/tasks 的 202 响应，读取 task_id。立即建立一条 GET /api/tasks/{task_id}/stream 连接，响应为 text/event-stream。不要用普通 Axios 等待请求结束。可以用浏览器原生 EventSource，地址拼接复用现有 API 根地址，检查是否已有 /api 前缀，避免重复。若项目使用反向代理，确保允许流式响应、关闭响应缓冲并保留 Last-Event-ID。此接口不需要管理员令牌。后端已允许 Last-Event-ID 跨域头。

一次只维护当前任务的一条连接。每次切换、离开页面和组件卸载时关闭旧连接。不要因断开而重新 POST。页面刷新时可从路由或本地状态恢复 task_id，清空当前卡片并从头订阅同一个任务，服务端会重放历史事件。若同时持久化了已渲染卡片和游标，才使用 ?after=最后的事件编号。没有卡片时切勿只恢复游标。

## SSE 协议

必须使用 addEventListener 监听以下五种自定义事件，不能只写 onmessage。每帧用 JSON.parse(event.data) 得到对象 e，SSE 的 id 与 e.event_id 一致。从 1 递增，按 task_id + event_id 去重，忽略旧任务回调。每个对象有 task_id、event_id、event、time（UTC）。除 task.end 外，另有 message_id、stage、round（非轮次阶段为 0）。

| 事件 | 处理 |
|---|---|
| message.start | 以 e.message_id 作唯一键，按 e.index 新建一条消息，显示 e.title。round > 0 时标出第几轮。 |
| message.data | 将 e.data 的字段浅合并到对应消息的 data，不覆盖此前其他字段。同名数组以最新数组为准。不能为每个 data 创建新消息。 |
| message.delta | 仅把 e.text 追加到对应消息的详细解读，保留换行。直接用服务端节奏，无需再切字模拟打字。 |
| message.end | e.text 为完整定稿，用它替换已拼接的文本，不能再追加。e.status 可能为 completed、rejected、needs_review 或 failed。关闭该消息的加载态。 |
| task.end | 没有 message_id。显示 e.status 与 e.message，关闭 EventSource。不要额外增加第七条卡片。 |

## 卡片字段与展示

补全和异常检测参见 [C、D 联调说明](cd-integration.md)。第三条展示工具统计，第四条验证通过后可用 imputed_cells 或 review_rows 展示少量示例。完整结果按需读取 /result。

1. analysis 数据画像与质量分析。先展示 file、rows、fields、metrics、missing、duplicates、iqr_outliers，随后在同一条追加 issues 和详细解读。fields 是本次分析字段，可能只覆盖部分原表。issues 每项含 id、field、count、status、issue。count 为空时不要推断为零。先展示待核查问题数，问题描述如与详细解读重复，只在展开区显示。distribution 每行有 values、count、sample_lines，可展开为联合分布表或绘图。不要把未返回的组合自动视为 0。
2. plan 治理计划。展示 label、tool、params、parameters 和 context。params 是实际调用参数，可能为空。parameters 是便于展示的名称、取值和说明，可能包括检查范围等上下文。不要展示 reason，也不要补造默认算法参数。
3. execution 工具执行结果。展示 tool、params、metrics、distribution 和解读。verification 为 pending 时标记“已执行，待验证”。收到同一轮 verification 后更新角标。执行完毕不能直接标为验证通过。
4. verification 结果验证。显示 checks 各项的 label、passed，展示整体 passed、metrics、action 和详细解读。按实际布尔值展示。与执行结果分两条渲染。
5. conclusion 治理结论。展示逐段推送的结论和建议。可能只有文字，没有 message.data。
6. report 治理报告。收到 data.downloads 后再显示按钮，md 和 json 是相对于后端站点根目录的下载路径。用现有后端下载方法获取原文件，不要把前端消息拼成报告。kind 为 review 时标注“待人工复核 · 诊断说明”。失败时没有下载入口。

用 metrics 和 parameters 中的 display_value 作紧凑展示，value 用来计算与绘图，label 和 description 解释指标。不要重复添加百分号或单位。工具名称、返回数量、耗时和核验结果要清晰。前端负责画图。每轮追加 plan、execution、verification 三条消息。不要写死六条；单轮成功为六条，两轮成功为九条。异常按实际收到的消息停止，禁止伪造成功结论。

## 断线与联调

原生 EventSource 自动重连会携带 Last-Event-ID。网络中断时显示“正在重连”，不要同时再开另一条连接。永久失败、历史任务没有流（404）或长时间无进展时使用现有 GET /api/tasks/{task_id}、/timeline 和终态 /result 做降级；task.end 后立即 close()。注意原生 EventSource 的 onerror 不能直接取得 HTTP 状态。如需确认 404，使用可读状态的 fetch 流或旧接口降级。不要把 SSE 注释心跳显示成卡片。

可用本机已完成的电影双列诊断任务编号，直接 GET /api/tasks/{task_id}/stream 联调，无需重新提交或调用模型。单轮成功时应收到 6 条消息，画像含 761 条记录、2 个分析字段，验证有 3 项，最终返回两种下载。历史重放只保证内容和顺序，不复现原模型等待时间。

新建任务时从 GET /api/cases 中选择“传记电影 · 双列一致性诊断”，可使用返回的 goal 预填目标，沿用 GET /api/models 的可用配置。新请求会产生实际模型用量。示例为

~~~json
{"case_id":"0abfd232-1e15-4abf-ac9b-d36786828da0","mode":"diagnose","goal":"检查 biopics.csv 中 race_known 和 subject_race 的字段关联一致性，给出数量和复核建议。","params":{},"model_id":"deepseek-flash"}
~~~

请验证分段出现、刷新、断线重连不重复、切换任务不串流、复核与失败分支、报告下载和前端构建。完成后列出改动和验证证据。

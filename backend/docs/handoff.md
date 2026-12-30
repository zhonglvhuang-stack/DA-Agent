# DA-Agent · A 与 B、C、D、E 的联调约定

## 画像分析、规划与结果解释

选择案例和提交任务的接口不变。一次直接成功的任务依次经过 `queued → profile → analyzing → planning → executing → verifying → explaining → report → done`。若预检通过或 D 要求继续，只重复规划、执行和验证，最多三轮。

| 结果字段 | 用途 |
|---|---|
| `analysis.source`、`analysis.attempts` | 画像分析来源及每次调用的用量、耗时、错误。原始分析回复只在管理员实录中 |
| `candidate_issues[]` | 模型提出的假设 `hypothesis`、核查建议 `suggestion`、证据编号 `evidence_id` 和后端回填的 `evidence`。状态 `pending` 表示待确认，不计入已证实问题数 |
| `issues[]` | B 的问题证据或通过验证的规则检查结果，和候选问题分别展示 |
| `rounds[]`、`executions[]` | 仅统计规划轮次和工具执行。候选问题每轮可见，预检后的问题证据也会传入下一轮 |
| `explanation` | 成功任务的客观摘要 `summary`、汇总字段 `facts` 和来源。模型解读 `interpretation`、建议 `recommendation` 和降级提示 `warning` 均为可选字段 |

B 的画像沿用 file、rows、fields、missing（按字段计数）、duplicates。可选 iqr_outliers 为按字段统计的四分位距围栏外观测数，作为筛查线索。可选 issues 中带 issue 和 evidence 的条目也可被引用。无依据时允许空候选列表。模型只能引用程序生成的证据编号，文字假设仍须复核。

分析失败或引用不存在、重复的证据编号时转人工，不执行工具。解释只接收用户目标和已通过验证的结果汇总，不传预测矩阵、逐行分数或隐藏真值。解释失败保留本地摘要与 warning。回放和无模型模式按当前数据生成本地候选及摘要，来源为 local。历史记录可能没有新增字段。前端将模型文本按纯文本渲染。

main.py 将 C、D 工具函数直接登记在 Modules 中。工具函数按下表接收参数。工具开发者可以使用 DataFrame、NumPy 或其他内部结构，交给控制器的记录需要能写入 JSON。不要向模型提供参考答案、被遮蔽的原值或注入标签。

| 负责人 | 函数及输入 | 返回内容 |
| --- | --- | --- |
| B | list_cases() | 公开的 case_id、name、source、modes、reason 字典列表 |
| B | load_dataset(case_id) | 测试行列表与文件元信息二元组，保留 row_id |
| B | profile_dataframe(rows, meta) | 字段类型、缺失率、数值分布、重复统计和格式风险。详见 [B 接入说明](b-integration.md) |
| B | run_rule_checks(rows, profile) | 分组问题，含 issue、issue_type、file、field、count、evidence、severity、description 和 recommended_action |
| C | prepare_completion(rows, profile, params) | 遮蔽后的 MaskedTable 与可见掩码 |
| C | run_completion(masked, mask, params) | 真实补全或人工遮蔽实验的 prediction、imputed_mask、feature_names、row_ids 等 |
| D | prepare_anomaly(rows, profile, params) | 带稳定行号的 DataFrame 和候选关系 |
| D | run_anomaly(frame, analysis, params) 直接调用 detect_for_a | predictions、issues、summary、relationships、metrics，兼容 scores、labels、row_ids |
| D | verify_result(context, result, checks) | D 按工具核对执行前原表和结果，返回 passed、checks 和 reason |
| A | agent.report.render_report(record) | 从同一份任务数据生成 json 和 md |

## C、D 联调

生产入口在 main.py 的 TEAM 中直接登记函数，详见 [函数、参数及前端适配](cd-integration.md)。每个任务保留稳定行号，禁止直接覆盖原数据。使用 demo_01 的 12 行合成数据可测试遮蔽补全及异常检测。上传表还支持真实缺失补全。无需启动单独的算法服务。

## 管理员查看执行实录

轮询到 succeeded、needs_review 或 failed 后，携带 X-Admin-Token 请求 GET /api/tasks/{task_id}/trace?format=html 下载报告，format=json 返回结构化实录。Vue 使用受控的管理员请求下载 Blob，令牌不要放进 URL 或打包进代码。未结束返回 409，旧任务缺少实录返回 404。普通用户继续使用 /report 和 /result。接入新工具时让输入输出保持 JSON 可序列化，在内部判断处调用 agent.trace.note 记录规则和实测值。不要把连接配置、凭据或异常原文传入 note。

## 持久化和报告

后端使用 MySQL，E 仍通过 HTTP 获取状态、结果和报告。健康检查新增 storage 字段，正常为 mysql。后端运行期间存储不可用会返回 HTTP 503 和 STORAGE_UNAVAILABLE。获取报告的接口、文件名和格式保持不变。正式入口与模拟团队共用 agent/report.py 生成 JSON 和 Markdown，前端通过报告接口下载。离线演示数据不会自动导入。

## Vue 如何选择模型

在原有五个业务接口外增加 GET /api/models。E 在页面初始化时读取一次，models 数组用 id 作为下拉选项的值，model 作为显示文本。configured 仅表示后端鉴权配置齐全，未配置的选项应禁用。日常任务页面无需知道供应商地址和密钥。

~~~javascript
const base = "http://127.0.0.1:8000"
const catalog = await (await fetch(base + "/api/models")).json()
const selectedId = catalog.default_model_id  // 用户选择后换成对应的 models[i].id
const response = await fetch(base + "/api/tasks", {
  method: "POST",
  headers: { "Content-Type": "application/json" },
  body: JSON.stringify({
    model_id: selectedId,
    case_id: "demo_02",
    mode: "diagnose",
    goal: "检查缺失和重复",
    params: {}
  })
})
const data = await response.json()
if (!response.ok) throw new Error(data.message)
console.log(data.task_id, data.model_id, data.status)
~~~

省略 model_id 时使用第一项启用配置。没有启用的数据库配置时列表只显示 mock。管理页面使用 [模型配置管理接口](model-configs.md) 保存、测试和更新配置。模型不存在或未启用返回 422 INVALID_MODEL。一个任务始终使用同一配置。页面切换下拉框仅影响下一次提交。状态和结果里都能看到 model_id，详情在 rounds[].attempts、rounds[].plan 和 executions 中。

## 前端和验证联调

- E 使用 fixtures/requests.json 的请求体和 docs/openapi.json。诊断与异常参数固定为空对象。补全遮蔽率仅允许 0.1、0.2、0.3，seed 为整数。
- D 可以把遮蔽率改为 0.8，预期 HTTP 422。运行 python -m pytest -q 可以复查非法计划、错误掩码、超时及失败停止。若需要人工复核，页面显示 message，不显示已处理成功。
- 三个标识各司其职。case_id 选择案例，task_id 区分运行，row_id 指向原始记录。日志、下载与页面均应引用同一次任务。
- A 维护接口。字段变化后运行以下命令刷新接口文件，再通知 E 更新类型、D 复测。

~~~powershell
python -c "import json,pathlib; from main import app; pathlib.Path('docs/openapi.json').write_text(json.dumps(app.openapi(),ensure_ascii=False,indent=2),encoding='utf-8')"
~~~

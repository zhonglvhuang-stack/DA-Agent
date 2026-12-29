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

当前 Python 入参形状采用适配层约定，便于离线开发。组员交付不同类型时，在 main.py 引入转换函数即可。工具开发者可以使用 DataFrame、NumPy 或其他内部结构，交给控制器的记录需要能写入 JSON。不要向模型提供参考答案、被遮蔽的原值或注入标签。

| 负责人 | 函数及输入 | 返回内容 |
| --- | --- | --- |
| B | list_cases() | 公开的 case_id、name、source、modes、reason 字典列表 |
| B | load_dataset(case_id) | 测试行列表与文件元信息二元组，保留 row_id |
| B | profile_dataframe(rows, meta) | 至少提供 rows 数量和 fields 字段名列表，可带 file、missing、duplicates、issues |
| B | run_rule_checks(rows, profile) | 问题字典列表，包含 issue、file、field、evidence、description |
| C | prepare_completion(rows, params) | 已遮蔽的二维列表和布尔可见掩码。隐藏值为 None，可见位置为 True |
| C | run_completion(masked, mask, params) | prediction、checks、metrics 等。真值由评价侧单独保管 |
| D | prepare_anomaly(rows) | 二维特征列表与 row_id 列表 |
| D | run_anomaly(features, row_ids, params) | scores、labels、threshold、row_ids、metrics 等 |
| D | verify_result(context, result, checks) | passed 布尔值、非空 checks 布尔字典和 reason。可选 continue 仅在验证通过时请求继续 |
| E | render_report(record) | 字符串字典，键为 json 和 md。同一份任务数据生成两种文本 |

prepare_completion、prepare_anomaly 和 list_cases 是本工程为适配数据准备而增加的函数。其他人无需单独部署服务。凡涉及实验副本，保留稳定行号并使用新副本操作。真实实现接入前核对掩码含义、二维形状、空值和异常参数约定。

## 逐个替换

例如 C 已交付相同签名的 run_completion。保留其余模拟模块，在 main.py 创建 app 之前插入以下两行导入和一行替换。示例模块名按实际代码修改。

~~~python
from dataclasses import replace
from tools.completion import run_completion

TEAM = replace(TEAM, run_completion=run_completion, source="mixed")
~~~

重启后用 demo_01 的补全请求验证。所有模拟项替换并通过真实案例后才将 source 改为 real。部分模拟时保留 mixed，记录实际采用的函数版本。不要把模拟补全的零填充或模拟异常的阈值判断当成 TensorLy 或 PyOD 试验结果。

## 管理员查看执行实录

轮询到 succeeded、needs_review 或 failed 后，携带 X-Admin-Token 请求 GET /api/tasks/{task_id}/trace?format=html 下载报告，format=json 返回结构化实录。Vue 使用受控的管理员请求下载 Blob，令牌不要放进 URL 或打包进代码。未结束返回 409，旧任务缺少实录返回 404。普通用户继续使用 /report 和 /result。接入新工具时让输入输出保持 JSON 可序列化，在内部判断处调用 agent.trace.note 记录规则和实测值。不要把连接配置、凭据或异常原文传入 note。

## 持久化和报告

后端使用 MySQL，E 仍通过 HTTP 获取状态、结果和报告。健康检查新增 storage 字段，正常为 mysql。后端运行期间存储不可用会返回 HTTP 503 和 STORAGE_UNAVAILABLE。获取报告的接口、文件名和格式保持不变。E 的 render_report 只需返回两种文本，由 A 和最终任务状态一起入库。离线演示数据不会自动导入。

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

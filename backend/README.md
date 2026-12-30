# DA-Agent 后端

可独立运行五人 Vue 方案中 A 的任务控制流程。开发环境使用 Python 3.12。FastAPI 将原始文件、任务快照、报告、调试实录保存到本地磁盘，MySQL 管理任务摘要、事件与文件索引。详见[存储与前端接口](docs/storage.md)。独立演示 demo.py 仍将结果保存至 outputs。main.py 已接入 [B 的读取、数据画像和四类规则检查](docs/b-integration.md)、C 的 TensorLy 补全和 D 的异常检测、验证。demo.py 仍用于模拟联调。

请先阅读 [C、D 集成和前端参数说明](docs/cd-integration.md)。首次安装或更新后在 backend 执行 `python -m pip install -r requirements.txt`。工具源码和依赖清单都在 backend 内。

## 系统提示词

在 [agent/prompts](agent/prompts) 目录分别编辑以下三个 UTF-8 文件。保存后重启后端，新任务将采用新版本。启动时若文件缺失、无法解码或内容为空，报错会指出文件名。

| 阶段 | 提示词文件 | 修改时须保留的输出字段 |
|---|---|---|
| 数据质量分析 | [analysis.md](agent/prompts/analysis.md) | candidate_issues，以及各项的 evidence_id、hypothesis、suggestion |
| 治理规划 | [planner.md](agent/prompts/planner.md) | tool、params、reason |
| 结果解释 | [explanation.md](agent/prompts/explanation.md) | interpretation、recommendation |

每个文件的正文直接作为 system 消息发送。加载时去掉首尾空白，保留内部换行。标题、注释和代码围栏也会发送给模型。格式重试时追加的通用提醒放在 [加载模块](agent/prompts/__init__.py) 的 RETRY_SUFFIX。任务目标、画像和验证结果由各阶段动态组装为 user 消息。

修改后可在 backend 目录运行 `python -m pytest -q tests/test_prompts.py`，用本地模拟服务检查三个阶段及格式重试的请求内容。该测试不评价模型的回答质量。

## 上传与诊断

先 POST /api/datasets/upload，再 GET /api/datasets/{dataset_id}/preview。用 dataset_id 替代 case_id，按预览返回的 modes 提交 diagnose、completion 或 anomaly 任务，可按 sheet_index 选表。上传文件支持 CSV、TSV、XLSX、XLS、JSON、JSONL 和 NDJSON，检查真实缺失、业务字段重复、类型或格式异常及数值离群，不改写原表。详见 [Vue 上传适配提示词](docs/vue-upload-prompt.md)。启动时会自动创建 governance_datasets 表。原件位于 STORAGE_ROOT/uploads/文件类型/，使用随机编号命名。JSON 原件另存于 uploads/json/raw/，与离线元数据索引分开。预览接口沿用局域网访问限制，持有数据集编号的获准设备可以读取预览，当前没有按用户隔离。模型会接收任务目标、文件名、列名、统计摘要和聚合证据。

## 任务消息流

创建任务后用 GET /api/tasks/{task_id}/stream 订阅 SSE。详见 [Vue 接入提示词](docs/vue-stream-prompt.md)。回放页生成在 outputs/stream/<task_id>/index.html，可离线打开。运行 python record_stream.py 会新建电影诊断任务、实际调用模型并重新录制。

## 使用 MySQL 启动后端

**已有部署请保留原配置。** 原先未显式设置库名的实例，升级前请在 .env 指定 `MYSQL_DATABASE=data_governance`，并沿用原 STORAGE_ROOT、密钥和 Python 解释器。项目改名不会迁移数据库或历史文件。已有表保留 `governance_` 前缀。

在后端根目录（含 main.py）执行下方命令。新环境默认连接本机 127.0.0.1 的 3306 端口，使用数据库 `da_agent`。首次运行时填写 .env 中的 MYSQL_USER 和 MYSQL_PASSWORD。包含空格、# 等特殊字符的密码建议用单引号包围。已有系统环境变量优先于 .env。不要把 .env 提交到 Git。

~~~powershell
if (!(Test-Path .env)) { Copy-Item .env.example .env }
# 在本机 .env 填写连接信息后运行。首次安装可执行 python -m pip install -r requirements.txt
python manage_db.py --init-secrets
python -m uvicorn main:app --host 127.0.0.1 --port 8001
~~~

启动时自动检查连接，库不存在时建库，并执行 [建表 SQL](agent/schema.sql)。账户需要有对应库的建库建表、外键引用、查询、插入、更新及配置表的删除权限。manage_db.py 可单独验证连接并初始化，重复运行保留已有数据。服务启动后访问 [健康检查](http://127.0.0.1:8001/health)，应返回 storage 为 mysql。服务连接失败时不会切回本地文件。

| 表名 | 数据 |
| --- | --- |
| governance_model_configs | 前端保存的地址、模型 ID、加密密钥、超时和启用状态 |
| governance_tasks | 任务编号、模式、数据来源、模型、状态和快照摘要 |
| governance_events | 每次状态变化及 UTC 时间，按 event_id 查看处理顺序 |
| governance_datasets | 上传文件的相对路径、校验值、表结构及行列数 |
| governance_files | 快照、报告和调试实录的本地文件索引 |

[MySQL 存储实现](agent/mysql_store.py) 以 task_id 关联任务、事件与 governance_files。文件校验通过后在同一事务提交状态和索引。模型配置独立保存。B 的输入数据来源保持不变。前端继续调用原有 HTTP 接口。

~~~sql
-- 已有实例请按 MYSQL_DATABASE 的实际值选择库
USE da_agent;
SELECT task_id, case_id, mode, model_id, status, stage, updated_at
FROM governance_tasks ORDER BY updated_at DESC LIMIT 10;
SELECT event_id, task_id, stage, message, recorded_at
FROM governance_events ORDER BY event_id DESC LIMIT 20;
~~~

可选的历史导入命令为 `python manage_db.py --import-outputs`。只导入 outputs 中已结束的任务、事件、已有报告及开启采集时的实录，重复编号跳过，保留原文件。联调数据仍标记为模拟来源。只在需要查询或回放旧文件任务时执行。文件版旧记录可能没有 model_id。

## 离线演示与模型选择

在本机 PowerShell 运行以下命令，无需 Vue、模型密钥或外网。

~~~powershell
python demo.py
~~~

脚本会临时启动本地 Chat Completions 模拟服务，演示 Vue 先取得模型列表、再按任务单选。补全任务选 precheck，诊断和异常任务选 direct。以补全任务为例，打开输出目录的 task.json，依次查看下面的字段。

| 字段 | 含义 |
| --- | --- |
| rounds[0].attempts | 选中模型的回复、错误、重试、用量和耗时。正文在 content |
| rounds[0].model_id | 前端指定的模型配置别名，此处为 precheck |
| executions[0] | 实际执行的规则检查及 D 的验证结论 |
| rounds[1].plan | 第二轮选择补全，参数须与原请求一致 |
| executions[1] | 实际执行补全、耗时及验证结果 |
| result | 只有成功任务才包含最终工具结果 |

控制器在画像后调用 [问题分析器](agent/analysis.py)，把待确认的候选问题与 B 的证据分别交给规划器。只有目标工具验证通过且不再继续时才解释结果。正常单轮任务调用同一模型三次，分别用于分析、规划和解释。每阶段格式错误可重试一次，网络错误不切换服务。详见 [联调约定](docs/handoff.md)。

## 测试与前端联调

~~~powershell
# 本地单元测试
python -m pytest -q tests/test_backend.py
# 开启 MySQL 集成测试，使用临时目录和随机端口，测试结束后关闭临时实例
$env:MYSQL_TEST_SERVER = 'E:\mysql-8.4.4-winx64\bin\mysqld.exe'
python -m pytest -q
~~~

打开 [Swagger](http://127.0.0.1:8001/docs)，在 POST /api/tasks 点 Try it out，选样例后点 Execute。复制 task_id，查询进度、结果并下载报告。浏览器联调默认允许本机 5173 端口。当前服务用于本机单进程开发，普通任务接口未启用用户鉴权，管理和实录接口需要管理员令牌。重启后已完成记录可查询，中途被中断的任务需要重新提交。

| 请求 | 用法 |
| --- | --- |
| GET /health | 查看工具来源 source、规划来源 planner_source 和模型名称 |
| GET /api/models | 取得模型选项和默认配置编号。查询已启用的数据库配置，不向模型发送请求 |
| GET /api/cases | 获取案例编号与可用模式，不能传本机路径 |
| GET /api/cases/all?include_tasks=true | 管理员查看全部案例与任务索引。省略查询参数只带每个案例的最近任务。[目录与过程回放](docs/vue-case-catalog.md) |
| POST /api/tasks | 提交 [请求样例](fixtures/requests.json)，HTTP 202 表示入队，422 表示请求有误 |
| GET /api/tasks/{task_id}/stream | SSE 实时接收或回放各轮消息，支持按事件编号续传 |
| GET /api/tasks/{task_id}/timeline | 获取阶段时间、轮数、工具耗时和验证状态 |
| GET /api/tasks/{task_id} | 建议每两秒查一次。queued 和 running 继续轮询，succeeded、needs_review、failed 停止 |
| GET /api/tasks/{task_id}/result | 终态后获取执行记录。待复核与失败任务不发布未验证的工具输出 |
| GET /api/tasks/{task_id}/report?format=md | format 可用 md、json 或 xlsx。待复核只提供诊断说明，未就绪的格式返回 409 |

三种模式验证成功后，最后一条报告消息的 `data.downloads.xlsx` 和任务状态的 `excel_url` 指向同一个文件。文件保存在服务器，沿用 governance_files 元数据及完整性校验。历史任务无链接时不显示 Excel 按钮。[前端适配提示词](docs/vue-excel-prompt.md)

原始数据页仅标记命中格，不新增列，不套用附表样式。诊断标黄并附「问题明细」。真实补全只在所选列的缺失格写入预测值并标绿，附「补全明细」。模拟遮蔽保留原值，附「遮蔽实验对照」。异常检测按优先级标红或标黄，附「异常标记」和「复核清单」。仅附表使用蓝色表头、隔行底色、筛选和冻结首行。XLSX 在副本上保留原有样式和其他工作表，附表同名时加序号。CSV、TSV、JSON 系列和旧版 XLS 以默认网格导出所选表，旧版 XLS 不保留其他页或格式。上传文件始终不覆盖。

仅 demo.py 生成独立的 outputs/<task_id>/ 目录。events.jsonl 记录阶段和时间，task.json 记录完整决策，report.json 和 report.md 来自同一快照。可将 [接口定义](docs/openapi.json) 和 [模块交接说明](docs/handoff.md) 发给队友。

## 前端管理模型配置

请查看 [模型配置管理接口和 Vue 示例](docs/model-configs.md)。管理接口位于 /api/model-configs，支持查询、新增、局部修改、删除、草稿测试及已保存配置测试。首次初始化会在后端 .env 生成 MODEL_ADMIN_TOKEN 和 MODEL_ENCRYPTION_KEY。Swagger 的 Authorize 使用 MODEL_ADMIN_TOKEN。主密钥只在后端保留，换机时和数据库一起备份并单独保管。

保存配置后通过 GET /api/models 刷新任务下拉框。数据库配置即时生效，已提交任务保留原有选择。应用默认绑定回环地址，常规任务接口仍仅用于本地开发。测试连接会向指定模型发出短请求，可能消耗额度。

## 模型选择与回放

服务每次从 MySQL 读取已启用的配置，按创建时间排序。前端在 model_id 中指定配置编号，省略则使用第一项。没有启用项时由本地规划器选择目标工具，main.py 仍然运行实际的 C、D 算法。模型连接失败不会自动切换其他服务。

本机服务可以直接填写 http://127.0.0.1:3425/v1、http://localhost:11434/v1 或 http://[::1]:8080/v1。更改端口后重新填写对应密钥，匿名服务可传 null。保存后刷新 GET /api/models 即可，无需重启。

若要回放，在 .env 中把 REPLAY_TASK 设为已成功的任务编号，重启后提交相同治理参数，省略 model_id 或指定 replay。系统只复用计划，重新校验并执行本地工具。清空该项并重启即可恢复。demo.py 始终走独立的本地单选示例。

main.py 的健康检查返回 source=integrated，上传任务标记 source=upload，独立模拟环境标记 source=mock。planner_source 独立标注 mock、mock-http、live 或 replay。live 表示配置为在线请求，实际成功与否见每一轮的 attempts。

## 建议先读的代码

1. [控制循环](agent/workflow.py) 负责阶段切换、验证、最多三轮、停止和报告发布。
2. [任务规划](agent/planner.py) 与 [兼容客户端](agent/llm_client.py) 只请求绑定的模型，保留每轮结果，格式错误时重试一次。
3. [工具路由](agent/tool_router.py) 只允许本地登记的工具，执行前检查模式、参数、掩码和特征。模型不能指定代码与路径。
4. [接口与数据约束](contracts.py)、[API](api/routes.py)、[模块注入](agent/ports.py) 和 [模拟实现](mocks/team.py) 是协作边界。
5. [自动化测试](tests/test_backend.py) 覆盖三种模式、按任务选择模型、失败时不切换服务、原件不变、错误掩码、停止条件、回放和函数输入输出注释。

## 在新电脑重建

从工程目录执行 conda env create -f environment.yml，再执行 conda activate DA-Agent。也可以在已有 Python 3.12 环境中执行 python -m pip install -r requirements.txt。

## 查看一次任务的完整执行过程

在 PyCharm 运行 main.py 后打开 http://127.0.0.1:8001/docs 。通过 Authorize 填入本机 .env 的 MODEL_ADMIN_TOKEN。用 POST /api/tasks 提交任务，复制 task_id。轮询 GET /api/tasks/{task_id}，等状态变成 succeeded、needs_review 或 failed 后，调用 GET /api/tasks/{task_id}/trace。选择 html 下载可折叠报告，或选择 json 读取 events 数组。旧任务缺少实录时返回 404。

按 agent/workflow.py → agent/planner.py → agent/llm_client.py → agent/tool_router.py → tools/completion.py 或 tools/anomaly/report.py → tools/verifier.py 阅读。模型请求记录发给 SDK 的 messages，模型返回记录用于规划的回复正文、用量或错误类型。规划结论显示模型输出的 reason，验证裁决与下一步展示控制器实际检查的字段。模型内部推理不可见。模拟或回放时没有网络请求则无请求记录。agent/trace.py 负责采集和生成 HTML，agent/store.py 在阶段切换时提交累计数据，最后一次与任务终态一起提交。进程强制退出时只保留最后成功提交的阶段。

实录包含原始行和未验证的输出，仅限授权人员查看。不要把凭据写进任务目标或数据。当前实现适合小型联调样例，接入大数据集前要评估存储、MySQL 单包限制与保留周期。demo.py 使用文件存储，在 outputs/<task_id>/runtime.html 和 runtime.json 查看。

## Vue 在其他电脑上运行时如何联调

当前使用 `LAN_CLIENT_IPS=192.168.0.0/16`，`LAN_CORS_ORIGINS` 留空。main.py 监听 0.0.0.0:8001，允许本机和 192.168.x.x 客户端，自动允许该网段 HTTP/HTTPS 页面使用任意有效前端端口跨域，包括省略默认端口的来源。后端仍使用 TCP 8001。前端使用后端电脑实际 IPv4 地址。其他页面来源可显式添加到 LAN_CORS_ORIGINS。网段内能连接的设备均可提交付费任务。本机防火墙规则 Governance-8001-IPv4 和 Governance-8001-Block-Outside-192.168 分别放行该网段、阻止当前 Python 环境的非本机网段外 IPv4 连接。更换允许网段时需同步检查两条规则。

以下是限制到单台电脑的配置方式。

1. 前端同学在运行浏览器的电脑上用 ipconfig 查看 WLAN IPv4，再复制浏览器地址栏里的页面来源（协议、IP 和端口，去掉路径）。两者可能不同。下面仅为示例，替换为实际值后写入 backend/.env。多个值用英文逗号隔开。

```dotenv
LAN_CLIENT_IPS=10.158.12.35
LAN_CORS_ORIGINS=http://10.158.12.34:5173
```

2. 在 PyCharm 停止并重新运行 main.py。LAN_CLIENT_IPS 为空时只监听 127.0.0.1，有值时监听所有 IPv4 接口并限制客户端 IP。直连使用 8001 端口。浏览器地址为 localhost:5173 或 127.0.0.1:5173 的 HTTP 页面已在默认来源列表中。不要把管理令牌放进前端源码，也不要在不可信的明文网络上传输密钥或敏感数据。
3. 在后端电脑执行 ipconfig 找到当前 WLAN IPv4。前端以 http://后端WLAN地址:8001 为基础地址，先在前端电脑上打开 /health，再从 Vue 测试 /api/models。403 时检查浏览器电脑实际 IP，跨域报错时核对页面来源。连接超时可能是防火墙或无线网络启用了客户端隔离。
4. 如果 Windows 防火墙阻止访问，在后端电脑的管理员 PowerShell 运行以下命令。输入已核实的前端电脑 IPv4，每台电脑单独放行。

```powershell
$peer = [ipaddress]::Parse((Read-Host "前端电脑的 IPv4"))
New-NetFirewallRule -DisplayName "DA-Agent-8001-$peer" -Direction Inbound -Action Allow -Protocol TCP -LocalPort 8001 -RemoteAddress $peer.IPAddressToString -InterfaceAlias "WLAN"
```

结束联调后清空两个变量并重启 main.py。在同一个管理员窗口运行以下命令撤销该电脑对应的规则。

```powershell
Remove-NetFirewallRule -DisplayName "DA-Agent-8001-$peer"
```

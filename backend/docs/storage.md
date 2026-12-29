# DA-Agent · 治理文件存储与前端接口

![流程图](storage-flow.svg)

## 线上存储

在 backend/.env 设置 STORAGE_ROOT，建议使用不对 Web 直接公开的绝对路径。例如 E:/DA-Agent/storage，已有实例请保留原路径，启动账号须有目录读写权限。留空时使用 backend/storage。更换目录前先停写，完整复制目录并核对文件，修改配置后运行审计。换机时数据库、文件及密钥需要配套备份，密钥单独管理。

| 子目录 | 用途 |
|---|---|
| reports/任务编号 | 通过验证的报告或待复核诊断说明，JSON 与 Markdown |
| traces/任务编号 | 调试用 JSON 和终态 HTML，可能含原始数据、模型消息和未验证结果 |
| snapshots/任务编号 | 完整任务快照，供结果查询和回放使用 |
| archive/outputs | 迁移时对旧演示、实验和调试文件的独立副本，不对外注册 |
| backups/pre-migration | 迁移前业务任务、事件、报告和实录的原值备份，不包含模型配置或密钥 |

governance_files 用 task_id、category、file_type 唯一定位。file_name 表示逻辑名，file_path 含不可变的版本号。case_id 通过 governance_tasks 关联。任务表 snapshot 仅保留状态、轮数和精简工具记录。事件表用来绘制进度。模型配置仍由原表管理。旧报告表和实录表已清空正文记录，保留空表兼容旧库。新库无需创建两张旧表。

每次保存先写入新版本并核对哈希，事务提交后才回收被替换的旧版本。进程中断可能留下未登记版本。遇到已登记文件缺失或哈希错误，接口返回 503，不使用损坏的文件。没有采集到实录的任务返回 404。文件索引和磁盘应在同一停写窗口联合备份。磁盘原文按系统目录权限保护，未额外加密。

## Vue 使用方式

沿用 POST /api/tasks 返回的 task_id，轮询 GET /api/tasks/{task_id} 或 GET /api/tasks/{task_id}/timeline。终态为 succeeded、needs_review、failed。阶段按事件顺序显示，时间采用 UTC。多轮任务允许重复出现同一阶段。前端可将 analyzing、planning、executing、verifying、explaining 分别显示为分析、规划、执行、验证、解释。

timeline 返回 task_id、status、stage、rounds、events 和 tools。events 仅有 time、stage、status。tools 提供 tool、status、elapsed_ms、passed、continue。缺少的验证字段为 null。它展示可观察的执行过程，不向普通页面发送调试实录、完整模型消息或内部推理。请用工具名称及状态生成前端说明。

GET /api/tasks/{task_id}/result 返回供业务使用的任务结果。Vue 按实际存在的 profile、metrics、issues、executions 和 explanation 绘制图表或说明，缺失的指标不要显示为 0。服务器不保存图表。当前普通任务接口仍为项目联调使用，没有按用户隔离。

GET /api/tasks/{task_id}/report?format=json 或 md 下载报告。GET /api/tasks/{task_id}/trace?format=json 或 html 仅限管理员，需 X-Admin-Token，不应在普通 Vue 页面配置该密钥。服务器的物理路径无需发给前端。

## 调试和维护

TRACE_ENABLED=true 保留实录。改成 false 后重启服务，后续任务不采集完整实录，保留报告、执行状态、经过校验的计划与结果。历史实录不会被开关删除。原有离线实验保持独立文件目录，实验脚本自行保存的模型请求不受线上开关控制。

从 backend 目录使用项目解释器。迁移已在本机完成，正常使用无需再次迁移。

~~~powershell
python migrate_files.py audit
~~~

旧库首次迁移必须先停写并备份。migrate_files.py migrate 只处理未迁移的已结束任务，将旧记录的正文转成文件并逐字节校验，提交前发生错误会回滚数据库变更。audit 逐份验证已登记文件并统计孤立文件。clean 仅供停写且核对备份后手动使用，它删除超过一天的未索引版本及临时文件，不删除仍有索引的历史实录。归档和备份目录不在清理范围内。

本机迁移前备份为四份 UTF-8 JSON，backups/checksums.json 记录归档文件和备份的 SHA-256。需要恢复时先停写，备份现状，在隔离库中按 tasks、events、reports、traces 顺序使用旧表结构恢复，确认任务编号和时间戳后再切换。不要对含新任务的库直接覆盖。

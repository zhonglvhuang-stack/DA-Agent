# DA-Agent 智能数据治理工作台

从「数据画像」或「智能诊断」进入[本地 B 交接数据](http://localhost:5173/profile?source=b)，可在已加载的案例之间切换，点击问题图例查看对应证据。真实材料由本机准备脚本生成，不进入 Pages 或离线单文件。详见[数据准备、C/D 字段和正式报告接入](../docs/report-handoff.md)。

## 智能体基准评测

从「实验评测 → 智能体基准评测」进入，或打开[本地分栏](http://localhost:5173/evaluation?tab=benchmark)。当前任务的补全与检测评测仍在原分栏。基准分栏不要求先创建治理任务。

本地开发版可读取 C 提供的脱敏 `benchmark_summary.json`，可切换批次、按版本查看概览和分布、对照配对得分与三项维度均分。点击「未配对」查看原因，点击「查看详情」查看问题、证据、逐次评审与最终判定。文件仅在内存处理，刷新即清空。未收到正式数据时，可手动选择「查看合成样例」。离线单文件与 Pages 构建只含合成评测样例，不提供评测文件导入。

详见[批次协议与统计口径](../docs/benchmark.md)、[验收记录](../docs/acceptance-benchmark.md)和[分栏截图](../docs/benchmark-overview.png)。专项复测可在 `frontend/` 运行 `npm.cmd run build` 后执行 `npm.cmd run test:e2e -- tests/benchmark.spec.ts`。

成员 E 的 Vue 前端支持「后端联调」和「离线演示」。后端联调通过 FastAPI 读取服务、案例与模型目录，支持任务提交、进度查询、按编号恢复、结果展示和 JSON / Markdown 报告。管理员可在模型配置中添加和管理供应商 API。离线演示使用三个合成数据集，在浏览器内按固定规则计算。

[联调使用与验收记录](../docs/integration.md) · [联调工作台](../docs/backend-workbench.png) · [模型配置](../docs/backend-add-api.png) · [移动端联调](../docs/backend-mobile.png)

## GitHub Pages 公开演示

启用后可从 [DA-Agent 演示站](https://zhonglvhuang-stack.github.io/DA-Agent/) 访问六页工作台。页面右上角显示「公开演示」，使用三组合成样例，在浏览器内生成数据画像、图表和示例报告。无需连接团队内网。模型选择、配置管理和真实任务请用下方的本地开发方式。

**首次开通**　请仓库负责人进入 [Settings → Pages](https://github.com/zhonglvhuang-stack/DA-Agent/settings/pages)，在 Build and deployment 中把 Source 设为 **GitHub Actions**。仓库已有[发布工作流](../.github/workflows/pages.yml)，无需另建模板、配置密钥或更改默认分支。若 [Environments](https://github.com/zhonglvhuang-stack/DA-Agent/settings/environments) 中的 `github-pages` 限制了可部署分支，允许大写 `E`，保留团队其他保护规则。

**首次发布**　如果开通前已出现“已构建，尚未发布”，打开 [Actions](https://github.com/zhonglvhuang-stack/DA-Agent/actions?query=branch%3AE)，进入最新的 **DA-Agent public demo**，点击 **Re-run all jobs**。若仓库禁用了 Actions，请负责人先允许本工作流使用 GitHub 官方 Actions。发布成功以 **Publish the tested demo** 完成并核验网站内容为准。

**日常更新**　向 `E` 推送 `frontend/**` 或 `.github/workflows/pages.yml` 的修改会触发构建和浏览器测试。其他分支及仅修改 `docs/` 的提交不发布。测试通过且发布源已配置时，工作流仅上传 `frontend/pages/index.html`，随后比对线上内容和构建文件。不要往合成样例里放团队原始材料。发布目录、单文件离线版和本机开发配置都由 Git 忽略。

在 `frontend/` 目录可用 `npm.cmd run build:pages` 和 `npm.cmd run test:pages` 本机复测。测试会临时在回环地址模拟 `/DA-Agent/` 子路径，覆盖六页跳转和刷新、移动导航、图表、下载和外部请求。公开页面采用带 `#` 的路由，浏览器策略禁止连接后端。

[桌面截图](../docs/workbench.png) · [手机截图](../docs/workbench-mobile.png) · [首页线框图](../docs/workbench-wireframe.svg) · [协作与接口确认清单](../docs/day2-api.md) · [后续计划](../docs/next-steps.md) · [样例说明](../docs/local-demo.md)

## 直接预览

拿到离线文件后，用 Chrome 或 Edge 双击打开 `DA-Agent.html`。页面、图表和三组样例已嵌入文件。离线版使用带 `#` 的地址，支持浏览器前进、后退和刷新。请勿直接打开源码目录的 `index.html`。

## 启动

前端在团队仓库的 `E` 分支开发。使用 [Node.js 24 LTS](https://nodejs.org/zh-cn/download) 和 npm，开发环境使用 Node.js 24.24.0，精确依赖版本见 `package-lock.json`。检出 `E` 分支或解压源码包后，从项目根目录进入前端目录。

```powershell
Set-Location frontend
npm.cmd ci
npm.cmd run dev
```

在运行服务的电脑上打开 [http://localhost:5173/](http://localhost:5173/)。端口被占用时，使用 `npm.cmd run dev -- --port 5174` 并访问终端中显示的地址。按 Ctrl+C 停止。

Windows 也可在仓库根目录运行 `.\frontend\dev.cmd`。脚本优先使用仓库下 `.tools/node-v24.24.0-win-x64/` 的官方便携版，其余情况使用系统 Node.js 24。脚本缺少 Vite 时会执行 `npm.cmd ci`。本机工具和依赖目录不纳入版本管理。

## 接入团队服务

1. 在 `frontend/` 将 `.env.example` 复制为 `.env.development.local`，填写 `VITE_API_BASE_URL`。地址填 FastAPI 根地址，不带 `/docs`、`/api` 或任何凭证。该文件由 Git 忽略。项目已配置时无需覆盖。
2. 重新启动开发服务。在新标签页打开工作台，已配置地址时默认进入「后端联调」。当前标签页记住切换的模式及最近任务的恢复编号。未配置时默认进入「离线演示」，手动切换联调会请求同源服务。生产部署使用构建时的 `VITE_API_BASE_URL`，同源反向代理可设为 `/`。
3. 在开发目录可运行 `npm.cmd run check:backend`。该命令仅 GET 健康、案例、模型及 OpenAPI 文档，核对接口和本机开发页的跨域许可。服务暂时不可用时可以直接切换离线演示。
4. 选择数据和模型，核对[本次治理范围](../docs/governance-flow.md)。目标留空时使用当前范围的默认目标。点击「开始数据治理」预览，点击「确认提交」才会创建一个任务，可能产生模型用量。请保留任务编号，暂停浏览器查询不会取消任务。
5. 工作台优先使用后端声明的统一治理能力。老版本中，支持独立检测的案例默认请求先诊断再检测，其余仅支持诊断的案例只做诊断。未执行的阶段不会自动另开任务。点开阶段卡片可核对摘要和证据，在「治理报告」查看五阶段汇总及后端原始报告。
6. 管理员使用侧栏「模型配置」或工作台「添加 API」。管理员令牌与供应商密钥分别输入。正式凭证请使用可信 HTTPS 服务，不要放入源码、`VITE_*`、聊天、截图或示例文件。测试连接会触发一次模型调用，保存不自动测试。详见[联调说明](../docs/integration.md)。

切换案例会清空当前任务。要回看历史结果，请选回原案例再按编号查询。旧版案例的独立工具可在「算法实验 → 单项实验」调试。人工遮蔽比例限 10%、20%、30% 三档。验证失败时不能下载报告，待复核时可核对诊断证据。无明确真值时隐藏依赖标签的检测指标。详见[结果验证与复核](../docs/integration.md#结果验证与复核)。

选择「上传文件」会将文件发送至当前后端，预览不创建任务。支持 CSV、TSV、Excel、JSON、JSONL 和 NDJSON。JSON 系列按导出表逻辑行号定位，首条记录为第 2 行。核对预览后，在「本次任务」选择后端开放的操作。真实缺失补全保留观测值，遮蔽评测仅在有真值的位置计分。异常检测的真实标签列在「高级参数设置」中选择。新任务通过 SSE 分阶段展示，支持重连和刷新重放。详见[流式任务与上传验收](../docs/stream-upload.md)。

新版 D 结果在「异常数据」中分为预测异常、普通复核、仅缺失和未标记。选择「含缺失的所有行」可一起查看兼有异常或复核证据的记录。旧版任务保留原有核查分级，历史备份按原始格式保存。

在「记录明细」点「查看详情」，或点击散点，打开单条异常智能分析。用「上一条」「下一条」或键盘左右键按当前筛选、排序跨页查看，按 Esc 返回列表。点击不同依据可切换同一行的字段和方法。「原始依据与记录」保留返回的证据与定位信息。历史结果使用保存的任务内容，分析在浏览器内完成，不调用模型或改写原数据。

- IQR 优先展示规则给出的完整上下界。对于 IQR、MAD 和尾部异常，若同一文件同名字段的画像包含至少 10 个有效值且 Q1 小于 Q3，可显示全表统计参考范围（Q1 − 1.5 × IQR 至 Q3 + 1.5 × IQR）。这个范围只用于比较，不改变检测分级。
- 预期值对比使用实际值减去预期值的差，预期值非零时可按其绝对值计算相对偏差。时间间隔按 D 返回的分钟数换算。整行判断、仅缺失或证据不足时保留文字说明，不用预览数据估算阈值。

在单条分析中查看「记录上下文」。

- 「相邻记录趋势」默认查看当前记录前后各 5 条，可扩展到各 10 条。橙色圆点对应当前行，红色菱形表示其他已标记行，灰色短线表示无数值。用鼠标、触摸或聚焦图表后按左右键查看数值。表格筛选和分数排序不会改变邻居。
- 按文件和行标识关联同一字段的原始值。上传预览只在来源及位置匹配时使用，并标明覆盖范围。相邻原值不足时可改看逐行异常分数。趋势按记录顺序展示，不能直接当作按日期排序的时间序列。
- 「同字段分布」在具备完整原始列时显示直方图及低于、等于、高于当前值的数量。只有有效画像时，用最小值、四分位数、中位数和最大值标出当前位置。缺少证据时不估算百分位或频数。切换补充依据会同步切换字段和高亮。
- 历史记录只依赖保存的结果，不读取当前上传预览。未保存原值、画像或逐行分数时，相应图表可能不可用。

## 离线试用流程

[智能诊断与执行过程](../docs/diagnosis.md)包含证据抽屉、严重程度筛选、多行定位和后端建议响应结构。

[数据画像与算法图表](../docs/charts.md)说明缺失率和问题分布、热力图和散点图的原行定位、算法比较和独立基准的统计口径。

1. 选择案例，可填写目标或「填入示例」。目标最长 500 个字符，仅作记录，不改变计算规则。
2. 点击「开始数据治理」，一次完成诊断、异常检测、按需补全、结果验证和报告生成。点击「查看异常数据」定位可疑记录。也可选择「分步预演」，用「下一步」「上一步」逐步讲解。
3. 在数据画像选择「存在问题」，点击「定位证据」核对来源。到实验和评测页面查看补全误差和异常标记，在报告页下载 UTF-8 文本。
4. 不启动任务也可从侧栏浏览当前案例的示例结果。自动预演完成的报告会记录流程和目标。切页不会中断自动预演，切换案例或修改配置会清除当前结果。
5. 「预演记录」仅保留最近 10 次配置，选择记录可恢复。刷新或关闭标签页后清空。

## 页面结构

| 路由 | 页面 | 功能分区 |
| --- | --- | --- |
| `/` | 工作台 | 任务配置、智能治理流程和执行进度 |
| `/profile` | 数据画像 | 数据预览、字段统计、数据分布 |
| `/diagnosis` | 智能诊断 | 问题清单、证据定位、执行过程、异常数据 |
| `/experiments` | 算法实验 | 缺失值补全、异常检测、治理前后对比 |
| `/evaluation` | 实验评测 | 基线结果、改进结果对比、智能体基准评测 |
| `/reports` | 治理报告 | 报告预览、报告下载 |

页面分区参考 [OpenMetadata 数据质量页](https://docs.open-metadata.org/v2.1.x/how-to-guides/data-quality-observability/quality/tab)，将画像、问题证据和结果验证分开。工作台的蓝色主操作、青色补全图标和紫色检测图标都配有文字。宽度不超过 880 像素时侧栏切换为菜单，不超过 760 像素时模式选项纵向排列。

## 代码与验证

Vue 3、TypeScript 和 Vite 构成基础工程。路由与侧栏共用 `src/router/index.ts`。Pinia 的 `workbench.ts` 负责本地预演，`connection.ts`、`catalog.ts`、`tasks.ts` 分别负责模式、远端目录和任务。Element Plus 用于示例案例下拉框，ECharts 仅在打开图表时加载。普通构建的演示模式读取同源 `public/samples/`，独立文件只读取内嵌样例。联调适配器在 `src/api/`，本地计算在 `src/mocks/`。

在 `frontend/` 中执行构建和端到端测试。测试使用本机 Chrome，自动启动 4173 端口的生产预览服务。端口占用时可在当前 PowerShell 窗口设置 `$env:DA_TEST_PORT = '43371'`。也可设置 `$env:BROWSER_CHANNEL = 'msedge'` 使用 Edge。测试构建请保持生产环境的后端地址为空，测试里的管理写入和模型调用均由本机拦截。

```powershell
npm.cmd run build
npm.cmd run test:e2e -- --workers=1
npm.cmd run build:offline
npm.cmd run test:offline
```

两种构建都包含 Vue 类型检查。测试覆盖六页导航、深链接、表单状态、轮询、取消、重试、问题证据、指标、下载、窄屏及控制台。离线构建会生成 `offline/DA-Agent.html`，离线测试在浏览器断网模式打开这个文件。常规构建输出 `dist/`，部署时需将前端页面路由回退到 `index.html`。

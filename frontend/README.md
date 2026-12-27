# DA-Agent 智能数据治理工作台

成员 E 的 Day 1 前端原型。工作台可配置案例、运行模式和治理目标，并逐步预演数据读取、智能诊断、算法执行和结果验证。三个案例仅有示例名称，其他五页可查看功能分区。当前版本没有请求后端、执行算法或生成报告。

[桌面截图](../docs/workbench.png) · [手机截图](../docs/workbench-mobile.png) · [首页线框图](../docs/workbench-wireframe.svg) · [协作与接口确认清单](../docs/day2-api.md)

## 启动

使用 [Node.js 24 LTS](https://nodejs.org/zh-cn/download) 和 npm。开发环境使用 Node.js 24.24.0，精确依赖版本见 `package-lock.json`。首次检出成员 E 的分支时，在 PowerShell 中执行以下命令。

```powershell
git clone --branch E https://github.com/zhonglvhuang-stack/DA-Agent.git
Set-Location DA-Agent\frontend
npm.cmd ci
npm.cmd run dev
```

已有仓库的成员可在 `E` 分支的 `frontend/` 目录直接执行最后两条命令。在运行服务的电脑上打开 [http://localhost:5173/](http://localhost:5173/)。端口被占用时，使用 `npm.cmd run dev -- --port 5174` 并访问终端中显示的地址。按 Ctrl+C 停止。

Windows 也可在仓库根目录运行 `.\frontend\dev.cmd`。脚本优先使用仓库下 `.tools/node-v24.24.0-win-x64/` 的官方便携版，其余情况使用系统 Node.js 24。脚本缺少 Vite 时会执行 `npm.cmd ci`。本机工具和依赖目录不纳入版本管理。

## 试用流程

1. 选择案例和模式，填写治理目标，或点击「填入示例」。目标最长 500 个字符。
2. 点击「开始治理」。用「下一步」「上一步」了解各阶段，点击「结束预演」或「退出预演」返回编辑。
3. 切换页面后可继续预演。侧栏「预演记录」保留最近 10 次配置，选择记录可恢复。刷新或关闭标签页后清空。
4. 在其他页面切换分栏，查看后续功能位置。所有待接入区域均显示空状态。

## 页面结构

| 路由 | 页面 | 功能分区 |
| --- | --- | --- |
| `/` | 工作台 | 任务配置、智能体执行进度 |
| `/profile` | 数据画像 | 数据预览、字段统计、数据分布 |
| `/diagnosis` | 智能诊断 | 问题清单、证据定位、执行过程 |
| `/experiments` | 算法实验 | 缺失值补全、异常检测、治理前后对比 |
| `/evaluation` | 实验评测 | 基线结果、改进结果对比 |
| `/reports` | 治理报告 | 报告预览、报告下载 |

页面分区参考 [OpenMetadata 数据质量页](https://docs.open-metadata.org/v2.1.x/how-to-guides/data-quality-observability/quality/tab)，将画像、问题证据和结果验证分开。工作台的蓝色主操作、青色补全图标和紫色检测图标都配有文字。宽度不超过 880 像素时侧栏切换为菜单，不超过 760 像素时模式选项纵向排列。

## 代码与验证

Vue 3、TypeScript 和 Vite 构成基础工程。路由与侧栏共用 `src/router/index.ts`，本地状态在 `src/stores/workbench.ts`，页面、布局和组件分别在 `src/views`、`src/layouts`、`src/components`。Element Plus 用于案例下拉框，ECharts 已安装，待图表页开发时引入。Fetch 请求和正式类型待接口字段确认后添加。

在 `frontend/` 中执行构建和端到端测试。测试使用本机 Chrome，自动启动 4173 端口的生产预览服务。也可设置 `$env:BROWSER_CHANNEL = 'msedge'` 使用 Edge。

```powershell
npm.cmd run build
npm.cmd run test:e2e
```

构建包含 Vue 类型检查。测试覆盖六页导航、深链接、表单状态、案例选择、模式切换、预演前进和回退、配置恢复、窄屏导航及浏览器控制台。部署 `dist/` 时需要让服务器将前端页面路由回退到 `index.html`。

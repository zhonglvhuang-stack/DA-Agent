# DA-Agent · Vue 前端适配提示词 · 上传数据集

请直接修改现有 Vue 项目，保留原有案例选择、模型选择、任务创建、六条流式消息、报告下载及 API 基地址。为任务创建页增加「预置案例 / 上传文件」两种来源。沿用当前视觉风格和已有接口封装，完成后运行构建与测试。无需在浏览器内自行解析表格。

## 上传与预览

1. 上传区支持拖放或单选一个 .csv、.tsv、.xlsx、.xls、.json、.jsonl、.ndjson，文件上限 10 MiB。使用 multipart/form-data 调用 `POST /api/datasets/upload`。FormData 中的文件键名为 `file`，让浏览器生成 Content-Type 和 boundary。切换来源或重新选文件时清空上一个 dataset_id 和预览，禁止过期响应覆盖新选择。上传和预览都不会创建治理任务。
2. 成功返回 HTTP 201。显示 filename、size_bytes、rows、columns、fields、types 和编码 encoding。保存 dataset_id、sheets、sheet_index 和 modes。Excel 的 sheets 是工作表名称数组，sheet_index 从 0 开始，默认 0，也可上传时在表单指定 sheet_index。若首张表是空白或说明页，可指定其他工作表序号重试。CSV、TSV 和 JSON 系列都省略此参数。
3. 上传成功后调用 `GET /api/datasets/{dataset_id}/preview?limit=20`。Excel 切换工作表时用 `?sheet_index=1&limit=20` 预览第 2 张表，无须重新上传。以本次预览响应更新表结构、行列数和选中工作表。切表时禁用提交，预览失败时保留错误提示。limit 默认 20，范围 1 至 100。
4. 预览在上传响应字段的基础上增加 preview 对象数组和 source_lines 源行号数组。按 fields 顺序渲染列，用 source_lines[i] 显示对应源行号。types 的取值为 integer、number、datetime、text、empty。预览值都是文本，保留前导零，空串显示为空值。只按纯文本显示文件名、列名和内容，不使用 v-html。不要主动提交第三方分析，也不要把数据原文写入浏览器持久化存储。

## 提交诊断任务

根据最新预览的 modes 展示诊断、补全和异常检测。数值多选使用 numeric_columns。真实补全不传 missing_rate，遮蔽实验必须传 missing_rate 和 seed。异常真实标签列 label_column 可选。按 [C、D 参数和展示说明](cd-integration.md) 构造请求并处理验证结果。下方以诊断为例。在用户点击开始后调用 `POST /api/tasks`。使用最近一次预览成功的 dataset_id 和 sheet_index。不能同时提交 case_id。预置案例沿用现有 case_id，省略 dataset_id 和 sheet_index。参考以下代码，将 api 替换为项目已有的请求实例，按项目是否已包含 /api 前缀及解包 data 的方式调整。

~~~js
const form = new FormData()
form.append('file', file)
const { data: dataset } = await api.post('/api/datasets/upload', form)
const { data: preview } = await api.get(
  `/api/datasets/${dataset.dataset_id}/preview`,
  { params: { limit: 20, sheet_index: selectedSheetIndex ?? dataset.sheet_index ?? undefined } }
)
// 用户确认预览并点击开始后，再创建任务。
const { data: task } = await api.post('/api/tasks', {
  dataset_id: preview.dataset_id,
  ...(preview.sheet_index != null ? { sheet_index: preview.sheet_index } : {}),
  mode: 'diagnose',
  goal: goal.trim() || '检查缺失值、重复记录和数值离群点',
  params: {},
  model_id: selectedModelId || undefined
})
// 将 task.task_id 交给现有 SSE 订阅方法。
~~~

## 结果展示及错误处理

沿用 `GET /api/tasks/{task_id}/stream` 的消息事件和断线续传。上传与预览展示在任务开始前，不增加流式消息条数。协议详见同目录 vue-stream-prompt.md。

- 第 1 条 analysis 的 data 增加 sheet、sheet_index、types 和 iqr_skipped。iqr_skipped 是被跳过的数值列与原因的映射。分开展示跳过和已检查为零的列。
- 规则检查的 execution 增加 data.groups，每项有 issue、field、count、evidence 和 file。missing 为缺失单元格，duplicate 为多出的重复行，iqr_outlier 为可疑离群值，type_or_format_error 为类型或格式规则命中次数。后者还可展示 rule 和 description，数量分档等业务约定需要人工核对。field 可能是字段数组。evidence 最多 10 个源行号，count 是整组数量。不同计数可能重叠，不可相加当作问题行数。详见 [B 的字段说明](b-integration.md)。
- 只在报告卡片收到 downloads 后提供下载。该流程只读，避免提示“数据已修复”。
- 失败优先显示响应中的 message 或 detail。HTTP 413 表示超限，415 表示格式不支持，422 表示表头、内容、选表或参数不合规，404 表示编号不存在，503 表示文件或存储异常。不要自动重新创建任务。

## 文件约定与验收

JSON 支持 UTF-8 或 UTF-8 BOM。以下几种文件内容都可以上传，保留现有 multipart/form-data 请求，文件键名为 `file`，前端无需自行转换。

- 对象数组 `[{"id":"001","amount":10},{"id":"002","amount":null}]`，也可只传一个记录对象。
- 包装对象 `{"records":[{"id":"001","amount":10}]}`，包装字段名不限，必须能确定唯一的记录数组。
- 等长列数组 `{"id":["001","002"],"amount":[10,null]}`。
- 每行一个对象的 `.jsonl`、`.ndjson`，也兼容使用 `.json` 扩展名的多行记录。

嵌套对象按点号展开，例如 `订单.金额`。记录内数组保留为 JSON 文本。缺少字段与 `null` 均计缺失，编号有前导零时使用字符串。重复键、展平后冲突的字段名和歧义数据返回 422。`source_lines` 使用导出表的逻辑行号，第一条记录为第 2 行，与 JSON 文件排版无关。明确存在的全空值记录也保留。

CSV、TSV 和 Excel 的首个非空行为表头，列名非空且唯一。最多 5 万数据行、200 列、50 万个数据单元格。文本支持 UTF-8、UTF-8 BOM、GBK 与 GB18030。CSV 用逗号，TSV 用制表符。跳过整行空白，去除单元格两端空白，空串计缺失。XLSX 解压后上限 50 MiB，需先把所选工作表公式粘贴为值。XLS 只读取已保存的值。Excel 数字格式和显示样式不参与解析，需保留前导零的编号建议存成文本。

请验证嵌套 JSON、JSONL、中文 CSV、Excel 第 2 张表、同名文件重新上传、快速切表、空表和超限错误、预置案例切换、六条消息与最终下载。

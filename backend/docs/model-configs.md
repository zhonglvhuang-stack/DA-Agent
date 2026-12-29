# DA-Agent · Vue 模型配置管理接口

本机后端使用 http://127.0.0.1:8000。开发环境允许来自 http://localhost:5173 和 http://127.0.0.1:5173 的浏览器请求。配置由本实例共享，具有管理令牌的人员能修改全组使用的数据库配置。

## 首次使用

本机已初始化。新环境先在 .env 填写 MySQL 登录信息，再运行 python manage_db.py --init-secrets 初始化表及缺失的密钥，重启服务。配置表 governance_model_configs 需要 SELECT、INSERT、UPDATE 和 DELETE 权限。

打开 [Swagger](http://127.0.0.1:8000/docs)，点 Authorize，把后端 .env 中的 MODEL_ADMIN_TOKEN 的值填入授权框。管理页面也应要求管理员输入此令牌，仅在内存中持有，调用时通过 X-Admin-Token 请求头传递。不要硬编码到 Vue 源码或写入浏览器持久缓存。日常选择模型和提交任务沿用原有接口，无需管理令牌。

MODEL_ENCRYPTION_KEY 是后端用于保护数据库中供应商密钥的独立主密钥，请随部署配置单独备份。它不发送给前端。恢复数据库时也要恢复原主密钥，否则需要为配置重新填写 API Key。

## 请求与返回

以下七个管理操作均要求 X-Admin-Token。请求正文使用 application/json。

| 方法 | 路径 | 成功结果 |
| --- | --- | --- |
| POST | /api/model-configs/test | 200，测试完整表单，不创建记录 |
| POST | /api/model-configs | 201，保存后返回脱敏详情 |
| GET | /api/model-configs | 200，返回详情数组，含停用项 |
| GET | /api/model-configs/{id} | 200，单条详情 |
| PATCH | /api/model-configs/{id} | 200，局部修改后的详情 |
| POST | /api/model-configs/{id}/test | 200，使用已保存的地址、模型和密钥测试，允许测试停用项 |
| DELETE | /api/model-configs/{id} | 204，无正文，历史任务仍可查询 |

### 新建表单

~~~json
{
  "name": "my-provider",
  "base_url": "https://example.com/v1",
  "api_key": "替换为供应商提供的密钥",
  "model": "替换为真实模型ID",
  "timeout": 20,
  "enabled": true
}
~~~

- name 为可选的固定配置编号，省略后自动生成。允许 1 到 64 个 ASCII 字母、数字、点、下划线和连字符，以字母或数字开头。保存后用返回的 id 作为任务 model_id。
- base_url 填写兼容服务的根地址，保留所需版本前缀，不附加 /chat/completions、凭据或查询参数。本机允许 localhost、127.0.0.1 和 [::1] 使用任意有效端口，例如 http://127.0.0.1:3425/v1。本机指运行后端的电脑。公网服务使用 HTTPS。保存后无需重启。
- api_key 不回传，数据库加密保存。无需认证的兼容服务可传 null。timeout 单位秒，范围大于 0 且不超过 120。
- 查询返回 id、model、base_url、has_api_key、enabled、timeout、created_at、updated_at。编辑时使用空白密码框。保留原密钥时不要发送 api_key 字段。清空密钥传 null，替换密钥传新值。变更地址时有旧密钥就必须重新填写或清空，避免密钥被转发给其他服务。

### 连接测试

草稿测试与新建使用相同的请求体。测试已保存的配置时不需要请求体。每次测试向目标模型实际发送一条固定的短消息，可能产生少量调用费用。不会发送案例或生成治理任务。测试仅检查能否取得非空的 Chat Completions 文本回复，模型是否能正确输出治理计划还需通过真实任务验证。

~~~json
{"ok": true, "model": "model-id", "elapsed_ms": 386.1, "error": null, "http_status": null}
~~~

HTTP 200 表示检测完成，前端根据 ok 显示连接状态。失败时 error 为错误类型，http_status 是可用的上游错误码，如 401、429、503。管理接口自身的错误统一为 code 和 message。401 表示管理令牌缺失或不正确，404 表示配置不存在，409 表示编号冲突，422 表示输入不合法，503 表示管理令牌未配置或存储不可用。

## 前端调用示例

~~~javascript
// 输入为操作路径、方法、管理员临时令牌和可选表单。输出为解析后的响应或异常。
async function manage(path, method, token, form) {
  const response = await fetch("http://127.0.0.1:8000/api/model-configs" + path, {
    method,
    headers: { "X-Admin-Token": token, "Content-Type": "application/json" },
    body: form === undefined ? undefined : JSON.stringify(form)
  })
  if (response.status === 204) return
  const data = await response.json()
  if (!response.ok) throw new Error(data.message)
  return data
}

// token 来自管理员输入，form 来自表单。保存前可先验证配置。
const test = await manage("/test", "POST", token, form)
if (test.ok) {
  const saved = await manage("", "POST", token, form)
  console.log(saved.id)
}
~~~

修改或删除后刷新 GET /api/models。任务下拉框仅展示启用项。配置仅从 MySQL 读取，按创建时间排序。没有启用项时显示本地模拟项 mock。已提交任务在本次运行期间使用原配置，新请求立即读取新配置。回放模式只使用已保存的计划。

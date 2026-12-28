# D 岗异常检测与结果验证

在仓库根目录使用 Python 3.12 或更高版本运行 `python -m pip install -r requirements-d.txt`。
后端可直接导入 `tools`。如需更换包名，请将整个目录放进后端包，保留内部相对路径。

```python
from tools import run_semantic

def detect(frame, analysis=None):
    result = run_semantic(frame, analysis)
    if result["status"] != "succeeded":
        return result["status"], result["verification"]["reason"]
    return result["status"], result["semantic"]["rows"]
```

- `frame` 是 pandas DataFrame，列名为非空且唯一的字符串。`row_id` 必须逐行唯一，值为整数或非空字符串。非法输入可能抛出 `ValueError`。
- 可选的 `analysis` 是 A 岗提供的字典。`relationships` 列表中每项包含 `target`、`features` 和 `type`，支持 `sum`、`product`、`upper_bound`、`regression`。未提供或没有通过验证的候选关系时沿用自适应算法结果。
- 成功时按原顺序读取 `result["semantic"]["rows"]`。`alert` 表示优先核查，`review` 包含全部待复核行，`score` 用于排序。可从同层的 `log` 和 `evidence` 追溯关系验证与逐行证据。
- `needs_review` 表示没有可用的检测方案，`failed` 表示结果未通过验证。两者都不能当作零异常。

"""前后端及模型的输入约束。"""

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, SecretStr, model_validator

# 键是前端选择的治理模式，值是该模式最终需要执行的工具名。
TOOLS = {
    "diagnose": "run_rule_checks",
    "completion": "run_completion",
    "anomaly": "run_anomaly",
}


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, str_strip_whitespace=True)


# {
#   "model_id": "deepseek",
#   "case_id": "demo_01",
#   "mode": "completion",
#   "goal": "验证缺失值补全",
#   "params": {
#     "missing_rate": 0.2,
#     "seed": 42
#   }
# }
class Task(Strict):
    # model_id 对应前端下拉框的配置编号。供应商实际接收的模型名在 Provider.model 中。
    model_id: str | None = Field(
        default=None,
        min_length=1,
        description="从 GET /api/models 选择的配置编号，省略则使用默认项",
    )
    case_id: str | None = Field(
        default=None, min_length=1, description="预置案例，与 dataset_id 二选一"
    )
    dataset_id: str | None = Field(
        default=None, pattern=r"^ds_[0-9a-f]{32}$", description="上传接口返回的编号"
    )
    sheet_index: int | None = Field(
        default=None, ge=0, description="Excel 工作表编号，从 0 开始"
    )
    mode: Literal[
        "diagnose", "completion", "anomaly"
    ]  # 依次为诊断、缺失值补全、异常检测。
    goal: str = Field(
        min_length=1, max_length=500
    )  # 用户描述的治理目标，规划器会将它发给模型。
    params: dict = Field(
        default_factory=dict,
        description="补全支持 numeric_columns、rank、seed、n_iter_max，可选 missing_rate 做遮蔽实验。异常检测支持 numeric_columns 和 label_column。",
    )

    @model_validator(mode="after")
    def validate_params(self):
        """输入：已解析的任务。输出：合法任务，违规时抛出校验错误。"""
        if bool(self.case_id) == bool(self.dataset_id):
            raise ValueError("case_id 和 dataset_id 必须且只能提供一个")
        if self.sheet_index is not None and not self.dataset_id:
            raise ValueError("仅上传的 Excel 支持选择工作表")
        params = self.params
        columns = params.get("numeric_columns", [])
        if "numeric_columns" in params and (
            not isinstance(columns, list)
            or not 1 <= len(columns) <= 200
            or any(not isinstance(c, str) or not c.strip() for c in columns)
            or len(set(columns)) != len(columns)
        ):
            raise ValueError("numeric_columns 应为不重复的数值列名列表")
        if self.mode == "completion":
            if set(params) - {
                "numeric_columns",
                "missing_rate",
                "rank",
                "seed",
                "n_iter_max",
            }:
                raise ValueError("不支持的补全参数")
            if (self.case_id or "missing_rate" in params) and (
                params.get("missing_rate") not in (0.1, 0.2, 0.3)
                or "seed" not in params
            ):
                raise ValueError("遮蔽率仅允许 0.1、0.2、0.3，必须同时提供 seed")
            if columns and len(columns) < 2:
                raise ValueError("补全至少需要两列数值")
            for key, lo, hi in [
                ("rank", 1, 200),
                ("seed", 0, 2**32 - 1),
                ("n_iter_max", 1, 1000),
            ]:
                if key in params and (
                    type(params[key]) is not int or not lo <= params[key] <= hi
                ):
                    raise ValueError(f"{key} 必须是 {lo} 到 {hi} 的整数")
        elif self.mode == "anomaly":
            if set(params) - {"numeric_columns", "label_column"}:
                raise ValueError("不支持的异常检测参数")
            if "label_column" in params:
                label = params["label_column"]
                if (
                    not isinstance(label, str)
                    or not label.strip()
                    or label == "row_id"
                    or label in columns
                ):
                    raise ValueError("真实标签必须独立于检测列和行标识")
        elif params:
            raise ValueError("诊断只接受空参数")
        return self


# {
#   "tool": "run_completion",
#   "params": {
#     "missing_rate": 0.2,
#     "seed": 42
#   },
#   "reason": "当前任务需要执行缺失值补全"
# }
class Plan(Strict):
    tool: str  # 模型建议的下一步工具名。特殊值 review 表示请求人工复核。
    params: dict
    reason: str = Field(min_length=1, max_length=500)  # 模型选择工具或请求复核的理由。


class Provider(Strict):
    name: str = Field(min_length=1)  # 配置别名，与请求中的 model_id 对应。
    base_url: str = Field(
        pattern=r"^https?://"
    )  # 模型 API 根地址，SDK 会追加请求路径。
    model: str = Field(
        min_length=1
    )  # 供应商识别的模型 ID，同一个服务可以配置多个模型。
    api_key: SecretStr | None = Field(
        default=None, exclude=True, repr=False
    )  # 运行时使用的密钥，排除在对象打印和序列化结果之外。
    timeout: float = Field(default=20, gt=0, le=120)  # 单次模型请求最多等多少秒。
    enabled: bool = True


class ModelOption(Strict):
    id: str
    model: str
    configured: bool = Field(description="配置是否可选，不代表供应商在线")


class ModelCatalog(Strict):
    default_model_id: str  # 用户未指定 model_id 时使用的配置编号。
    models: list[ModelOption]

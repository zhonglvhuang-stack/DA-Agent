"""按字段角色、可比样本和声明的约束构建检测计划。无案例或行业分支。"""

import math
import re

import pandas as pd

from .features import reserved_role
from .profile import check_table, choose_group, numeric, profile_frame, time_layout
from .relationships import discover, discover_sum


def _fields(frame, names, numeric_only=False):
    """输入数据表、列名与类型要求，输出校验后的列名。"""
    if (not isinstance(names, list) or not names or len(set(names)) != len(names)
            or any(c not in frame or c == "row_id" or reserved_role(c) == "label"
                   or (numeric_only and (reserved_role(c) or frame[c].dtype.kind not in "iuf"))
                   for c in names)):
        raise ValueError(f"无效、重复或不允许的字段 {names}")
    return names


def _number(value, positive=False):
    """输入数值与正数约束，输出通过范围检查的数值。"""
    if (type(value) not in (float, int) or not math.isfinite(value)
            or value < 0 or (positive and not value)):
        raise ValueError("规则参数必须是允许范围内的有限数值")
    return value


def _rules(frame, rules, select, skipped):
    """输入原表与规则配置，输出无返回值，登记规则或记录跳过原因。
    公式只允许白名单算子，未经确认的推测不能升级成约束。"""
    for rule in rules:
        name = rule["name"]
        if not re.fullmatch(r"[a-z][a-z0-9_]{0,47}", name):
            raise ValueError("无效的规则名称")
        if rule.get("confirmed") is not True:
            skipped[name] = "候选关系未经确认"
            continue
        op = rule["op"]
        cols = _fields(frame, rule["columns"], True)
        params = {"op": op, "columns": cols}
        if op != "positive":
            required = {"product": 2, "sum": None, "scale": 1, "ratio_sum": 3}
            if op not in required or required[op] not in (None, len(cols)):
                raise ValueError("不支持的规则或错误的操作数个数")
            target = _fields(frame, [rule["target"]], True)[0]
            if target in cols:
                raise ValueError("公式目标不应出现在操作数中")
            params.update(target=target, tolerance=_number(rule.get("tolerance", 0)),
                          factor=_number(rule.get("factor", 1)))
        select(name, "constraint", "rule", "已确认字段约束，缺少操作数的行不参与", **params)


def _group(frame, profile, group, cols, select, skipped):
    """输入表画像、分组列与检测字段，输出无返回值，更新分组检测计划。"""
    keys = group.get("keys")
    if keys is None:
        keys, plan_strength = choose_group(frame, profile, cols)
    else:
        plan_strength = None
    if not keys or not group.get("columns", cols):
        return
    _fields(frame, keys)
    width = group.get("width")
    if width is not None:
        _number(width, True)
        if len(keys) != 1:
            raise ValueError("等宽分箱只允许一个分组键")
        _fields(frame, keys, True)
    method = "group_iqr" if width else "group_mad"
    fields = [c for c in group.get("columns", cols) if c not in keys]
    if not fields:
        skipped[method] = "无可比较的组内测量值"
        return
    lower = group.get("min_exclusive")
    if lower is not None:
        _number(lower)
        if width is None:
            raise ValueError("分组下限只支持等宽分箱")
    select(group.get("name", method), method, "statistical",
           "同组比较，至少 20 个有效值且离散尺度非零",
           keys=keys, columns=_fields(frame, fields, True), width=width,
           min_group=20, cutoff=1.5 if width else 3.5, min_exclusive=lower,
           median_shift=plan_strength)


def _numeric(frame, cols, select, skipped, plan):
    """输入数据表与候选数值列，输出无返回值，登记数值方法和排除理由。"""
    if len(frame) < 10 or not cols:
        skipped["statistics"] = "缺少足量可比较的测量值"
        return
    values = numeric(frame, cols)
    # 对极度右偏的非负量使用无量纲的对数变换，避免受元/万元等单位影响。
    for col, s in values.items():
        q1, q2, q3, q95 = s.quantile([.25, .5, .75, .95])
        if s.min() >= 0 and q3 > q1 and q95 - q2 > 3 * (q3 - q1):
            plan["log_scales"][col] = float(s[s > 0].median())
    group = plan["methods"].get("group_mad", {}).get("params", {})
    if (group.get("median_shift") or 0) >= .2:
        skipped["iqr"] = skipped["mad"] = "各组中位数差别较大，单变量改用组内比较"
    else:
        select("iqr", "iqr", "statistical", "在有效观测上计算四分位围栏", multiplier=1.5)
        select("mad", "mad", "statistical", "在有效观测上计算稳健标准分数", cutoff=3.5)
    features = [c for c in cols if values[c].count() >= max(10, .8 * len(frame))
                and values[c].nunique() > 1]
    # 由其余列稳定推导的字段交给等式检测，避免在联合模型里重复计权。
    inputs = set()
    for name, spec in plan["methods"].items():
        if spec["kind"] != "relation":
            continue
        cfg = spec["params"]
        target, operands = cfg["target"], set(cfg["columns"])
        if target in features and target not in inputs and operands.issubset(features):
            features.remove(target)
            inputs.update(operands)
            plan.setdefault("model_excluded", {})[target] = name
    valid = values[features].notna().any(axis=1)
    n = int(valid.sum())
    plan["model_features"] = features
    if len(features) < 2 or n < 50 or len(features) > 100:
        skipped["iforest"] = skipped["lof"] = "联合检测需 50 行、2 至 100 个非恒定且覆盖至少八成的变量"
        return
    # 模型内部参数仅用于构成底层可复核的结果，最终排序以观测分数上围栏筛选。
    select("iforest", "iforest", "statistical", "多个有效测量维度，按联合分数的上围栏复核",
           seed=42, fence=3.0)
    if 100 <= n <= 20000 and len(features) <= 20:
        subset = values.loc[valid, features]
        if subset.fillna(subset.median()).value_counts().max() > 20:
            skipped["lof"] = "至少一组完全相同的向量超过邻居数，局部密度不可靠"
            return
        select("lof", "lof", "statistical", "中等规模低维样本，稳健缩放后比较局部密度",
               neighbors=20, fence=3.0)
    else:
        skipped["lof"] = "局部检测限 100 至 20000 行且至多 20 列"


def _temporal(frame, reference, config, axis, cols, select, skipped):
    """输入原表、参考表、时间轴和字段，输出无返回值，更新时序检查项。"""
    category = "rule" if "minutes" in config else "needs_review"
    select("cadence", "cadence", category,
           "按声明周期核对采样间隔" if category == "rule" else "按样本中占比至少六成的间隔提示节奏变化",
           **axis)
    context = config.get("context")
    if context:
        if reference is None:
            skipped["peer_zero"] = skipped["rolling_mad"] = "缺少外部对照表，不能推断运行状态"
            return
        check_table(reference)
        keys = _fields(frame, context["keys"])
        _fields(reference, keys)
        _fields(reference, [context["time"]])
        _fields(reference, [context["condition"]], True)
        cols = _fields(frame, [context["value"]], True)
        params = {**axis, "join": keys, "ref_time": context["time"],
                  "ref_format": context.get("format"), "condition": context["condition"],
                  "value": cols[0]}
        select(context.get("name", "reference_gap"), "reference_gap", "rule",
               "按指定键和时刻核对外部参照覆盖", **params)
        select("peer_zero", "peer_zero", "needs_review",
               "外部条件为正且同组同期存在正值时复核零值", **params)
    else:
        params = axis
    if cols:
        increments = [c for c in cols if not context and re.search(r"cumulative|累计|累积", c, re.IGNORECASE)]
        select("rolling_mad", "rolling_mad", "statistical",
               "仅比较此前窗口内的观测，需足够历史和非零尺度",
               **params, columns=cols, periods=8 if context else 28,
               min_history=6 if context else 12, increments=increments, cutoff=3.5)


def _aggregate(frame, reference, spec, select, skipped):
    """输入数据表、对照表与汇总规则，输出无返回值，登记汇总检查或跳过原因。"""
    if reference is None:
        skipped["aggregate_sum"] = "缺少明细表"
        return
    check_table(reference)
    keys = _fields(frame, spec["keys"])
    _fields(reference, keys)
    amount = _fields(reference, [spec["value"]], True)[0]
    target = _fields(frame, [spec["target"]], True)[0]
    expected = spec.get("count")
    if expected is not None and (type(expected) is not int or expected < 1):
        raise ValueError("明细期望数应为正整数")
    params = {"keys": keys, "value": amount, "target": target, "count": expected,
                  "tolerance": _number(spec.get("tolerance", 0))}
    select("detail_gap", "detail_gap", "needs_review", "检查明细匹配、数量及数值完整性", **params)
    select("aggregate_sum", "aggregate_sum", "rule" if spec.get("confirmed") is True else "needs_review",
           "按键汇总明细，明细缺失或数量不符时不作金额判断",
           **params)


def build_detection_plan(frame: pd.DataFrame, reference=None, *, schema=None, numeric_columns=()):
    """输入原表、参考数据与可选约束，输出适用方法、参数和跳过原因。
    schema 仅描述字段、时间、分组及约束，不接收模型代码、答案或案例编号。"""
    schema = {} if schema is None else schema
    if not isinstance(schema, dict) or set(schema) - {"roles", "time", "group", "rules", "aggregate"}:
        raise ValueError("不支持的 schema 配置")
    if numeric_columns and schema:
        raise ValueError("显式数值白名单与 schema 请二选一")
    if (any(not isinstance(schema.get(key, {}), dict) for key in ("time", "roles", "group", "aggregate"))
            or not isinstance(schema.get("rules", []), list)
            or any(not isinstance(r, dict) for r in schema.get("rules", []))):
        raise ValueError("schema 字段声明或规则格式不合法")
    time = schema.get("time", {})
    roles = dict(schema.get("roles", {}))
    if time and "column" not in time:
        raise ValueError("需要指定时间列")
    if time:
        roles[time["column"]] = "time"
    if numeric_columns:
        approved = _fields(frame, list(numeric_columns), True)
        roles = {c: "measure" if c in approved else "ignore" for c in frame if c != "row_id"}
    profile = profile_frame(frame, roles, time.get("format"))
    # 自定义标签、排除字段也不得被声明式公式、分组或辅助检查绕过。
    frame = frame.drop(columns=[c for c, m in profile.items() if m["role"] in {"ignore", "label"}])
    methods, skipped = {}, {}
    plan = {"n": len(frame), "profile": profile, "methods": methods, "skipped": skipped,
            "features": [], "model_features": [], "log_scales": {}}

    def select(name, kind, category, reason, **params):
        """输入方法名、类别、选择原因和参数，输出无返回值，将方法写入计划。"""
        if not re.fullmatch(r"[a-z][a-z0-9_]{0,47}", name) or name in methods:
            raise ValueError("重复或无效的检测名")
        methods[name] = {"kind": kind, "category": category, "reason": reason, "params": params}

    cols = [c for c, v in profile.items() if v["role"] == "measure"]
    currencies = [c for c in profile if re.search("currency|币种|货币", c, re.IGNORECASE)]
    if any(profile[c].get("unique", 0) > 1 for c in currencies):
        for c in cols.copy():
            if (c not in roles and re.search("salary|price|amount|cost|income|金额|价格|工资|薪资", c, re.IGNORECASE)
                    and not re.search(r"usd|cny|eur|美元|人民币", c, re.IGNORECASE)):
                cols.remove(c)
                skipped[c] = "存在多种货币，未确认统一单位"
    sparse = {c: len(frame) - v["valid"] for c, v in profile.items()
              if v["role"] not in ("ignore", "label", "identifier", "text")
              and v["valid"] < len(frame) * .5}
    plan["sparse"] = sparse
    for c in sparse:
        if c in cols and c not in roles:
            cols.remove(c)
            skipped[c] = "有效观测不足一半，保留空值证据，待确认是否为条件字段"
    plan["features"] = cols
    used = [c for c in cols if profile[c]["valid"] >= 10 and profile[c]["unique"] > 1]
    categories = [c for c, v in profile.items() if v["role"] in ("category", "group")]
    observed = [c for c, v in profile.items() if v["role"] not in
                {"label", "ignore", "text"} and v["valid"] < len(frame)]
    if observed or (used and not schema.get("rules") and not time):
        select("missing", "missing", "needs_review", "先记录原始空值或非有限值", columns=observed or used)
    _rules(frame, schema.get("rules", []), select, skipped)
    if schema.get("aggregate"):
        _aggregate(frame, reference, schema["aggregate"], select, skipped)
    if reference is not None and not (time.get("context") or schema.get("aggregate")):
        check_table(reference)
        inferred = discover_sum(frame, reference, profile, used)
        if inferred:
            select("detail_gap", "detail_gap", "needs_review", "推断汇总前先检查明细完整性", **inferred)
            select("learned_sum", "aggregate_sum", "statistical",
                   "同名键可稳定汇总，推断关系待业务确认", **inferred)
        else:
            skipped["reference"] = "未发现稳定的同名键一对多求和关系"
    axis = time_layout(frame, profile, time, skipped)
    if axis:
        _temporal(frame, reference, time, axis, used, select, skipped)
    explicit_rules = any(m["kind"] == "constraint" for m in methods.values())
    if not explicit_rules and not schema.get("aggregate") and not time.get("context"):
        candidates, excluded = discover(frame, used)
        plan["relation_limit_excluded"] = excluded
        if not candidates:
            skipped["relations"] = "未找到在发现集和验证集均稳定的关系，或可比较样本不足"
        for i, cfg in enumerate(candidates, 1):
            if cfg["op"] == "residual":
                select(f"residual_{i}", "residual", "statistical",
                       "稳健直线在两个子集上的典型误差均低于常数基线的四成", **cfg)
            else:
                select(f"relation_{i}", "relation", "statistical",
                       "两个子集均至少八成符合候选等式，仍需业务确认", **cfg)
    if schema.get("group") or (not axis and not explicit_rules and not schema.get("aggregate")):
        _group(frame, profile, schema.get("group", {}), cols if schema.get("group") else used,
               select, skipped)
    if not axis and not explicit_rules and not schema.get("aggregate"):
        _numeric(frame, used, select, skipped, plan)
        plan["features"] = used
        if categories and len(frame) >= 100:
            select("rare", "rare", "statistical", "低频类别仅提供复核线索，排除高基数列",
                   columns=categories, rate=.01, max_count=5)
    else:
        skipped["iforest"] = "优先核对已知关系或时间上下文，跳过全表联合排序"
    if not methods:
        skipped["auto"] = "缺少可评估的字段或足量样本，请确认角色及单位"
    return plan


def get_applicable_detectors(frame, weather=None, *, schema=None, numeric_columns=(), reference=None):
    """输入原表和参考数据，输出自动选择的检测配置。
    兼容早期第二个位置参数。新调用统一使用 reference 指定对照表。"""
    if weather is not None and reference is not None:
        raise ValueError("请只提供一张对照表")
    return build_detection_plan(frame, weather if reference is None else reference,
                                schema=schema, numeric_columns=numeric_columns)

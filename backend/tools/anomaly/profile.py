"""只从当前表推断列角色。规则、单位和实体关系需由数据提供方确认。"""

import re

import numpy as np
import pandas as pd

from .features import reserved_role, validate_row_ids


def check_table(frame):
    """输入数据表，输出合法时无返回值，结构不符时抛出异常。"""
    if (not isinstance(frame, pd.DataFrame) or not frame.columns.is_unique or
            "row_id" not in frame or any(not isinstance(c, str) or not c.strip() for c in frame)):
        raise ValueError("需要非空、唯一的列名和 row_id")
    validate_row_ids(frame.row_id.tolist())


def _calendar_format(values):
    """输入日期样本，输出匹配的日期格式或空值。
    要求整列支持同一日月次序，并且只有一种次序可行。"""
    s = values.dropna().astype("string")
    if len(s) and s.str.fullmatch(r"\d{1,2}[-/]\d{1,2}[-/]\d{4}( \d{1,2}:\d{2}(:\d{2})?)?").all():
        first = s.iloc[0]
        suffix = ("", " %H:%M", " %H:%M:%S")[first.count(":")]
        sep = "/" if "/" in first else "-"
        patterns = [sep.join(parts) + suffix for parts in (("%d", "%m", "%Y"), ("%m", "%d", "%Y"))]
        possible = [fmt for fmt in patterns
                    if pd.to_datetime(s, format=fmt, errors="coerce").notna().all()]
        if len(possible) == 1:
            return possible[0]


def parse_times(values, fmt=None):
    """输入时间列与可选格式，输出解析到统一时区的时间序列。
    没有明确的日月次序时拒绝歧义日期。"""
    if pd.api.types.is_datetime64_any_dtype(values):
        return pd.to_datetime(values, utc=True)
    fmt = fmt or _calendar_format(values)
    if fmt is None:
        values = values.astype("string").where(
            values.astype("string").str.match(r"^\d{4}[-/]\d{1,2}[-/]\d{1,2}(?:[ T]|$)"))
    return pd.to_datetime(values, format=fmt or "mixed", errors="coerce", utc=True)


def numeric(frame, fields):
    """输入表和选定列名，输出将无穷值置空的数值表。"""
    return frame[list(fields)].astype(float).replace([np.inf, -np.inf], np.nan)


def _auto_role(name, series, count, unique):
    """输入字段名、样本及计数，输出自动推断的字段角色。"""
    reserved = reserved_role(name)
    if reserved:
        return reserved
    if unique <= 1:
        return "constant"
    if pd.api.types.is_datetime64_any_dtype(series):
        return "time"
    if series.dtype.kind in "iuf":
        finite = series.replace([np.inf, -np.inf], np.nan).dropna()
        if not len(finite):
            return "ignore"
        integer = (finite % 1 == 0).all()
        # 排序后的实测量也可能唯一且单调，只有等差序列才据此视为序号。
        if (integer and count >= 10 and unique == count == len(series)
                and finite.astype(float).diff().dropna().nunique() == 1):
            return "identifier"
        if integer and unique <= min(8, count // 10):
            return "category"
        return "measure"
    if series.dtype.kind in "OSU" and parse_times(series).notna().sum() >= .95 * count:
        return "time"
    if unique <= min(100, count // 5):
        return "category"
    return "text"


def profile_frame(frame, roles=None, time_format=None):
    """输入原表和可选字段角色，输出类型、分布和角色画像。
    返回可序列化画像。对角色有疑问时允许显式收窄，不允许解禁标签。"""
    check_table(frame)
    roles = {} if roles is None else roles
    allowed = {"identifier", "entity", "time", "category", "group", "measure", "ignore", "label"}
    if not isinstance(roles, dict) or set(roles) - (set(frame) - {"row_id"}):
        raise ValueError("字段角色引用了不存在或保留的列")
    result = {}
    for name in sorted(set(frame) - {"row_id"}):
        s = frame[name]
        override = roles.get(name)
        protected = reserved_role(name)
        if override is not None and (
            override not in allowed or (protected == "label" and override not in ("ignore", "label"))
            or (protected == "identifier" and override not in ("identifier", "entity", "ignore"))
            or (protected and override == "measure")
        ):
            raise ValueError(f"字段角色不合法或尝试解禁标识和标签 {name}")
        # 真值、标签及定位标识不参与字段画像统计或候选选择。
        if protected == "label" or override in ("label", "ignore"):
            result[name] = {"role": override or protected}
            continue
        finite = s.replace([np.inf, -np.inf], np.nan) if s.dtype.kind in "iuf" else s
        count, unique = int(finite.count()), int(finite.nunique())
        role = override or _auto_role(name, s, count, unique)
        if role == "measure" and s.dtype.kind not in "iuf":
            raise ValueError(f"测量字段必须是数值类型 {name}")
        result[name] = {"role": role, "valid": count, "unique": unique,
                        "source": "declared" if override else "inferred"}
        if role == "time":
            result[name]["parsed"] = int(parse_times(s, time_format).notna().sum())
    return result


def choose_group(frame, profile, fields):
    """输入数据表、画像及候选字段，输出可用分组列与分组信息。
    先保证样本覆盖，再比较各组中位数相对总体的加权偏移。"""
    declared = [c for c, v in profile.items() if v["role"] == "group"]
    if declared:
        return declared, None
    if not fields:
        return [], None
    values = numeric(frame, fields)
    center = values.median()
    spread = values.quantile(.75) - values.quantile(.25)
    candidates = []
    for name, meta in profile.items():
        if meta["role"] != "category" or meta["unique"] < 2:
            continue
        counts = frame[name].value_counts()
        coverage = counts[counts >= 20].sum() / len(frame)
        if coverage >= .8 and (counts >= 20).sum() >= 2:
            semantic = bool(re.search(
                r"type|category|group|region|branch|department|segment|genre|类型|类别|分组|地区",
                name, re.IGNORECASE))
            supported = counts[counts >= 20]
            medians = values.groupby(frame[name], observed=True).median().loc[supported.index]
            shifts = ((medians - center).abs() / spread.where(spread > 0)).clip(upper=3)
            strength = float(shifts.fillna(0).mul(supported, axis=0).sum().mean() / len(frame))
            candidates.append((-round(strength, 1), not semantic, frame[name].dtype.kind in "iuf",
                               -coverage, meta["unique"], name, round(strength, 5)))
    if not candidates:
        return [], None
    best = min(candidates)
    return [best[-2]], best[-1]


def time_layout(frame, profile, time, skipped):
    """输入数据表、画像和时间配置，输出时间轴描述，跳过原因写入记录。
    从一个时间轴及可选实体键推断采样节奏。普通交易日志不强制等间隔。"""
    times = [c for c, v in profile.items() if v["role"] == "time"]
    if not time and not times:
        return None
    if not time and len(times) != 1:
        skipped["cadence"] = "存在多个时间轴，需要指定时间列"
        return None
    column = time.get("column") or times[0]
    keys = time.get("keys", [c for c, v in profile.items() if v["role"] == "entity"])
    if not keys:
        recurring = [c for c, v in profile.items() if v["role"] == "identifier"
                     and 1 < v["unique"] <= len(frame) // 10]
        if len(recurring) == 1 and "keys" not in time:
            keys = recurring
    if (not isinstance(keys, list) or len(set(keys)) != len(keys)
            or any(k not in profile or profile[k]["role"] in {"label", "ignore"} for k in keys)
            or column in keys or profile[column]["role"] != "time"):
        raise ValueError("时间键或实体键无效")
    fmt = time.get("format") or _calendar_format(frame[column])
    at = parse_times(frame[column], fmt)
    layout = frame[keys].copy()
    layout["__time__"] = at
    if layout.isna().any().any() or layout.duplicated().any():
        if time:
            raise ValueError("存在无效或重复的实体时间键")
        skipped["cadence"] = "时间缺失或重复，需确认实体键或聚合粒度"
        return None
    ordered = layout.sort_values("__time__")
    prev = (ordered.groupby(keys, observed=True)["__time__"] if keys else ordered["__time__"])
    gaps = (prev.diff().dt.total_seconds() / 60).dropna()
    minutes = time.get("minutes")
    if minutes is None:
        if len(gaps) < 10 or gaps.value_counts().iloc[0] < .60 * len(gaps):
            skipped["cadence"] = "有效间隔不足或缺少稳定采样周期"
            return None
        minutes = float(gaps.mode().iloc[0])
    if type(minutes) not in (int, float) or not np.isfinite(minutes) or minutes <= 0:
        raise ValueError("采样分钟数应为正的有限数值")
    axis = {"keys": keys, "column": column, "format": fmt, "minutes": minutes}
    # 只有连续至少八周、整天采样且每个活跃星期覆盖率足够时，才推断休息日。
    if "minutes" not in time and minutes == 1440 and not keys and (at.max() - at.min()).days >= 56:
        total = pd.date_range(at.min(), at.max(), freq="D").day_of_week.value_counts()
        coverage = at.dt.day_of_week.value_counts() / total
        if len(coverage.dropna()) < 7 and coverage.dropna().min() >= .8:
            axis["weekdays"] = sorted(int(k) for k in coverage.dropna().index)
    return axis

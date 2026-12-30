"""沿用 B 的 _read_json 数据形态，直接解析上传字节，避免 DataFrame 推断改写编号和空值。"""

import json
import math
import re

from fastapi import HTTPException

_INVALID_TEXT = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\ufffe\uffff]")


def unique_object(pairs):
    """输入 JSON 键值对，输出不含重复键的对象，避免后一个值覆盖前一个值。"""
    obj = {}
    for k, v in pairs:
        if k in obj:
            raise HTTPException(422, "JSON 对象含重复字段")
        obj[k] = v
    return obj


def finite_number(text):
    """输入 JSON 浮点字面量，输出有限数值。"""
    value = float(text)
    if not math.isfinite(value):
        raise HTTPException(422, "JSON 数字超出有限范围")
    return value


def decode(text):
    """输入一段 JSON，输出保留对象字段顺序的记录、数组或列集合。"""
    return json.loads(
        text,
        object_pairs_hook=unique_object,
        parse_constant=finite_number,
        parse_float=finite_number,
    )


def records(text, line_mode):
    """输入 JSON 文本，输出 B 支持的记录序列，兼容单条记录及逐行 JSON。"""
    if not line_mode:
        try:
            data = decode(text)
        except json.JSONDecodeError:
            # B 允许扩展名为 .json 的文件使用每行一条记录的格式。
            if "\n" not in text.strip() and "\r" not in text.strip():
                raise HTTPException(
                    422, "JSON 语法错误，请检查引号、逗号和括号"
                ) from None
        else:
            if isinstance(data, list):
                yield from data
                return
            if not isinstance(data, dict) or not data:
                raise HTTPException(422, "JSON 必须包含对象记录或记录数组")
            arrays = [v for v in data.values() if isinstance(v, list)]
            groups = [a for a in arrays if a and all(isinstance(r, dict) for r in a)]
            if len(groups) > 1:
                raise HTTPException(422, "JSON 包含多个记录数组，请仅保留一个数据表")
            if groups:
                yield from groups[0]
            elif len(arrays) == len(data):
                if len({len(a) for a in arrays}) != 1 or any(
                    isinstance(v, dict) for a in arrays for v in a
                ):
                    raise HTTPException(
                        422, "JSON 列式数据应为等长数组，不能混入对象记录"
                    )
                for values in zip(*arrays, strict=True):
                    yield dict(zip(data, values, strict=True))
            elif arrays:
                raise HTTPException(422, "JSON 包装对象中需要一个非空的对象记录数组")
            else:
                yield data
            return
    for n, line in enumerate(
        text.replace("\r\n", "\n").replace("\r", "\n").split("\n"), 1
    ):
        if line.strip():
            try:
                yield decode(line)
            except json.JSONDecodeError:
                raise HTTPException(
                    422, f"JSON 语法错误，逐行解析在第 {n} 行失败"
                ) from None


def flattened(obj, paths, row, max_columns, prefix=()):
    """输入嵌套记录，输出点分隔列。数组按 JSON 字符串保留，不扩增行数。"""
    if len(prefix) > 16:
        raise HTTPException(422, "JSON 对象层级超过 16 层")
    for key, value in obj.items():
        if (
            not key.strip()
            or len(key) > 128
            or _INVALID_TEXT.search(key)
            or any(ord(c) < 32 for c in key)
        ):
            raise HTTPException(422, "JSON 字段名为空、过长或含控制字符")
        path = (*prefix, key)
        if isinstance(value, dict) and value:
            flattened(value, paths, row, max_columns, path)
            continue
        name = ".".join(path).strip()
        if len(name) > 128:
            raise HTTPException(422, "JSON 展开后字段名超过 128 个字符")
        if paths.setdefault(name, path) != path:
            raise HTTPException(422, "JSON 展开后的字段名冲突，请检查点号或首尾空白")
        if len(paths) > max_columns:
            raise HTTPException(413, f"最多支持 {max_columns} 列")
        name.encode("utf8")
        if isinstance(value, (dict, list)):
            value = json.dumps(value, ensure_ascii=False, separators=(",", ":"))
        if isinstance(value, str):
            value.encode("utf8")
            if len(value) > 32767 or _INVALID_TEXT.search(value):
                raise HTTPException(
                    422, "JSON 单元格过长或含不能导出到 Excel 的控制字符"
                )
        elif type(value) is int and abs(value) >= 10**15:
            value = str(value)
        row[name] = value


def read_json(raw, line_mode, max_rows, max_columns, max_cells):
    """输入 UTF-8 字节和原有表格上限，输出表头与数据行。逻辑行号对应导出 Excel，第 2 行起算。"""
    try:
        text = raw.decode("utf-8-sig")
        paths = {}
        rows = []
        for i, obj in enumerate(records(text, line_mode), 1):
            if i > max_rows:
                raise HTTPException(413, f"最多支持 {max_rows} 个数据行")
            if not isinstance(obj, dict):
                raise HTTPException(422, f"JSON 第 {i} 条记录必须是对象")
            row = {}
            flattened(obj, paths, row, max_columns)
            if len(paths) * i > max_cells:
                raise HTTPException(413, "数据表最多支持 50 万个单元格")
            rows.append(row)
        if not rows or not paths:
            raise HTTPException(422, "JSON 没有可用的记录或字段")
    except UnicodeError:
        raise HTTPException(422, "JSON 必须使用有效的 UTF-8 编码") from None
    except (RecursionError, ValueError, OverflowError):
        raise HTTPException(422, "JSON 嵌套过深或数值无效") from None
    yield 1, list(paths)
    for n, row in enumerate(rows, 2):
        yield n, [row.get(k) for k in paths]

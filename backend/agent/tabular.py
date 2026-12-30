"""用户上传的表格解析。仅在服务端内存中生成预览和诊断记录。"""

import csv
import io
import math
import re
from dataclasses import dataclass, field
from datetime import date, datetime, time
from zipfile import ZipFile

import openpyxl
import pandas as pd
import xlrd
from defusedxml import ElementTree
from fastapi import HTTPException

from agent.json_table import read_json

MAX_BYTES = 10 * 1024 * 1024
MAX_ROWS = 50000
MAX_COLS = 200
MAX_CELLS = 500000
MISSING_MARKERS = frozenset({"?", "na", "n/a", "nan", "null"})
JSON_FORMATS = {"json", "jsonl", "ndjson"}
FORMATS = {"csv", "tsv", "xlsx", "xls"} | JSON_FORMATS


@dataclass
class Table:
    fields: list
    records: list
    sheets: list
    sheet_index: int | None
    encoding: str | None
    padding: dict = field(default_factory=dict)
    # 只供任务内导出使用，保留首尾空白、占位符和原始行号，不进入模型输入。
    originals: list = field(default_factory=list, repr=False)
    workbook_bytes: bytes | None = field(default=None, repr=False)
    header: list = field(default_factory=list)
    header_line: int = 1

    def describe(self):
        """输入当前表，输出给前端的结构和推断类型，保留原始文本值。"""
        return {
            "rows": len(self.records),
            "columns": len(self.fields),
            "fields": self.fields,
            "types": {
                name: infer_type(row[i] for _, row in self.records)
                for i, name in enumerate(self.fields)
            },
            "sheets": self.sheets,
            "sheet_index": self.sheet_index,
            "sheet": self.sheets[self.sheet_index] if self.sheets else None,
            "encoding": self.encoding,
        }


def infer_type(values):
    """输入一列标准化文本，输出预览类型，前导零编码作为文本。"""
    types = set()
    for value in values:
        if not value:
            continue
        if re.fullmatch(r"[+-]?0\d+", value):
            return "text"
        try:
            if not math.isfinite(float(value)):
                return "text"
            types.add("integer" if re.fullmatch(r"[+-]?\d+", value) else "number")
        except ValueError:
            try:
                datetime.fromisoformat(value)
                types.add("datetime")
            except ValueError:
                return "text"
    if not types:
        return "empty"
    if len(types) == 1:
        return types.pop()
    return "text" if "datetime" in types else "number"


def clean(value):
    """输入单元格，输出用于预览和诊断的文本，空白按缺失计。"""
    if value is None:
        return ""
    if isinstance(value, (date, time)):
        return value.isoformat()
    text = str(value).strip()
    if len(text) > 32768 or "\x00" in text:
        raise HTTPException(422, "单元格过长或包含二进制数据")
    return text


def collect(lines, sheets=None, index=None, encoding=None, *, keep_empty=False):
    """输入带源行号的数据流，输出表头和带源行号的有效记录。"""
    fields, records, originals = [], [], []
    padding = {}
    characters = 0
    for n, cells in lines:
        if n > MAX_ROWS + 1:
            raise HTTPException(413, "最多支持 50000 个数据行")
        if len(cells) > MAX_COLS:
            raise HTTPException(413, "最多支持 200 列")
        values = [clean(v) for v in cells]
        characters += sum(map(len, values))
        if characters > 16 * 1024 * 1024:
            raise HTTPException(413, "展开后的工作表文本过大")
        if sheets:
            # 格式化空白尾列不算数据列，稀疏行稍后补齐到表头宽度。
            while values and not values[-1]:
                values.pop()
        if not any(values) and not (fields and keep_empty):
            continue
        if not fields:
            if any(
                not v or len(v) > 128 or re.search(r"[\x00-\x1f]", v) for v in values
            ):
                raise HTTPException(
                    422, "表头必须非空，每列名称限 128 字且不能包含控制字符"
                )
            if len(values) != len(set(values)):
                raise HTTPException(422, "列名重复，请调整表头后上传")
            fields = values
            header = list(cells[: len(fields)])
            header_line = n
            continue
        if sheets:
            # Excel 稀疏行可能省略尾部空单元格。
            values += [""] * (len(fields) - len(values))
        if len(values) != len(fields):
            raise HTTPException(422, f"第 {n} 行列数与表头不符")
        if (len(records) + 1) * len(fields) > MAX_CELLS:
            raise HTTPException(413, "数据表最多支持 50 万个单元格")
        # 预览和 C/D 仍使用去空格后的值。B 只需要清理前的计数和定位信息。
        for k, raw, value in zip(fields, cells, values):
            if value and isinstance(raw, str) and raw != value:
                hit = padding.setdefault(k, {"count": 0, "evidence": []})
                hit["count"] += 1
                if len(hit["evidence"]) < 10:
                    hit["evidence"].append(n)
        records.append((n, tuple(values)))
        raw_row = list(cells[: len(fields)])
        originals.append((n, raw_row + [None] * (len(fields) - len(raw_row))))
    if not records:
        raise HTTPException(
            422, "请提供表头和至少一行有效数据，Excel 可指定 sheet_index"
        )
    return Table(
        fields,
        records,
        sheets or [],
        index,
        encoding,
        padding,
        originals,
        header=header,
        header_line=header_line,
    )


def delimited(raw, fmt):
    """输入 CSV 或 TSV 字节，输出带实际起始行号的解析表。"""
    if b"\0" in raw or raw.startswith((b"PK\x03\x04", b"\xd0\xcf\x11\xe0")):
        raise HTTPException(422, "文件内容与文本格式不符，请检查编码及扩展名")
    encoding = "utf-8-sig" if raw.startswith(b"\xef\xbb\xbf") else "utf-8"
    try:
        text = raw.decode(encoding)
    except UnicodeDecodeError:
        encoding = "gb18030"
        text = raw.decode(encoding)
    reader = csv.reader(
        io.StringIO(text, newline=""),
        delimiter="\t" if fmt == "tsv" else ",",
        strict=True,
    )

    def lines():
        """输入解析器状态，输出每条记录在文件中的起始行号和单元格。"""
        while True:
            n = reader.line_num + 1
            row = next(reader, None)
            if row is None:
                return
            yield n, row

    return collect(lines(), encoding=encoding)


def select_sheet(names, index):
    """输入工作表列表和可选编号，输出校验后的工作表序号。"""
    if not names or len(names) > 100:
        raise HTTPException(422, "工作簿须包含 1 至 100 张工作表")
    index = 0 if index is None else index
    if not 0 <= index < len(names):
        raise HTTPException(422, "工作表序号超出范围，从 0 开始")
    return index


def modern_excel(raw, index):
    """输入 xlsx 文件与工作表编号，输出选中表，不执行宏、外部链接或公式。"""
    with ZipFile(io.BytesIO(raw)) as archive:
        entries = archive.infolist()
        if len(entries) > 1500 or sum(e.file_size for e in entries) > 50 * 1024 * 1024:
            raise HTTPException(413, "Excel 解压后超过 50 MiB 或内部文件过多")
        if any(e.filename.lower().endswith("vbaproject.bin") for e in entries):
            raise HTTPException(422, "不支持含宏的工作簿")
        # 拒绝实体和 DTD，并提前限制畸形稀疏坐标。禁止将压缩内容解包到磁盘。
        for e in entries:
            if e.filename.startswith("xl/worksheets/") and e.filename.endswith(".xml"):
                with archive.open(e) as xml:
                    for _, item in ElementTree.iterparse(xml, forbid_dtd=True):
                        if (
                            item.tag.endswith("}row")
                            and int(item.get("r", "0")) > MAX_ROWS + 1
                        ):
                            raise HTTPException(413, "工作表行号超限")
                        item.clear()
    book = openpyxl.load_workbook(
        io.BytesIO(raw), read_only=True, data_only=False, keep_links=False
    )
    try:
        names = [s.title for s in book.worksheets]
        index = select_sheet(names, index)
        sheet = book.worksheets[index]
        sheet.reset_dimensions()

        def lines():
            """输入选中工作表，输出逐行单元格并拦截未固化的公式。"""
            for n, row in enumerate(sheet.iter_rows(), 1):
                if any(c.data_type == "f" for c in row):
                    raise HTTPException(422, "请将所选工作表的公式粘贴为值后上传")
                yield n, [c.value for c in row]

        table = collect(lines(), names, index)
        table.workbook_bytes = raw
        return table
    finally:
        book.close()


def legacy_excel(raw, index):
    """输入旧版二进制工作簿和编号，输出表格，公式只读取文件已有缓存值。"""
    if not raw.startswith(b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1"):
        raise HTTPException(422, "文件不是标准 XLS 工作簿")
    with xlrd.open_workbook(
        file_contents=raw, on_demand=True, ragged_rows=True
    ) as book:
        names = book.sheet_names()
        index = select_sheet(names, index)
        sheet = book.sheet_by_index(index)

        def lines():
            """输入旧工作表，输出带日期及错误单元格的原表记录。"""
            for i in range(sheet.nrows):
                values = []
                for c in sheet.row(i):
                    v = c.value
                    if c.ctype == xlrd.XL_CELL_DATE:
                        v = xlrd.xldate_as_datetime(v, book.datemode)
                    elif c.ctype == xlrd.XL_CELL_NUMBER and v.is_integer():
                        v = int(v)
                    elif c.ctype == xlrd.XL_CELL_ERROR:
                        v = xlrd.error_text_from_code.get(v, "#ERROR")
                    values.append(v)
                yield i + 1, values

        return collect(lines(), names, index)


def parse_table(raw, fmt, index=None):
    """输入已经过大小限制的文件、类型和工作表编号，输出校验后的 Table。"""
    try:
        if fmt == "xlsx":
            return modern_excel(raw, index)
        if fmt == "xls":
            return legacy_excel(raw, index)
        if index is not None:
            raise HTTPException(422, "仅 Excel 文件可指定工作表")
        if fmt in JSON_FORMATS:
            lines = read_json(raw, fmt != "json", MAX_ROWS, MAX_COLS, MAX_CELLS)
            return collect(
                lines,
                encoding="utf-8-sig" if raw.startswith(b"\xef\xbb\xbf") else "utf-8",
                keep_empty=True,
            )
        return delimited(raw, fmt)
    except HTTPException:
        raise
    except (ValueError, csv.Error, UnicodeError) as exc:
        raise HTTPException(
            422, "无法解析文件，请检查格式、编码、引号或工作簿内容"
        ) from exc
    except Exception as exc:
        # 第三方工作簿解析库对损坏文件可能抛出不同类型的异常。
        raise HTTPException(422, "工作簿损坏、加密或扩展名与内容不符") from exc


def reserved_role(name):
    """输入字段名，输出编号、标签或时间等保留角色，普通字段返回空值。
    所有检测入口共用的保留字段策略，支持大小写、下划线、驼峰和中文。"""
    key = re.sub(
        r"[^a-z0-9\u4e00-\u9fff]+",
        "_",
        re.sub(r"([a-z])([A-Z])", r"\1_\2", name.strip()).lower(),
    ).strip("_")
    tokens = set(key.split("_"))
    if (
        tokens
        & {
            "truth",
            "label",
            "labels",
            "target",
            "class",
            "outcome",
            "injected",
            "anomaly",
            "outlier",
            "potability",
            "quality",
            "groundtruth",
            "fraud",
        }
        or key in {"y_true", "y_pred", "y_test", "prediction", "isfraud"}
        or re.search(r"标签|真值|注入|异常标记|预测结果|是否异常", key)
    ):
        return "label"
    if (
        tokens
        & {
            "id",
            "uuid",
            "rank",
            "isbn",
            "isbn13",
            "code",
            "zip",
            "postcode",
            "zipcode",
            "key",
            "serial",
            "phone",
            "unnamed",
        }
        or key.endswith(
            (
                "ordernumber",
                "invoiceno",
                "identifier",
                "编号",
                "编码",
                "序号",
                "学号",
                "_number",
                "_no",
            )
        )
        or key
        in {"index", "row_index", "level_0", "number", "no", "uid", "sku", "rowid"}
    ):
        return "identifier"
    if key in {
        "date",
        "time",
        "date_time",
        "timestamp",
        "datetime",
        "日期",
        "时间",
        "时间戳",
    }:
        return "time"
    if tokens & {"year", "month", "quarter", "weekday"} or key in {"年份", "月份"}:
        return "calendar"


def measures(types):
    """输入列类型，输出排除编号、标签和时间字段的数值列。"""
    return [
        k
        for k, t in types.items()
        if t in ("integer", "number") and not reserved_role(k)
    ]


def describe_upload(table):
    """输入当前工作表，输出本表可用模式、数值候选列和已解析的类型。"""
    info = table.describe()
    # 仅当其余值都可识别为数字时，才把占位符当作缺失，保留文本列中的字面值。
    markers = MISSING_MARKERS
    normalize = set()
    for i, k in enumerate(table.fields):
        if info["types"][k] != "text" or reserved_role(k):
            continue
        kind = infer_type(
            row[i] for _, row in table.records if row[i].lower() not in markers
        )
        if kind in ("integer", "number"):
            normalize.add(i)
            info["types"][k] = kind
    if normalize:
        table.records = [
            (
                n,
                tuple(
                    "" if i in normalize and val.lower() in markers else val
                    for i, val in enumerate(row)
                ),
            )
            for n, row in table.records
        ]
    fields = measures(info["types"])
    return {
        **info,
        "numeric_columns": fields,
        "modes": upload_modes(fields, info["rows"]),
    }


def upload_modes(fields, rows):
    """输入候选数值列和行数，输出可用于预览和目录的治理模式。"""
    modes = ["diagnose"]
    if len(fields) >= 2 and rows >= 2:
        modes.append("completion")
    if fields:
        modes.append("anomaly")
    return modes


def row_keys(rows, profile):
    """输入原始行和字段名，输出有效的业务 row_id，缺失或重复时统一使用源行号。"""
    if profile.get("method") != "upload":
        return [r["row_id"] for r in rows]
    if "row_id" in profile["fields"]:
        index = profile["fields"].index("row_id")
        keys = [row[index] for _, row in rows]
        if all(keys) and len(keys) == len(set(keys)):
            return keys
    return [n for n, _ in rows]


def frame_for(rows, profile):
    """输入预置记录或上传记录，输出原序 DataFrame，缺失数值保留为 NaN。"""
    if profile.get("method") == "upload":
        frame = pd.DataFrame([row for _, row in rows], columns=profile["fields"])
        frame["row_id"] = row_keys(rows, profile)
        types = profile["types"]
    else:
        frame = pd.DataFrame(rows)
        types = {k: "number" for k in profile["fields"]}
    for name, kind in types.items():
        if name == "row_id":
            continue
        series = frame[name].replace("", None)
        frame[name] = series.astype(float) if kind in ("number", "integer") else series
    return frame

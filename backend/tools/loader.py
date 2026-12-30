"""B 的案例清单与表格读取。生产入口只接受 A 登记的编号和已校验的上传数据。"""

from pathlib import Path

import pandas as pd

from agent.tabular import infer_type, parse_table

ROOT = Path(__file__).resolve().parents[1] / "fixtures"
DEFAULT_REGISTRY = ROOT / "cases.csv"
ROW_ID = "row_id"


def load_registry():
    """输入服务端固定清单，输出经过字段与编号检查的案例表。"""
    df = pd.read_csv(
        DEFAULT_REGISTRY, encoding="utf-8-sig", dtype=str, keep_default_na=False
    )
    required = {"case_id", "name", "source", "file", "modes"}
    if (
        not required.issubset(df)
        or not df.case_id.is_unique
        or (df.case_id == "").any()
    ):
        raise ValueError("预置案例清单缺列或编号异常")
    return df


def list_cases():
    """输入已登记的案例表，输出 A 的公开选项，不暴露本地路径。"""
    items = []
    for row in load_registry().itertuples(index=False):
        modes = row.modes.split("|")
        items.append(
            {
                "case_id": row.case_id,
                "name": row.name,
                "source": row.source,
                "modes": modes,
                "reason": "" if len(modes) == 3 else "含文本或原始空值，仅供诊断",
            }
        )
    return items


def load_dataset(case_id):
    """输入预置案例编号，输出保留原始行标识的行字典和文件元数据。"""
    registry = load_registry()
    hit = registry[registry["case_id"] == case_id]
    if hit.empty:
        raise ValueError("未登记的案例")
    entry = hit.iloc[0]
    path = (ROOT / entry["file"]).resolve()
    if path.parent != ROOT or path.suffix.lower() != ".csv":
        raise ValueError("预置文件不在许可范围内")
    table = parse_table(path.read_bytes(), "csv")
    rows = []
    ids = {}
    for line, values in table.records:
        row = dict(zip(table.fields, values))
        rid = row.setdefault(ROW_ID, str(line))
        if not rid:
            raise ValueError("预置案例行标识不能为空")
        ids[line] = rid
        rows.append(row)
    if len(set(ids.values())) != len(ids):
        raise ValueError("预置案例行标识重复")
    padding = {
        k: {"count": item["count"], "evidence": [ids[n] for n in item["evidence"]]}
        for k, item in table.padding.items()
        if k != ROW_ID
    }
    return rows, {"file": path.name, "source": entry["source"], "padding": padding}


def data_frame(rows, meta):
    """输入预置字典行或上传的带行号元组，输出以证据行号为索引的表和字段类型。"""
    if meta.get("dataset_id") or meta.get("method") == "upload":
        data = pd.DataFrame(
            [r for _, r in rows], columns=meta["fields"], index=[n for n, _ in rows]
        )
        types = meta["types"]
    else:
        data = pd.DataFrame(rows).set_index(ROW_ID)
        types = {k: infer_type(data[k]) for k in data.columns}
    # 上传方自带的 row_id 仍是业务列，证据行号另存于索引，不能覆盖它。
    return data.replace("", None), types

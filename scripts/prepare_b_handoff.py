"""Build a local, read-only browser input from B's handoff_E directory."""
import argparse
import csv
import json
from pathlib import Path


def read_case(folder, profile_path):
    profile = json.loads(profile_path.read_text(encoding="utf-8-sig"))
    case_id, name = profile["case_id"], profile["file"]
    stem = Path(name).stem
    document = json.loads((folder / f"04_issues_{stem}.json").read_text(encoding="utf-8-sig"))
    if not case_id or document["case_id"] != case_id or document["file"] != name:
        raise ValueError(f"{name} 案例编号或文件不匹配")
    candidates = list(folder.glob(f"*_{stem}_with_row_id.csv"))
    if len(candidates) != 1:
        raise ValueError(f"{name} 需要唯一的完整 row_id 文件")
    columns = profile["columns"]
    keys = [col["name"] for col in columns]
    index = {}
    with candidates[0].open(encoding="utf-8-sig", newline="") as stream:
        reader = csv.DictReader(stream)
        if reader.fieldnames != ["row_id", *keys] or len(keys) != len(set(keys)):
            raise ValueError(f"{name} 表头不一致")
        for raw in reader:
            rid = raw.pop("row_id")
            if not rid or not rid.strip() or rid in index or None in raw or None in raw.values():
                raise ValueError(f"{name} 行标识缺失、重复或列数不符")
            index[rid] = {key: value if value != "" else None for key, value in raw.items()}
    if len(index) != profile["row_count"] or len(keys) != profile["column_count"]:
        raise ValueError(f"{name} 全表维度不一致")
    for col in columns:
        missing = sum(row[col["name"]] is None for row in index.values())
        if col["null_count"] != missing:
            raise ValueError(f"{name} 字段缺失数与原表不符")
    if sum(c["null_count"] for c in columns) != profile["missing_cells"]:
        raise ValueError(f"{name} 缺失总数不一致")
    issues = document["issues"]
    if document["summary"]["total"] != len(issues):
        raise ValueError(f"{name} 问题数不一致")
    for issue in issues:
        evidence = issue["evidence"]
        field = evidence["column"]
        ids = [str(i) for i in evidence["row_ids"]]
        if evidence["file"] != name or field not in [*keys, "(整行)"] or len(ids) != len(set(ids)):
            raise ValueError(f"{name} 证据来源错误")
        for rid in ids:
            if rid not in index:
                raise ValueError(f"{name} 引用了不存在的 row_id")
            if issue["issue_type"] == "missing_values" and index[rid][field] is not None:
                raise ValueError(f"{name} 缺失证据与原表不符")
    return {
        "case_id": case_id, "file": name, "profile": profile, "issues": issues,
        "original_rows": [{"row_id": rid, "values": row} for rid, row in index.items()],
    }


def prepare(folder):
    cases = [read_case(folder, p) for p in sorted(folder.glob("03_profile_*.json"))]
    if not cases or len(set(item["case_id"] for item in cases)) != len(cases):
        raise ValueError("缺少数据画像或案例编号重复")
    return {"format": "da-b-handoff-1", "cases": cases}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    args = parser.parse_args()
    payload = prepare(args.folder)
    output = Path(__file__).resolve().parents[1] / ".tools" / "b-handoff.json"
    output.parent.mkdir(exist_ok=True)
    content = json.dumps(payload, ensure_ascii=False, allow_nan=False)
    output.write_text(content, encoding="utf-8")
    for case in payload["cases"]:
        print(case["file"], len(case["original_rows"]), "rows", len(case["issues"]), "issues")
    print(output)

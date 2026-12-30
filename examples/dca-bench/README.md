# 两个同时含缺失值和离群值的 DCA-Bench 案例

三个 CSV 均为 DCA-Bench 快照中的原文件，保留原始列名、顺序和空值。第 1 行是表头，第 2 行是第一条数据。以下行号可直接在 Excel 中定位。

| 案例 | 数据行数 | 缺失值 | 可核查的异常线索 |
| --- | ---: | --- | --- |
| [水质检测](water/WaterPotability.csv) | 3,276 | 1,265 行含缺失值，共 1,434 个空单元格 | 第 3016 行同时有 `Sulfate` 缺失和 `ph = 0` |
| 股票行情 [A](stocks/A_data.csv) 和 [AAL](stocks/AAL_data.csv) | 各 1,258 | 两表第 1251 行都缺 `Open` 和 `Low`，共 4 个空单元格 | 两表第 691 行的成交量均为 20,886,865。两份文件的股票代码不同，其他列逐行完全相同 |

## 水质检测

缺失分布为 `ph` 491 个、`Sulfate` 781 个、`Trihalomethanes` 162 个。第 2 行的 `ph` 为空，第 3016 行的 `ph` 是数值 0，导入时应保留两者的区别。

忽略空值后，按 1.5 倍四分位距计算的 pH 参考区间约为 3.1396 至 11.0155。共有 46 个观测落在区间外，包括第 3016 行的 0 和第 2077 行约为 14 的值。此区间只描述这批样本的分布。`Potability` 是水质分类字段，不能当作异常检测真值。

## 股票行情

2017-07-31（第 1251 行）缺少开盘价和最低价。按每张表的成交量分布单独计算，1.5 倍四分位距上界为 8,424,867.25。每张表有 31 行超出上界，其中 2015-05-11（第 691 行）成交量最高。放量可能是正常交易现象。

跨文件核对时，以日期为键比较 `Open`、`High`、`Low`、`Close`、`Volume`。两表的日期、数值和缺失位置全部一致，只有 `Name` 不同。请核对数据来源和代码映射，不能仅凭重复确定哪一份正确。此重复现象通过下方的独立对照检查确认。

## 从仓库根目录运行

按 [D 岗接入说明](../../tools/README.md) 安装依赖。示例在内存中添加 CSV 行号，不改写原文件。每张表单独运行，避免不同股票出现重复的行标识。

```python
from pathlib import Path
import pandas as pd
from tools import detect_for_a

root = Path("examples/dca-bench")
for path in sorted(root.glob("*/*.csv")):
    frame = pd.read_csv(path)
    frame.insert(0, "row_id", frame.index + 2)
    report = detect_for_a(frame)
    if not report["verified"]:
        raise RuntimeError(report["reason"])
    lines = {2, 11, 20, 2077, 3016} if path.parent.name == "water" else {2, 691, 1251}
    print(path.name, report["summary"])
    for group in ("missing_values", "review_candidates", "anomalies"):
        for item in report[group]:
            if item["row_id"] in lines:
                print(group, item)

a = pd.read_csv(root / "stocks/A_data.csv").set_index("Date")
aal = pd.read_csv(root / "stocks/AAL_data.csv").set_index("Date")
assert a.index.is_unique and aal.index.is_unique
assert a["Name"].eq("A").all() and aal["Name"].eq("AAL").all()
pd.testing.assert_frame_equal(a.drop(columns="Name"), aal.drop(columns="Name"))
```

以上统计使用完整原表。单字段离群统计与多算法融合的告警数口径不同。两例都没有逐行异常真值，不能据此计算准确率、召回率或 F1。

## 数据来源

来自 [DCA-Bench 固定快照](https://huggingface.co/datasets/trais-lab/DCA-Bench/tree/7199bed3ee1523d9ccc225fd025c73729581df70)。[案例许可清单](https://docs.google.com/spreadsheets/d/1jweqxg7jZ97Knl1f2Y64RqolDc8x14kLS9iJn8rjkbc/edit?gid=0#gid=0) 的 Dataset License 栏对两例均标注为 [CC0](https://creativecommons.org/publicdomain/zero/1.0/)。以下问题定位基于本快照，源站后续版本可能有差异。

- [Water Potability](https://www.kaggle.com/datasets/adityakadiwal/water-potability/data)，案例 [8c589f0a-9b7e-4dae-9949-b31a633b1239](https://huggingface.co/datasets/trais-lab/DCA-Bench/tree/7199bed3ee1523d9ccc225fd025c73729581df70/Kaggle/files/8c589f0a-9b7e-4dae-9949-b31a633b1239)。
- [S&P 500 Stock Data](https://www.kaggle.com/datasets/camnugent/sandp500/data)，案例 [d26e0fa3-47a4-4ff1-9aed-6c61bdb74545](https://huggingface.co/datasets/trais-lab/DCA-Bench/tree/7199bed3ee1523d9ccc225fd025c73729581df70/Kaggle/files/d26e0fa3-47a4-4ff1-9aed-6c61bdb74545/individual_stocks_5yr)，选取其中两份单股明细。

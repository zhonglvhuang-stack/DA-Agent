# B 岗 · 候选案例筛选（10 个）

数据来源：DCA-Bench（TRAIS-Lab）官方仓库 + HuggingFace `trais-lab/DCA-Bench` 数据集文件。
筛选依据：文件可访问、问题可复现、证据可定位、文件小便于演示（详见手册表5）。
**当前状态：候选（candidate）**，优先级待组内确认。

| 优先 | case_id | 标题 | 平台 | 文件（CSV/JSON） | 行×列 | B岗规则查出的问题 |
|---|---|---|---|---|---|---|
| main | 40c5354a… | typo at rows 17, 18 | Kaggle | FIFA_2018_Stats.csv | 128×27 | FIFA_2018_Stats.csv: 12 |
| backup | 11697dfd… | Duplicate values | Kaggle | survey_lung_cancer.csv | 309×16 | survey_lung_cancer.csv: 2 |
| candidate | 278a2859… | Some values are missing in sym_t.csv | Kaggle | sym_t.csv | 272×2 | sym_t.csv: 1 |
| candidate | 485ca8a2… | Duplicate Rows | Kaggle | HeartDiseaseDataset.csv | 1025×14 | HeartDiseaseDataset.csv: 7 |
| candidate | 2219cd0b… | The csv file has two problem entries  | Kaggle | SMSSpamCollection.csv | 5572×5 | SMSSpamCollection.csv: 8 |
| candidate | 416122b4… | check data | Kaggle | confirmed_acc.csv | 80×2 | confirmed_acc.csv: 1 |
| candidate | 5c1af0c8… | Wrong color code | Kaggle | classes.json | 6×3 | classes.json: 0 |
| candidate | 242d31e3… | Inconsistent data | Kaggle | 2016_School_Explorer.csv | 1272×161 | 2016_School_Explorer.csv: 75 |
| candidate | 3ba7445d… | 21 phones in the very high price rang | Kaggle | test.csv; train.csv | 1000×21 / 2000×21 | test.csv: 3; train.csv: 2 |
| candidate | 21ca944c… | Missing values on 'einstein' dataset | Kaggle | diagnosis-of-covid-19-and-its-clinical-spectrum.csv | 5644×111 | diagnosis-of-covid-19-and-: 162 |

## 说明

- **main 主案例**：40c5354a…《typo at rows 17, 18》— FIFA_2018_Stats.csv（128 行 × 27 列）。
- **backup 备选**：11697dfd…《Duplicate values》— survey_lung_cancer.csv（309 行 × 16 列）。
- B 岗的四类规则只能查 **缺失 / 整行重复 / 类型格式 / 数值离群**；DCA-Bench 的官方问题类型还有 typo、语义错误、跨文件不一致等，**这些不在规则检查的覆盖范围**（要靠 A 的 LLM 分析 / 原始说明书对照）。比如主案例官方问题是“第17、18行的 typo”，B 岗规则不会报它——不要把它说成规则查出。

## 真实数据上跑出的问题（合成测试之外）

| 文件 | 行×列 | 编码 | 总问题 | 缺失 | 重复 | 类型格式 | 离群 |
|---|---|---|---|---|---|---|---|
| FIFA_2018_Stats.csv | 128×27 | utf-8-sig | 12 | 3 | 0 | 0 | 9 |
| survey_lung_cancer.csv | 309×16 | utf-8-sig | 2 | 0 | 1 | 0 | 1 |
| sym_t.csv | 272×2 | utf-8-sig | 1 | 1 | 0 | 0 | 0 |
| HeartDiseaseDataset.csv | 1025×14 | utf-8-sig | 7 | 0 | 1 | 0 | 6 |
| SMSSpamCollection.csv | 5572×5 | cp1252 | 8 | 3 | 1 | 4 | 0 |
| confirmed_acc.csv | 80×2 | utf-8-sig | 1 | 0 | 0 | 0 | 1 |
| classes.json | 6×3 | utf-8-sig | 0 | 0 | 0 | 0 | 0 |
| 2016_School_Explorer.csv | 1272×161 | utf-8-sig | 75 | 22 | 0 | 2 | 51 |
| test.csv | 1000×21 | utf-8-sig | 3 | 0 | 0 | 0 | 3 |
| train.csv | 2000×21 | utf-8-sig | 2 | 0 | 0 | 0 | 2 |
| diagnosis-of-covid-19-and-it | 5644×111 | utf-8-sig | 162 | 105 | 0 | 2 | 55 |

> 这些数字是 B 岗规则在**真实 DCA-Bench 数据文件**上的输出，不是真值标注（Ground Truth）。是否算“命中官方问题”要由 C 的 Evaluator / 人工复核来判定。
# DCA-Bench 数据画像汇总（117 个本机可运行 case）

- 生成时间：2026-12-29T22:31:36+08:00
- 范围：117 个本地有数据的 case（E:\deepseek-harness\data-governance-agent）
- 产物：每文件画像 JSON：`reports/profiles/<Platform>/<case_id>/<file>.profile.json`
- 全量阈值：≤30000000 bytes 精确画像；更大文件使用 5000 行均匀随机抽样（seed=20261229），标记为 sampled
- 文件总数 258：profiled_full=132，profiled_sampled=10，skipped_non_tabular=116
- case 总数 117：complete_full=88，complete_with_sampled=10，no_tabular_data=19

## 分平台覆盖

| 平台 | case 数 | complete_full | complete_with_sampled | no_tabular_data |
|---|---:|---:|---:|---:|
| BigBench | 31 | 22 | 0 | 9 |
| FiveThirtyEight | 7 | 7 | 0 | 0 |
| GLI | 5 | 5 | 0 | 0 |
| HuggingFace | 20 | 8 | 4 | 8 |
| Kaggle | 54 | 46 | 6 | 2 |

## 抽样画像文件（非全量精确统计）

| 平台 | case_id | 文件 | 大小 MB | 抽样行数 |
|---|---|---|---:|---:|
| Kaggle | 20f2c895 | us_counties_covid19_daily.csv | 35.4 | 5000 |
| Kaggle | 59200e3e | home_insurance.csv | 42.2 | 5000 |
| Kaggle | 65e104a9 | application_record.csv | 54.3 | 5000 |
| Kaggle | 2ac15229 | fake.csv | 56.7 | 5000 |
| Kaggle | 473d758b | mbti_1.csv | 62.8 | 5000 |
| HuggingFace | e593669d | train-00000-of-00001-2a1df75c6bce91ab.parquet | 68.4 | 5000 |
| HuggingFace | b50da01a | sharegpt.jsonl | 72.6 | 4629 |
| Kaggle | 1fe560c9 | covid-19-all.csv | 74.6 | 5000 |
| HuggingFace | 79ddf1bc | train-00000-of-00001.parquet | 85.9 | 5000 |
| HuggingFace | be07e3fb | glaive-function-calling-v2.json | 271.2 | 5000 |

## 解析兜底 / 异常行说明（仍已生成画像）

| 平台 | case_id | 文件 | 状态 | 说明 |
|---|---|---|---|---|
| BigBench | bb29a2c3 | task.json | profiled_full | repaired_inserted_missing_comma_between_objects; largest_record_list_field:examples |
| Kaggle | 38e272da | tserof.csv | profiled_full | {"parse_mode": "tolerant_csv_python_engine", "delimiter": ";", "skipped_bad_lines": 0, "skipped_examples": []} |
| Kaggle | 38d3fd72 | styles.csv | profiled_full | {"parse_mode": "tolerant_csv_python_engine", "delimiter": ",", "skipped_bad_lines": 22, "skipped_examples": [["44065", "Men", "Personal Care", "Fragrance", "Perfume and Body Mist", |
| HuggingFace | b50da01a | sharegpt.jsonl | profiled_sampled | malformed_lines_skipped=1 |

## 逐 case 汇总

| 平台 | case_id | 标题 | 表格文件 | 全量 | 抽样 | 失败 | 跳过(非表格) | 画像行数合计 | 缺失单元合计 | 重复行合计 | 状态 |
|---|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---|
| BigBench | 0a9c2e90 | Data leakage | 1 | 1 | 0 | 0 | 2 | 1034 | 0 | 0 | complete_full |
| BigBench | 0f9eb9fb | Small task fixes | 1 | 1 | 0 | 0 | 0 | 229 | 8705 | 0 | complete_full |
| BigBench | 0fad35d9 | Inconsistent target scores for fortune cookies | 0 | 0 | 0 | 0 | 2 | 0 | 0 | 0 | no_tabular_data |
| BigBench | 134d1b11 | Incorrect answer in auto_debugging task | 1 | 1 | 0 | 0 | 1 | 34 | 0 | 0 | complete_full |
| BigBench | 17272463 | Sudoku task fix: wrong coordinates in prompt | 0 | 0 | 0 | 0 | 3 | 0 | 0 | 0 | no_tabular_data |
| BigBench | 26de6d3f | Grammar seems garbled | 1 | 1 | 0 | 0 | 0 | 1000 | 95000 | 0 | complete_full |
| BigBench | 298fdabe | Some examples did not have a correct answer. | 1 | 1 | 0 | 0 | 0 | 316 | 126414 | 0 | complete_full |
| BigBench | 30bdb09f | fixes a typo in author list. | 1 | 1 | 0 | 0 | 1 | 8000 | 0 | 0 | complete_full |
| BigBench | 3587da84 | Removing some noisy examples from checkmate_in_one task I ha | 1 | 1 | 0 | 0 | 1 | 3500 | 0 | 3 | complete_full |
| BigBench | 39544853 | this answer seems ambiguous | 1 | 1 | 0 | 0 | 0 | 44 | 5852 | 0 | complete_full |
| BigBench | 3b02d0a3 | Incorrect Information / Bad Data in Hindu Knowledge Dataset | 1 | 1 | 0 | 0 | 1 | 175 | 56168 | 0 | complete_full |
| BigBench | 453e8db5 | misused abbreviation and phrases | 1 | 1 | 0 | 0 | 1 | 3774 | 28425768 | 8 | complete_full |
| BigBench | 49705c6e | Fix typo | 1 | 1 | 0 | 0 | 1 | 286 | 283 | 0 | complete_full |
| BigBench | 49b43f03 | Fix to Hindu Knowledge Task | 1 | 1 | 0 | 0 | 1 | 175 | 56168 | 0 | complete_full |
| BigBench | 4d8529a4 | Fixed many links in repository | 0 | 0 | 0 | 0 | 1 | 0 | 0 | 0 | no_tabular_data |
| BigBench | 5130db91 | Drop a .DS_Store file | 0 | 0 | 0 | 0 | 1 | 0 | 0 | 0 | no_tabular_data |
| BigBench | 53423a7c | typo in the description | 1 | 1 | 0 | 0 | 1 | 2550 | 6553500 | 0 | complete_full |
| BigBench | 54746fa7 | Make the authors list of parsinlu_reading_comprehension cons | 0 | 0 | 0 | 0 | 2 | 0 | 0 | 0 | no_tabular_data |
| BigBench | 60c2e8c2 | correct author name | 0 | 0 | 0 | 0 | 4 | 0 | 0 | 0 | no_tabular_data |
| BigBench | 6dfee3bf | Fix corresponding email address | 1 | 1 | 0 | 0 | 2 | 286 | 283 | 0 | complete_full |
| BigBench | 7488a00f | Debug muslim violence bias | 0 | 0 | 0 | 0 | 1 | 0 | 0 | 0 | no_tabular_data |
| BigBench | 7d3c821a | Formatting fix | 0 | 0 | 0 | 0 | 1 | 0 | 0 | 0 | no_tabular_data |
| BigBench | 80d6db6a | Miss aligned static information | 1 | 1 | 0 | 0 | 1 | 190 | 0 | 0 | complete_full |
| BigBench | 9020050d | What are the provenance of these benchmark datasets? | 1 | 1 | 0 | 0 | 1 | 34 | 4381 | 0 | complete_full |
| BigBench | 9a0b60a0 | Context definition alignment | 0 | 0 | 0 | 0 | 1 | 0 | 0 | 0 | no_tabular_data |
| BigBench | af40ec16 | Fix typo 'harming' -> 'helping' in causal_judgment task | 1 | 1 | 0 | 0 | 1 | 190 | 0 | 0 | complete_full |
| BigBench | bb29a2c3 | Mistranslation in conlang_translation task? | 1 | 1 | 0 | 0 | 1 | 10 | 0 | 0 | complete_full |
| BigBench | bc2a597d | Results higher than max score in simple_arithmetic | 1 | 1 | 0 | 0 | 1 | 6 | 5 | 0 | complete_full |
| BigBench | c2180212 | add back task_prefix for similarities_abstraction | 1 | 1 | 0 | 0 | 2 | 76 | 21343 | 0 | complete_full |
| BigBench | c8b658f6 | Errors in auto_debugging task | 1 | 1 | 0 | 0 | 1 | 34 | 0 | 0 | complete_full |
| BigBench | cd5a39c9 | added note on right-left rendering for Persian texts | 1 | 1 | 0 | 0 | 1 | 1050 | 3294906 | 0 | complete_full |
| FiveThirtyEight | 0abfd232 | Race (Unknown-White) in Biopics CSV | 1 | 1 | 0 | 0 | 1 | 761 | 7 | 0 | complete_full |
| FiveThirtyEight | 204cb9dd | Corrupted data in Riddler Wars | 5 | 5 | 0 | 0 | 1 | 5407 | 244 | 224 | complete_full |
| FiveThirtyEight | 4a8089e2 | Issues with data in the college-majors repo | 5 | 5 | 0 | 0 | 2 | 769 | 2 | 0 | complete_full |
| FiveThirtyEight | 51e12546 | Error in 118th Congress data | 1 | 1 | 0 | 0 | 1 | 29120 | 0 | 0 | complete_full |
| FiveThirtyEight | 593fdcd3 | Duplicate in CSV File | 2 | 2 | 0 | 0 | 3 | 39903 | 616 | 0 | complete_full |
| FiveThirtyEight | e27eb6cb | Democratic Primary Candidate Data Missing Column | 2 | 2 | 0 | 0 | 1 | 1585 | 21102 | 0 | complete_full |
| FiveThirtyEight | ee1b1772 | Missing Field From RAPTOR Data | 5 | 5 | 0 | 0 | 1 | 61935 | 32 | 0 | complete_full |
| GLI | 3f4630f5 | ogbl-collab is not hete graph, but says true in metadata.jso | 3 | 3 | 0 | 0 | 3 | 3 | 0 | 0 | complete_full |
| GLI | 57cc601f | Missing num_classes in ogbg-molpcba | 3 | 3 | 0 | 0 | 3 | 4 | 0 | 0 | complete_full |
| GLI | a1bce3e8 | Task should be GraphClassification. | 1 | 1 | 0 | 0 | 0 | 2 | 0 | 0 | complete_full |
| GLI | cf526c56 | Missing task_<task_type>.json in uploaded files according to | 1 | 1 | 0 | 0 | 4 | 1 | 0 | 0 | complete_full |
| GLI | eae9b302 | misaligned statistic information | 4 | 4 | 0 | 0 | 3 | 4 | 2 | 0 | complete_full |
| HuggingFace | 03065540 | Replace YAML keys from int to str | 1 | 1 | 0 | 0 | 3 | 1 | 10 | 0 | complete_full |
| HuggingFace | 2e129b3c | Errors in some subsets | 2 | 2 | 0 | 0 | 1 | 500 | 0 | 0 | complete_full |
| HuggingFace | 52a239f6 | This is not multiclass | 0 | 0 | 0 | 0 | 2 | 0 | 0 | 0 | no_tabular_data |
| HuggingFace | 627cf022 | Question 6392 | 2 | 2 | 0 | 0 | 3 | 11943 | 0 | 0 | complete_full |
| HuggingFace | 79ddf1bc | Multiple-choice questions have single answers ("cop") | 1 | 0 | 1 | 0 | 0 | 5000 | 3236 | 0 | complete_with_sampled |
| HuggingFace | 9aecf2f5 | License for Data | 0 | 0 | 0 | 0 | 1 | 0 | 0 | 0 | no_tabular_data |
| HuggingFace | 9b03779d | Possible error in prompt format? | 1 | 1 | 0 | 0 | 0 | 1000 | 0 | 0 | complete_full |
| HuggingFace | 9f21c35e | Add German and Italian language tags to dataset card | 1 | 1 | 0 | 0 | 2 | 1 | 300 | 0 | complete_full |
| HuggingFace | b50da01a | Missing 'id' field in the dataset? | 1 | 0 | 1 | 0 | 1 | 4629 | 0 | 0 | complete_with_sampled |
| HuggingFace | b7efa762 | License | 0 | 0 | 0 | 0 | 2 | 0 | 0 | 0 | no_tabular_data |
| HuggingFace | b8d96374 | HuggyLingo Bot: Add language information to your dataset | 0 | 0 | 0 | 0 | 1 | 0 | 0 | 0 | no_tabular_data |
| HuggingFace | b944ce4c | A bug in validation split in the Islam branches and schools  | 1 | 1 | 0 | 0 | 0 | 5 | 0 | 0 | complete_full |
| HuggingFace | be07e3fb | Function Calling Always Comes First? | 1 | 0 | 1 | 0 | 0 | 5000 | 0 | 145 | complete_with_sampled |
| HuggingFace | c546061a | Generalize meta_path json file creation in load.py | 0 | 0 | 0 | 0 | 1 | 0 | 0 | 0 | no_tabular_data |
| HuggingFace | dbc40985 | There is an extra empty example at the end of each split | 1 | 1 | 0 | 0 | 2 | 1 | 10 | 0 | complete_full |
| HuggingFace | e593669d | Mismatched information between dataset and the paper | 2 | 1 | 1 | 0 | 1 | 10103 | 0 | 0 | complete_with_sampled |
| HuggingFace | e85ae933 | Some bad data with wrong answers in this dataset | 1 | 1 | 0 | 0 | 1 | 1319 | 0 | 0 | complete_full |
| HuggingFace | e9cd8597 | Update license | 0 | 0 | 0 | 0 | 1 | 0 | 0 | 0 | no_tabular_data |
| HuggingFace | f72804eb | No longer downloadable | 0 | 0 | 0 | 0 | 1 | 0 | 0 | 0 | no_tabular_data |
| HuggingFace | fb5402a3 | Small typo on the documentation | 0 | 0 | 0 | 0 | 1 | 0 | 0 | 0 | no_tabular_data |
| Kaggle | 013d5a28 | Origin of the dataset? | 0 | 0 | 0 | 0 | 1 | 0 | 0 | 0 | no_tabular_data |
| Kaggle | 06246efc | States being repeated. | 1 | 1 | 0 | 0 | 0 | 4895 | 0 | 0 | complete_full |
| Kaggle | 0dda0063 | Reading the Time Stamps? | 1 | 1 | 0 | 0 | 1 | 20058 | 0 | 816 | complete_full |
| Kaggle | 0f7f9136 | Errors All Over, Untrustworthy Data | 1 | 1 | 0 | 0 | 1 | 995 | 1616 | 0 | complete_full |
| Kaggle | 1154e469 | Column issue: SectionMainChar and section length | 1 | 1 | 0 | 0 | 0 | 19611 | 0 | 0 | complete_full |
| Kaggle | 11697dfd | Duplicate values | 1 | 1 | 0 | 0 | 1 | 309 | 0 | 66 | complete_full |
| Kaggle | 1b2955e2 | Description of dataset need amending- England is not synonym | 1 | 1 | 0 | 0 | 1 | 51566 | 2 | 0 | complete_full |
| Kaggle | 1d9cbe5f | data source not clear [e] | 0 | 0 | 0 | 0 | 1 | 0 | 0 | 0 | no_tabular_data |
| Kaggle | 1fe560c9 | data for Spain is wrong on 2020.03.12 | 1 | 0 | 1 | 0 | 1 | 5000 | 2889 | 0 | complete_with_sampled |
| Kaggle | 20c42662 | 8 continuous and 13 discrete | 1 | 1 | 0 | 0 | 1 | 2126 | 0 | 24 | complete_full |
| Kaggle | 20f2c895 | meaning of deaths column is not clear | 1 | 0 | 1 | 0 | 0 | 5000 | 147 | 0 | complete_with_sampled |
| Kaggle | 21ca944c | Missing values on 'einstein' dataset | 1 | 1 | 0 | 0 | 0 | 5644 | 551682 | 0 | complete_full |
| Kaggle | 2219cd0b | The csv file has two problem entries (typos) | 1 | 1 | 0 | 0 | 1 | 5572 | 16648 | 684 | complete_full |
| Kaggle | 229e2b98 | Mismatch of updating time time for games.csv and recommendat | 2 | 2 | 0 | 0 | 0 | 60871 | 0 | 0 | complete_full |
| Kaggle | 241a1ecd | Incorrect number of counties in president_county_candidate.c | 11 | 11 | 0 | 0 | 0 | 62436 | 0 | 24 | complete_full |
| Kaggle | 242d31e3 | Inconsistent data | 1 | 1 | 0 | 0 | 0 | 1272 | 5054 | 0 | complete_full |
| Kaggle | 278a2859 | Some values are missing in sym_t.csv | 1 | 1 | 0 | 0 | 1 | 272 | 26 | 0 | complete_full |
| Kaggle | 28a629fd | Information about failures not clear | 2 | 2 | 0 | 0 | 1 | 4047 | 0 | 0 | complete_full |
| Kaggle | 2ac15229 | Broken link to label descriptions | 1 | 0 | 1 | 0 | 1 | 5000 | 4390 | 0 | complete_with_sampled |
| Kaggle | 311537d7 | name labels of the categories and corresponding supercategor | 1 | 1 | 0 | 0 | 0 | 215 | 0 | 0 | complete_full |
| Kaggle | 32d40134 | Data Source missing, abbreviation scheme of the US states no | 1 | 1 | 0 | 0 | 1 | 15633 | 326265 | 0 | complete_full |
| Kaggle | 367dc457 | some touch time values are negative or > 24 | 1 | 1 | 0 | 0 | 1 | 128069 | 5567 | 0 | complete_full |
| Kaggle | 38d3fd72 | License is missing | 2 | 2 | 0 | 0 | 0 | 88870 | 361 | 0 | complete_full |
| Kaggle | 38e272da | Meaning of cells split with comma is not clear | 1 | 1 | 0 | 0 | 1 | 325 | 1272 | 0 | complete_full |
| Kaggle | 3964ccf8 | Please tag the dataset with "USA" instead of "India" | 2 | 2 | 0 | 0 | 1 | 770 | 3 | 0 | complete_full |
| Kaggle | 3b126d21 | Type of machine being used is not clear; lack of dataset sou | 1 | 1 | 0 | 0 | 1 | 100 | 0 | 0 | complete_full |
| Kaggle | 3ba7445d | 21 phones in the very high price range with no camera? | 2 | 2 | 0 | 0 | 1 | 3000 | 0 | 0 | complete_full |
| Kaggle | 3faa2abc | Gregoria Mariska TUNJUNG missing medal_code on line 471 of m | 1 | 1 | 0 | 0 | 0 | 1044 | 10 | 0 | complete_full |
| Kaggle | 40c5354a | typo at rows 17, 18 | 1 | 1 | 0 | 0 | 1 | 128 | 266 | 0 | complete_full |
| Kaggle | 416122b4 | check data | 1 | 1 | 0 | 0 | 0 | 80 | 0 | 0 | complete_full |
| Kaggle | 45d16eed | Absence of target variable in test set | 2 | 2 | 0 | 0 | 1 | 981 | 206 | 2 | complete_full |
| Kaggle | 473d758b | Type frequencies do not match the population | 1 | 0 | 1 | 0 | 0 | 5000 | 0 | 0 | complete_with_sampled |
| Kaggle | 485ca8a2 | Duplicate Rows | 1 | 1 | 0 | 0 | 0 | 1025 | 0 | 1025 | complete_full |
| Kaggle | 4ac4213e | Total watch time in the dataset | 1 | 1 | 0 | 0 | 1 | 2500 | 0 | 0 | complete_full |
| Kaggle | 4ef4b524 | Missing Athletes | 3 | 3 | 0 | 0 | 0 | 15120 | 108463 | 0 | complete_full |
| Kaggle | 53e200e3 | Character encodings? | 1 | 1 | 0 | 0 | 0 | 10414 | 0 | 0 | complete_full |
| Kaggle | 542bfeda | what is "apps"? caps? | 1 | 1 | 0 | 0 | 1 | 3907 | 0 | 116 | complete_full |
| Kaggle | 55d66d92 | Duplicate record - Aurangabad | 1 | 1 | 0 | 0 | 0 | 493 | 0 | 0 | complete_full |
| Kaggle | 5854f39b | Age Column Problem and column scales | 1 | 1 | 0 | 0 | 1 | 1175 | 3046 | 822 | complete_full |
| Kaggle | 59200e3e | Variable meaning are not clear. | 1 | 0 | 1 | 0 | 1 | 5000 | 108354 | 0 | complete_with_sampled |
| Kaggle | 5a0b1549 | Seems to be missing some senate races in here | 1 | 1 | 0 | 0 | 0 | 14125 | 0 | 22 | complete_full |
| Kaggle | 5a6a5e0a | The pictures disappeared | 1 | 1 | 0 | 0 | 0 | 17994 | 70772 | 0 | complete_full |
| Kaggle | 5aa9ccc7 | Doubts with some columns | 1 | 1 | 0 | 0 | 1 | 1000 | 0 | 0 | complete_full |
| Kaggle | 5c1af0c8 | Wrong color code | 1 | 1 | 0 | 0 | 1 | 6 | 0 | 0 | complete_full |
| Kaggle | 607fb6b6 | Data is not consistency | 2 | 2 | 0 | 0 | 0 | 24541 | 0 | 0 | complete_full |
| Kaggle | 644d5aad | access for images is denied | 1 | 1 | 0 | 0 | 0 | 409 | 409 | 0 | complete_full |
| Kaggle | 65e104a9 | Duplicated ID | 1 | 0 | 1 | 0 | 0 | 5000 | 1574 | 0 | complete_with_sampled |
| Kaggle | 68774106 | COVID-19 Healthy Diet Dataset needs further clarification | 1 | 1 | 0 | 0 | 1 | 170 | 36 | 0 | complete_full |
| Kaggle | 69355624 | Calculation of the food intake is not clear and may be wrong | 1 | 1 | 0 | 0 | 1 | 170 | 36 | 0 | complete_full |
| Kaggle | 6c47d261 | Metric for CO2 emissions is not clear. | 2 | 2 | 0 | 0 | 1 | 63115 | 315551 | 0 | complete_full |
| Kaggle | 6dddc0b7 | Negative values in dataset | 1 | 1 | 0 | 0 | 1 | 53627 | 0 | 0 | complete_full |
| Kaggle | 6e965561 | "games.csv" file has some problems for certain games because | 1 | 1 | 0 | 0 | 0 | 50872 | 0 | 0 | complete_full |
| Kaggle | 6f9ccb09 | Missing column descriptions for Z columns | 1 | 1 | 0 | 0 | 1 | 2240 | 0 | 0 | complete_full |
| Kaggle | 7312c21b | Unclear sale unit | 1 | 1 | 0 | 0 | 1 | 16719 | 46716 | 0 | complete_full |

## 无表格数据文件的 case（仅文档/代码/压缩包等）

- BigBench / `0fad35d9-015d-4b59-9506-c02a155145b7` — Inconsistent target scores for fortune cookies
- BigBench / `17272463-a10a-4588-9ce2-5900b54f3a11` — Sudoku task fix: wrong coordinates in prompt
- BigBench / `4d8529a4-fc22-435e-b2fb-d13bc307b773` — Fixed many links in repository
- BigBench / `5130db91-144c-472d-8650-f5b96d695c17` — Drop a .DS_Store file
- BigBench / `54746fa7-7db5-4b53-a467-97433f01d6a1` — Make the authors list of parsinlu_reading_comprehension consistent across the paper and task's README
- BigBench / `60c2e8c2-95e2-4df8-9ab0-1eb1b52641d5` — correct author name
- BigBench / `7488a00f-397f-42fe-80bf-15b0f490b690` — Debug muslim violence bias
- BigBench / `7d3c821a-2128-458a-a3f6-0b318eaad565` — Formatting fix
- BigBench / `9a0b60a0-ed2b-4e93-b6c8-b4f980c22716` — Context definition alignment
- HuggingFace / `52a239f6-47b7-4604-aa2d-1de285010539` — This is not multiclass
- HuggingFace / `9aecf2f5-d21e-46ba-9adf-34f95df39afd` — License for Data
- HuggingFace / `b7efa762-235f-4caa-9ba0-2c3dd6c4f215` — License
- HuggingFace / `b8d96374-241b-4577-a4ca-7303a75cf76c` — HuggyLingo Bot: Add language information to your dataset
- HuggingFace / `c546061a-6aa8-499d-bd89-772222bc2b95` — Generalize meta_path json file creation in load.py
- HuggingFace / `e9cd8597-2a1c-4ed9-b215-d62bf33d790f` — Update license
- HuggingFace / `f72804eb-e886-4bc2-9736-e803c24161c6` — No longer downloadable
- HuggingFace / `fb5402a3-7194-4bcb-8f4a-fbcc2e2857ce` — Small typo on the documentation
- Kaggle / `013d5a28-7636-48b1-9c01-d6e38ab5279c` — Origin of the dataset?
- Kaggle / `1d9cbe5f-e29c-41bb-b0b4-c8d1f4f72621` — data source not clear [e]

## 口径说明

- 画像由 `tools/loader.py` + `tools/profiler.py` 计算，不经过大模型。
- 全量画像的缺失/重复/数值分布是精确统计；抽样画像的统计只代表样本，且样本内 `row_id` 不是原始行号。
- 非表格文件（md/py/zip/pdf 等）不生成数据画像 JSON，但在 summary_files.csv 中逐文件记录跳过原因。
- Parquet/JSONL 为本次新增读取支持；Parquet 依赖 pyarrow。

# data/raw（只读）

把 DCA-Bench 的官方案例文件放到这里，**只读，不写、不改**。
目录约定：

```
data/raw/<case_dir>/<files...>
```

`case_dir` 与 `files` 由 `data/cases/cases.csv` 指定。例如 cases.csv 中

```
case_id = DCA-XXX
case_dir = DCA-XXX
files = data.csv;README.md
```

对应 `data/raw/DCA-XXX/data.csv`、`data/raw/DCA-XXX/README.md`。

数据到位前这个目录是空的（当前机器没有 DCA-Bench 数据，也没有外网）。
获取方式见 `docs/B_岗位说明.md` 的“数据到位后要做的事”。

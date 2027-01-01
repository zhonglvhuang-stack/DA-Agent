// JSON records use rows in the exported table, regardless of text layout.
export const jsonDataset = (filename: string) => /\.(?:jsonl?|ndjson)$/i.test(filename)
export const lineLabel = (filename: string) => jsonDataset(filename) ? '逻辑行号' : '来源行号'

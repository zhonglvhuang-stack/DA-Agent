"""上传与预览接口。表解析由线程池运行，SSE 不等待文件 IO。"""

from fastapi import APIRouter, Form, HTTPException, Query, Request, Response, UploadFile
from fastapi.routing import APIRoute
from pydantic import BaseModel, Field

from agent.tabular import MAX_BYTES


class DatasetInfo(BaseModel):
    dataset_id: str
    filename: str
    file_type: str
    size_bytes: int
    rows: int
    columns: int
    fields: list[str]
    types: dict[str, str]
    sheets: list[str]
    sheet_index: int | None
    sheet: str | None
    encoding: str | None
    modes: list[str]
    numeric_columns: list[str] = Field(default_factory=list)
    status: str


class Preview(DatasetInfo):
    preview: list[dict[str, str]]
    source_lines: list[int]


class LimitedBody(APIRoute):
    def get_route_handler(self):
        """输入上传路由，输出在 multipart 解析前限制请求大小的处理器。"""
        handler = super().get_route_handler()

        async def limited(request: Request):
            """输入原始请求，输出限制包含表单边界在内总字节数的响应。"""
            if request.method != "POST":
                return await handler(request)
            limit = MAX_BYTES + 65536
            total = 0

            async def receive():
                """输入底层连接，输出已计数的请求块，兼容没有 Content-Length 的请求。"""
                nonlocal total
                event = await request.receive()
                total += len(event.get("body", b""))
                if total > limit:
                    raise HTTPException(413, "上传请求超过限制，单个文件最多 10 MiB")
                return event

            length = request.headers.get("content-length", "")
            if length.isdigit() and int(length) > limit:
                raise HTTPException(413, "上传请求超过限制，单个文件最多 10 MiB")
            return await handler(Request(request.scope, receive))

        return limited


def dataset_router(datasets):
    """输入数据集仓库，输出文件上传与预览路由。"""
    router = APIRouter(prefix="/api/datasets", tags=["数据集"], route_class=LimitedBody)

    @router.post(
        "/upload",
        status_code=201,
        summary="上传 CSV、TSV、XLSX、XLS、JSON、JSONL 或 NDJSON，Excel 工作表从 0 开始",
        description="JSON 使用 UTF-8，支持记录数组、单个记录对象、包装对象、等长列数组或每行一个对象。JSON 不传 sheet_index，逻辑行号与导出表一致，首条记录为第 2 行。",
    )
    def upload(
        file: UploadFile, sheet_index: int | None = Form(None, ge=0)
    ) -> DatasetInfo:
        """输入单个 multipart 文件和工作表编号，输出数据集编号与结构。"""
        return datasets.upload(
            file.filename, file.file.read(MAX_BYTES + 1), sheet_index
        )

    @router.get("/{dataset_id}/preview", summary="预览数据，可指定工作表和预览行数")
    def preview(
        dataset_id: str,
        response: Response,
        sheet_index: int | None = Query(None, ge=0),
        limit: int = Query(20, ge=1, le=100),
    ) -> Preview:
        """输入编号、选表和行数，输出字段类型、样例和源行号。"""
        table, info = datasets.read(dataset_id, sheet_index)
        sample = table.records[:limit]
        response.headers["Cache-Control"] = "no-store"
        return dict(
            **info,
            preview=[dict(zip(table.fields, row)) for _, row in sample],
            source_lines=[line for line, _ in sample],
        )

    return router

"""启动时加载三套系统提示词，同一进程内的任务使用相同版本。"""

from pathlib import Path


def _read(path: Path) -> str:
    """输入提示词文件路径，输出去除首尾空白的正文，内容无效时拒绝启动。"""
    try:
        content = path.read_text(encoding="utf-8-sig").strip()
    except (OSError, UnicodeError) as exc:
        raise RuntimeError(
            f"无法读取系统提示词 {path.name}，请检查文件及 UTF-8 编码"
        ) from exc
    if not content:
        raise RuntimeError(f"系统提示词 {path.name} 不能为空")
    return content


_DIR = Path(__file__).resolve().parent
ANALYZE = _read(_DIR / "analysis.md")
PLANNER = _read(_DIR / "planner.md")
EXPLAIN = _read(_DIR / "explanation.md")

# 三个阶段都只在格式校验失败后的重试请求中追加此句。
RETRY_SUFFIX = "上一次格式有误，请严格按指定字段仅返回合法 JSON。"

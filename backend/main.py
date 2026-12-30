"""在 PyCharm 右键运行或调试 main.py，打开 http://127.0.0.1:8001/docs。"""

import os
from ipaddress import IPv4Network
from pathlib import Path
from urllib.parse import urlsplit

from dotenv import load_dotenv

from agent.mysql_store import MySQLStore
from agent.ports import Modules
from agent.report import render_report
from api.routes import create_app
from experiments.movie import movie_cases
from tools.anomaly.report import detect_for_a, prepare_anomaly
from tools.completion import prepare_completion, run_completion
from tools.loader import list_cases, load_dataset
from tools.profiler import profile_dataframe
from tools.rule_checks import run_rule_checks
from tools.verifier import verify_result

ROOT = (
    Path(__file__).resolve().parent
)  # backend 所在目录，从其他目录启动时也能定位配置文件。
load_dotenv(ROOT / ".env")


def lan_settings():
    """输入：环境变量中的联调电脑 IPv4 或网段和 Vue 页面地址。输出：两组白名单。"""
    clients = [
        str(IPv4Network(ip.strip()))
        for ip in os.getenv("LAN_CLIENT_IPS", "").split(",")
        if ip.strip()
    ]
    origins = []
    for value in os.getenv("LAN_CORS_ORIGINS", "").split(","):
        origin = value.strip().rstrip("/")
        if not origin:
            continue
        url = urlsplit(origin)
        if (
            url.scheme not in ("http", "https")
            or not url.hostname
            or url.username is not None
            or url.path
            or url.query
            or url.fragment
            or "*" in origin
            or url.port == 0
        ):
            raise ValueError(
                "LAN_CORS_ORIGINS 只填写页面来源，例如 http://10.158.12.34:5173"
            )
        origins.append(origin)
    return clients, origins


# 不填联调电脑 IP 时保持本机模式。前端页面来源与访问者的 IP 可能不同。
clients, origins = lan_settings()
# 生产任务直接使用 B 读取、画像和规则，C 补全，D 检测和验证。
TEAM = Modules(
    list_cases=list_cases,
    load_dataset=load_dataset,
    profile_dataframe=profile_dataframe,
    run_rule_checks=run_rule_checks,
    prepare_completion=prepare_completion,
    run_completion=run_completion,
    prepare_anomaly=prepare_anomaly,
    run_anomaly=detect_for_a,
    verify_result=verify_result,
    render_report=render_report,
    source="integrated",
    integrated=True,
)
app = create_app(
    MySQLStore(),
    TEAM,
    replay_id=os.getenv("REPLAY_TASK", "").strip(),
    origins=origins,
    lan_clients=clients,
    additional_cases=movie_cases(),
    live_text=os.getenv("STREAM_EXPLANATION", "true").lower() == "true",
)


if __name__ == "__main__":
    # 仅在直接运行本文件时启动，其他模块导入 app 时不会重复启动服务。
    import uvicorn

    # 直接使用上面创建的 app，关闭自动重载，让 PyCharm 在当前进程里命中断点。
    host = os.getenv("SERVER_HOST", "").strip() or "127.0.0.1"
    # 直连联调时只信任 TCP 对端，不接受客户端提交的转发地址。
    uvicorn.run(app, host=host, port=8001, reload=False, workers=1, proxy_headers=False)

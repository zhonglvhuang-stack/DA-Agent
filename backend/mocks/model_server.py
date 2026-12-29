"""仅供本地联调的 Chat Completions 协议替身，不访问外网。"""

import json
import threading
import time
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer


@contextmanager
def fake_models(expected_key=None):
    """输入：可选测试密钥。输出：临时回环服务地址与请求记录，退出上下文后关闭服务。"""
    calls = []

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, format, *args):
            """输入：HTTP 框架日志。输出：无，不打印请求明细。"""

        def do_POST(self):
            """输入：兼容协议请求。输出：按模型名构造的成功、异常或超时响应。"""
            if self.path != "/v1/chat/completions":
                self.send_error(404)
                return
            if (
                expected_key is not None
                and self.headers.get("Authorization") != f"Bearer {expected_key}"
            ):
                # 读完请求体再关闭，避免 Windows 因未读数据重置连接。
                self.rfile.read(int(self.headers.get("Content-Length", "0")))
                self.send_error(401)
                return
            body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            name = body["model"]
            probe = len(body["messages"]) == 1
            prompt = (
                {"target": "probe", "task": {"params": {}}}
                if probe
                else json.loads(body["messages"][-1]["content"])
            )
            calls.append(body)
            stage = prompt.get("stage")
            tool = prompt.get("target")
            params = prompt.get("task", {}).get("params")
            if not stage and name == "timeout":
                time.sleep(1.2)
            if not stage and name == "refuse":
                self.send_error(503)
                return
            if name == "unknown":
                tool = "delete_file"
            if name == "wrong":
                params = {"missing_rate": 0.8, "seed": 42}
            if name == "review":
                tool, params = "review", {}
            if (
                not stage
                and not probe
                and name == "precheck"
                and not prompt["verified_tools"]
            ):
                tool, params = "run_rule_checks", {}
            text = json.dumps(
                {
                    "tool": tool,
                    "params": params,
                    "reason": f"{name} 根据当前模式建议 {tool}",
                },
                ensure_ascii=False,
            )
            if name == "invalid" or (
                name == "retry" and "上一次" not in body["messages"][0]["content"]
            ):
                text = "{bad"
            if stage == "analyzing":
                text = json.dumps(
                    {
                        "candidate_issues": [
                            {
                                "evidence_id": "E999" if name == "invent" else key,
                                "hypothesis": {
                                    "missing": f"{fact.get('field')} 字段缺失可能影响统计完整性。",
                                    "duplicate": "重复记录可能使汇总结果偏高。",
                                    "iqr_outlier": f"{fact.get('field')} 字段可能存在离群观测。",
                                }.get(fact["issue"], "规则提示的问题可能影响分析。"),
                                "suggestion": {
                                    "missing": "核对空值含义和采集情况。",
                                    "duplicate": "核对业务主键，确认是否属于重复采集。",
                                    "iqr_outlier": "对照字段单位和原始记录核查极端值。",
                                }.get(fact["issue"], "核对该项原始记录。"),
                            }
                            for key, fact in list(prompt["evidence"].items())[:20]
                        ]
                    }
                )
                if name == "bad_analysis":
                    text = "{}"
                if name == "precheck" and set(prompt["profile"]["fields"]) == {
                    "price",
                    "qty",
                    "amount",
                }:
                    text = json.dumps(
                        {
                            **json.loads(text),
                            "relationships": [
                                {
                                    "type": "product",
                                    "target": "amount",
                                    "features": ["price", "qty"],
                                }
                            ],
                        }
                    )
            elif stage == "explaining":
                text = (
                    "{}"
                    if name == "bad_explanation"
                    else json.dumps(
                        {
                            "interpretation": {
                                "diagnose": "规则命中提示需要复核，尚未修复原始数据。",
                                "completion": "本次只检查了预测矩阵形状，未评估补全误差。",
                                "anomaly": "可疑标签用于筛查，不能直接认定为录入错误。",
                            }[prompt["verified_result"]["mode"]],
                            "recommendation": "请结合原始记录复核。",
                        }
                    )
                )
            response = {
                "id": "mock-response",
                "object": "chat.completion",
                "created": 1,
                "model": name,
                "choices": [
                    {
                        "index": 0,
                        "finish_reason": "stop",
                        "message": {"role": "assistant", "content": text},
                    }
                ],
            }
            data = json.dumps(response).encode()
            try:
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)
            except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError):
                pass  # 超时场景下客户端已主动断开。

    with ThreadingHTTPServer(("127.0.0.1", 0), Handler) as server:
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            yield f"http://127.0.0.1:{server.server_port}/v1", calls
        finally:
            server.shutdown()
            thread.join()

from openai import OpenAI
from pipeline.evaluator.abstract_evaluator import Evaluator
from const import COST_DICT
import os
import re
import time
from typing import Literal


class OpenAIEvaluator(Evaluator):
    def __init__(self, api_key, model_id: Literal["gpt-4-turbo-2024-04-09", "gpt-4-0125-preview", "gpt-3.5-turbo"] = "gpt-4-0125-preview"):
        self.api_key = api_key
        self.temperature = 0  # default temperature is 1
        # 本地补丁(B)：官方 `OpenAI()` 只读环境变量；这里显式传 key/base_url，
        # 允许把官方 Evaluator 指向 DeepSeek 的 OpenAI 兼容 API（judge 模型记录在结果里）。
        self.model = model_id
        self.request_timeout = float(os.environ.get("EVAL_REQUEST_TIMEOUT", "480"))
        self.max_retries = int(os.environ.get("EVAL_MAX_RETRIES", "0"))
        self.default_max_tokens = int(os.environ.get("EVAL_MAX_TOKENS", "16384"))
        base_url = os.environ.get("OPENAI_BASE_URL") or None
        self.api = OpenAI(api_key=api_key, base_url=base_url,
                          timeout=self.request_timeout, max_retries=self.max_retries)
        # 本地补丁(B)：记录每次 judge 调用的 usage/finish_reason，便于核算 token；
        # 官方原版把 response 覆写成字符串后访问 response.usage 必报错，cost 恒 0。
        self.usage_log = []

    def _generate_response(self, system_msg, user_msg):
        input_message = [
            {"role": "system", "content": system_msg},
            {"role": "user", "content": user_msg},
        ]
        max_tokens = self.default_max_tokens
        last_err = None
        for attempt in range(1, 4):
            try:
                kwargs = {"model": self.model, "messages": input_message}
                if "o1" in self.model or "o3" in self.model:
                    kwargs["reasoning_effort"] = "medium"
                else:
                    kwargs["temperature"] = self.temperature
                if max_tokens:
                    kwargs["max_tokens"] = max_tokens
                response = self.api.chat.completions.create(**kwargs)
                choice = response.choices[-1]
                text = choice.message.content
                usage = getattr(response, "usage", None)
                record = {
                    "attempt": attempt,
                    "model": self.model,
                    "finish_reason": getattr(choice, "finish_reason", None),
                    "max_tokens": max_tokens,
                    "timestamp": time.strftime("%Y-%m-%d %H:%M:%S"),
                }
                if usage is not None:
                    record.update({
                        "prompt_tokens": getattr(usage, "prompt_tokens", None),
                        "completion_tokens": getattr(usage, "completion_tokens", None),
                        "total_tokens": getattr(usage, "total_tokens", None),
                    })
                    details = getattr(usage, "completion_tokens_details", None)
                    if details is not None:
                        record["reasoning_tokens"] = getattr(details, "reasoning_tokens", None)
                    pdetails = getattr(usage, "prompt_tokens_details", None)
                    if pdetails is not None:
                        record["cached_tokens"] = getattr(pdetails, "cached_tokens", None)
                self.usage_log.append(record)

                if text is None or not str(text).strip():
                    finish = getattr(choice, "finish_reason", None)
                    print(f"[eval-retry] empty judge output finish_reason={finish!r} max_tokens={max_tokens}", flush=True)
                    if finish == "length" and attempt < 3 and max_tokens:
                        new_budget = min(max_tokens * 2, 65536)
                        if new_budget > max_tokens:
                            print(f"[eval-retry] raising judge max_tokens {max_tokens}->{new_budget}", flush=True)
                            max_tokens = new_budget
                    raise ValueError(f"empty judge output (finish_reason={finish!r})")

                cost = 0.0
                try:
                    if usage is not None and self.model in COST_DICT:
                        c = COST_DICT[self.model]
                        completion_cost = (getattr(usage, "completion_tokens", 0) or 0) * c.get("output", 0) / 1000
                        prompt_cost = (getattr(usage, "prompt_tokens", 0) or 0) * c.get("input", 0) / 1000
                        cost = completion_cost + prompt_cost
                except Exception as e:  # noqa: BLE001
                    print(f"cost calc skipped: {e}", flush=True)
                return text, cost
            except Exception as e:  # noqa: BLE001
                last_err = e
                print(f"[eval-retry] judge call failed attempt {attempt}/3: "
                      f"{type(e).__name__}: {str(e)[:200]}", flush=True)
                if attempt < 3:
                    time.sleep(5 * attempt)
        raise last_err

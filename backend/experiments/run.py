"""命令行分阶段运行，避免重评时重复调用诊断模型。"""

import argparse
import asyncio
import json
from pathlib import Path

from dotenv import load_dotenv

from agent.model_configs import ModelConfigs
from agent.mysql_store import MySQLStore
from experiments.bridge import BACKEND_ROOT, diagnose, load_case


def main():
    """输入命令行参数，输出诊断或评审文件。"""
    parser = argparse.ArgumentParser()
    parser.add_argument("stage", choices=["diagnose", "evaluate"])
    parser.add_argument("out", type=Path)
    parser.add_argument("--platform", default="FiveThirtyEight")
    parser.add_argument("--case-id", default="593fdcd3-3130-4570-9041-d161001bc465")
    parser.add_argument("--level", type=int, default=2)
    parser.add_argument("--model-id", default="deepseek-flash")
    parser.add_argument("--baseline", type=Path)
    args = parser.parse_args()
    load_dotenv(BACKEND_ROOT / ".env")
    provider = ModelConfigs(MySQLStore()).resolve(args.model_id)
    if args.stage == "diagnose":
        case = load_case(args.platform, args.case_id, args.level)
        asyncio.run(diagnose(case, provider, args.out))
    else:
        from experiments.judge import evaluate

        print(
            json.dumps(evaluate(args.out, provider, args.baseline), ensure_ascii=False)
        )


if __name__ == "__main__":
    main()

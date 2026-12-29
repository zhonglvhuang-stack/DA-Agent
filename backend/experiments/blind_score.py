"""隔离式评测。先封存两份回答，再允许官方管理器加载参考答案。"""

from datetime import datetime
from hashlib import sha256
from pathlib import Path

from dotenv import load_dotenv

from agent.model_configs import ModelConfigs
from agent.mysql_store import MySQLStore
from experiments.bridge import BACKEND_ROOT, save
from experiments.judge import evaluate, read


def seal(folder, agent):
    """输入实验目录和待封存的智能体答卷目录，输出比对过的冻结清单。"""
    for item in read(folder / "frozen.json"):
        if sha256(Path(item["Path"]).read_bytes()).hexdigest().upper() != item["Hash"]:
            raise ValueError("检测代码有变动")
    base = folder / "base"
    if {i["name"]: i["sha256"] for i in read(base / "files.json")} != read(
        agent / "files.json"
    ):
        raise ValueError("数据不同")
    if read(base / "1-response.json")["content"] != (base / "output.txt").read_text(
        "utf8"
    ):
        raise ValueError("基线答卷不匹配")
    files = [
        p / name
        for p in [base, agent]
        for name in ["output.txt", "question.txt", "files.json", "run.json"]
    ]
    hashes = {
        str(p.relative_to(folder)): sha256(p.read_bytes()).hexdigest() for p in files
    }
    lock = folder / "sealed.json"
    if lock.exists():
        if read(lock)["sha256"] != hashes:
            raise ValueError("答卷已改变")
    else:
        save(lock, {"time": datetime.now().astimezone().isoformat(), "sha256": hashes})


def main():
    """输入项目配置，输出同一评审协议下的两份判定。"""
    folder = BACKEND_ROOT / "outputs/blind"
    base = folder / "base"
    agent = folder / "ours"
    seal(folder, agent)
    load_dotenv(BACKEND_ROOT / ".env")
    provider = ModelConfigs(MySQLStore()).resolve("deepseek-flash")
    for dest in (base, agent):
        seal(folder, agent)
        if not (dest / "result.json").exists():
            evaluate(
                dest, provider, None if dest == base else base, curator=dest == base
            )


if __name__ == "__main__":
    main()

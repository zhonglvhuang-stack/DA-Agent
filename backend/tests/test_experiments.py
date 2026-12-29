"""实验接口测试，无需模型和网络。"""

import asyncio
import json
from uuid import uuid4

import pytest

from agent.store import FileStore
from agent.workflow import run_task
from contracts import Task
from experiments.bridge import PLAYS, SONGS, export_answer, load_case, song_modules
from experiments.judge import compare_inputs


def test_diagnose_bridge(tmp_path):
    """输入 CR 明细和末尾重复项，输出完整工作流的三字段答卷。"""
    uid = str(uuid4())
    root = tmp_path / "benchmark/platforms/Example"
    files = root / "files" / uid
    files.mkdir(parents=True)
    prompts = root / "input" / uid
    prompts.mkdir(parents=True)
    (prompts / "input_with_hint_2.txt").write_text("<hint>{Find duplicates}</hint>")
    (files / SONGS).write_text(
        "Song Clean,ARTIST CLEAN,PlayCount\nFire,A,1\nFire,B,2\nThe FIRE,A,1\n"
    )
    (files / PLAYS).write_bytes(
        b"Song Clean,ARTIST CLEAN,UNIQUE_ID\rFire,A,1\rThe Fire,A,2\r"
    )
    case = load_case("Example", uid, 2, tmp_path)
    assert case.hint == "Find duplicates"
    team = song_modules(case)
    task = Task(case_id=uid, mode="diagnose", goal=case.hint)
    store = FileStore(tmp_path)
    state = store.new_task(task, team.source, "local")
    asyncio.run(run_task(store, state, task, team, None))
    done = store.read_record(state["task_id"])
    assert store.read_report(state["task_id"], "md").splitlines()[0] == "# 歌曲诊断"
    assert done["profile"]["plays"] == 2
    answer = export_answer(done, tmp_path / "out.txt")
    assert len(answer) == 1
    assert set(answer[0]) == {"issue", "description", "evidence"}
    assert answer[0]["evidence"] == "Fire,A,1\nThe FIRE,A,1"
    assert "2 distinct" in answer[0]["description"]
    done["executions"][0]["verification"]["passed"] = False
    with pytest.raises(ValueError):
        export_answer(done)
    with pytest.raises(ValueError):
        load_case("../Example", uid, 2, tmp_path)


def test_same_judge(tmp_path):
    """输入两份实验答卷，输出保持其余消息不变的评审请求，拒绝不一致提示。"""
    base = tmp_path / "base"
    base.mkdir()
    for folder in [base, tmp_path]:
        (folder / "question.txt").write_text("query")
    (base / "result.json").write_text('{"case_id":"abc","hint":2,"model":"x"}')
    (base / "files.json").write_text("[]")
    (tmp_path / "files.json").write_text("{}")
    (base / "output.txt").write_text("old")
    (tmp_path / "output.txt").write_text("new")
    (base / "2-request.json").write_text('{"messages":[{},{"content":"issue / old"}]}')
    run = json.loads((base / "result.json").read_text())
    assert (
        compare_inputs(tmp_path, base, run)["messages"][1]["content"] == "issue / new"
    )
    (tmp_path / "question.txt").write_text("changed")
    with pytest.raises(ValueError):
        compare_inputs(tmp_path, base, run)


def test_generic_pair_check(tmp_path):
    """输入未见过的双列样例，输出计数和原文校验，拒绝受篡改证据。"""
    from experiments.bridge import Case
    from experiments.pairs import pair_modules

    path = tmp_path / "example.csv"
    path.write_bytes(b"enabled,region\r1,X\r0,\r1,X\r")
    case = Case(
        "Sample", str(uuid4()), 2, "check 'enabled' and 'region'", {path.name: path}, ""
    )
    team = pair_modules(case)
    report = team.render_report({"task_id": "test", "message": "待复核", "status": "needs_review"})
    assert report["md"].splitlines()[0] == "# 双列一致性诊断报告"
    rows, meta = team.load_dataset(case.case_id)
    profile = team.profile_dataframe(rows, meta)
    issues = team.run_rule_checks(rows, profile)
    assert '"count": 2' in issues[0]["description"]
    assert "L3: 0," in issues[0]["evidence"]
    assert team.verify_result({"rows": rows}, {"issues": issues}, {})["passed"]
    issues[0]["evidence"] = "fabricated"
    assert not team.verify_result({"rows": rows}, {"issues": issues}, {})["passed"]

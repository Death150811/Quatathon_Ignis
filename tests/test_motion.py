"""Анимации показывают настоящие данные демо-файла, а не придуманные цифры."""

import json
import re

from trace_lite.cases import build_cases
from trace_lite.context import minutes
from trace_lite.tracing import trace_money
from trace_lite.tape import tape_data

from ui.motion import HERE, STORY


def test_story_repeats_the_real_chain(real):
    case = next(c for c in build_cases(real) if list(c.accounts) == STORY["accounts"])
    table = real.transactions.set_index("transaction_id").loc[list(case.tids)]
    assert [t["amount"] for t in STORY["transfers"]] == list(table["amount"])
    assert [t["clock"] for t in STORY["transfers"]] == [f"{t:%H:%M}" for t in table["timestamp"]]
    gaps = table["timestamp"].diff().iloc[1:]
    assert [t["pause"] for t in STORY["transfers"]] == [None, *(minutes(g) for g in gaps)]
    assert STORY["score"] == case.score

    texts = " ".join(c["text"] for c in STORY["captions"]).replace("\u202f", " ")
    accounts = set(real.transactions["sender_account"]) | set(real.transactions["receiver_account"])
    assert f"{len(real.transactions)} переводов между {len(accounts)} счетами" in texts
    assert f"за {minutes(case.end - case.start)} минуты" in texts
    # Числа в причинах — те же, что показывает карточка дела.
    shown = [re.findall(r"\d+", r.replace("ACC", "")) for r in STORY["reasons"]]
    for numbers, reason in zip(shown, case.why):
        assert numbers == re.findall(r"\d+", reason.split(":")[0])


def test_tape_data_is_json_and_knows_the_pauses(real):
    case = next(c for c in build_cases(real) if c.kind == "chain")
    flows = [f for f in trace_money(real, case.tids).flows if f.tid in case.tids]
    data = tape_data(real, flows, case.title, case.summary,
                     {"tid": case.tids[1], "text": "сигнал"})
    assert json.loads(json.dumps(data)) == data
    assert data["alarm"]["index"] == 1
    assert data["flows"][0]["pause"] is None and data["flows"][1]["pause"] > 0
    assert set(data["accounts"]) == set(case.accounts)


def test_scripts_need_no_internet():
    for script in HERE.glob("*.js"):
        text = script.read_text(encoding="utf-8")
        assert "import " not in text and "fetch(" not in text
        assert re.findall(r"https?://[^\"]+", text) == ["http://www.w3.org/2000/svg"]


def test_entry_points_are_shared_with_the_site():
    """Сайт берёт те же файлы: имена и параметры менять нельзя."""
    for name, call in (("tape", "createTape"), ("story", "createStory")):
        text = (HERE / f"{name}.js").read_text(encoding="utf-8")
        assert f"export function {call}(root, data, options = {{}})" in text

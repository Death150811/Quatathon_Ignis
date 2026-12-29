"""Очередь по решениям аналитика: меняется только порядок, обе версии считают одинаково."""

import json
import re
import shutil
import subprocess
from dataclasses import asdict

import pytest
from conftest import ROOT

from trace_lite.cases import build_cases
from trace_lite.command import reply
from trace_lite.learning import TRAIT_KINDS, TRAIT_RULES, advice_text, agreement, hint, queue

SITE = ROOT / "site"
DECISIONS = [{}, {1: True}, {21: False}, {1: True, 4: True, 21: False, 14: False},
             {2: False, 3: False, 8: True, 22: True, 16: False, 11: True, 25: True}]


def test_without_decisions_the_order_is_by_score(real):
    assert [c.number for c, _ in queue(real, {})] == [c.number for c in build_cases(real)]


def test_decisions_move_similar_cases_only_in_the_queue(real):
    before = real.results().copy()
    chains = [c.number for c in build_cases(real) if c.kind == "chain"]
    order = [c.number for c, _ in queue(real, {chains[0]: False, chains[1]: False})]
    rest = [n for n in chains if n in order]
    assert min(map(order.index, rest)) > 5  # похожие на обычные ушли вниз
    single = [c.number for c in build_cases(real) if c.kind == "single"]
    raised = [c.number for c, _ in queue(real, {n: True for n in single[:3]})]
    assert min(raised.index(n) for n in single[3:]) < 10 < len(raised) - 6  # были последними
    assert real.results().equals(before)


def test_hint_names_the_closest_case_and_shared_reasons(real):
    case = build_cases(real)[2]
    found = hint(real, case, {2: True, 21: False, case.number: False})
    assert (found.like, found.confirmed) == (2, True)
    assert found.text.startswith("Похоже на дело 2, где подозрение подтвердилось. Общее: «")
    assert hint(real, build_cases(real)[0], {21: False}).text == ""


def test_city_age_and_channel_are_not_used():
    assert not {"impossible_travel", "young_account"} & set(TRAIT_RULES)
    assert "travel" not in TRAIT_KINDS


def test_hint_is_checked_before_the_answer_is_known(real):
    assert agreement(real, {2: True}) == (0, 0)  # до первого решения сравнивать не с чем
    assert agreement(real, {2: True, 3: True, 4: False}) == (1, 2)


def test_everything_is_solved(real):
    everything = {c.number: True for c in build_cases(real)}
    assert advice_text(real, everything) == ("Все дела этого файла разобраны.", [])


@pytest.mark.skipif(not shutil.which("node"), reason="нужен Node.js")
def test_site_gives_the_same_order(real, tmp_path):
    script = tmp_path / "queue.cjs"
    script.write_text(
        "const fs=require('fs'),[,,site,list]=process.argv,read=n=>JSON.parse(fs.readFileSync("
        "site+'/'+n,'utf8'));require(site+'/learning.js');require(site+'/command.js');"
        "const L=TraceLearning,d=read('demo.json'),f=TraceCommand.prepare(d,read('content.json'));"
        "console.log(JSON.stringify(JSON.parse(list).map(x=>{const m=new Map(x);return {"
        "queue:L.queue(d,m).map(([c,h])=>[c.number,h]),agreement:L.agreement(d,m),"
        "advice:L.advice(d,m),next:TraceCommand.reply(f,'Какое дело открыть дальше?',m),"
        "start:TraceCommand.reply(f,'с чего начать',m)}})))", encoding="utf-8")
    pairs = [[[n, v] for n, v in x.items()] for x in DECISIONS]
    found = subprocess.run(["node", script, SITE, json.dumps(pairs)], capture_output=True,
                           encoding="utf-8", check=True).stdout
    for decided, site in zip(DECISIONS, json.loads(found), strict=True):
        own = queue(real, decided)
        assert [n for n, _ in site["queue"]] == [c.number for c, _ in own]
        for (_, there), (_, here) in zip(site["queue"], own, strict=True):
            assert there["chance"] == pytest.approx(here.chance, abs=1e-9)
            assert (there["like"], there["confirmed"], there["text"]) == (
                here.like, here.confirmed, here.text)
        assert tuple(site["agreement"]) == agreement(real, decided)
        assert tuple(site["advice"]) == advice_text(real, decided)
        assert site["next"] == asdict(reply(real, "Какое дело открыть дальше?", decided))
        assert site["start"] == asdict(reply(real, "с чего начать", decided))


def test_report_shows_that_learning_helps():
    text = (ROOT / "docs" / "learning.md").read_text(encoding="utf-8")
    rows = [[float(x.replace(",", ".")) for x in re.findall(r"\d+,\d", line)]
            for line in text.splitlines() if line.startswith("| ") and "," in line][-3:]
    usual, taught, careless = (row[:3] for row in rows)
    assert all(b < a for a, b in zip(usual, taught, strict=True))
    assert all(b < a for a, b in zip(usual, careless, strict=True))

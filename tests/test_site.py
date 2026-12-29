"""Браузерная версия считает тем же кодом и показывает то же, что приложение и results.csv."""

import csv
import json
import re
import sys
import zipfile
from dataclasses import asdict

import pytest
from conftest import ROOT

from trace_lite import forecast
from trace_lite.assistant import QUESTIONS, answer
from trace_lite.cases import build_cases
from trace_lite.cleared import cleared
from trace_lite.early import alarm_text, first_alarm
from trace_lite.notes import account_checks, account_excuses
from trace_lite.summary import file_facts
from trace_lite.tape import tape_data
from trace_lite.tracing import trace_money

SITE = ROOT / "site"
sys.path[:0] = [str(ROOT / "scripts"), str(SITE / "python")]

import bridge  # noqa: E402
import build_site  # noqa: E402

REBUILD = "устарел: запустите python scripts/build_site.py"


def read(name):
    return json.loads((SITE / name).read_text(encoding="utf-8"))


@pytest.fixture(scope="module")
def demo():
    return read("demo.json")


def test_demo_scores_match_results(demo):
    with open(ROOT / "results.csv", encoding="utf-8") as file:
        results = {r["transaction_id"]: int(r["risk_score"]) for r in csv.DictReader(file)}
    assert {t["transaction_id"]: t["risk_score"] for t in demo["tx"]} == results


def test_every_csv_column_reaches_the_page(demo, real, real_loaded):
    columns = ["transaction_id", "sender_account", "receiver_account", "amount", "channel",
               "city", "sender_account_age_days"]
    shown = {t["transaction_id"]: t for t in demo["tx"]}
    for row in real_loaded.df.to_dict("records"):
        tx = shown[row["transaction_id"]]
        assert [tx[c] for c in columns] == [row[c] for c in columns]
        assert tx["timestamp"][:19] == row["timestamp"].isoformat()[:19]
    facts = file_facts(real)
    assert demo["facts"]["total"] == facts["total"]
    assert demo["facts"]["median"] == facts["median"]


def test_cases_match_engine(demo, real):
    fields = ("number", "kind", "title", "summary", "amount", "score", "check", "innocent",
              "start_account")
    cases = build_cases(real)
    assert [[c[f] for f in fields] for c in demo["cases"]] == [
        [getattr(c, f) for f in fields] for c in cases]
    assert [c["tids"] for c in demo["cases"]] == [list(c.tids) for c in cases]
    assert [c["why"] for c in demo["cases"]] == [list(c.why) for c in cases]


def test_money_and_first_alarm_match_engine(real, real_loaded):
    pages, alarms = read("demo/case.json"), read("demo/alarm.json")
    for case in build_cases(real):
        page, trace = pages[str(case.number)], trace_money(real, case.tids)
        assert {h["account"]: h["amount"] for h in page["holders"]} == trace.holders
        assert page["start"] == trace.start
        own = [f for f in trace.flows if f.tid in set(case.tids)]
        assert page["tape"] == tape_data(real, own, case.title, page["tape"]["summary"])
        found = alarms[str(case.number)]
        if case.number <= 3:  # проигрывание файла занимает около секунды на дело
            expected = first_alarm(real_loaded.df, case.tids)
            assert (found["tid"], found["score"], found["text"]) == (
                expected.tid, expected.score, alarm_text(expected, case))


def test_answers_match_engine(real):
    answers, advice = read("demo/answers.json"), read("demo/advice.json")
    accounts = list(real.accounts["account"])
    assert list(answers) == list(advice) == accounts
    for account in accounts[:12] + accounts[-3:]:
        assert answers[account] == {q: answer(real, account, q) for q in QUESTIONS}
        assert advice[account] == {"checks": account_checks(real, account),
                                   "excuses": account_excuses(real, account)}


def test_forecast_matches_engine(real, real_loaded):
    assert read("demo/forecast.json")[""] == json.loads(bridge.to_json(forecast.overview(real)))
    pages, found = read("demo/case.json"), read("demo/arrival.json")
    for case in build_cases(real)[:3]:
        move = forecast.next_move(real, case)
        assert pages[str(case.number)]["forecast"] == json.loads(bridge.to_json(asdict(move)))
        signal = first_alarm(real_loaded.df, case.tids).time
        assert found[str(case.number)] == json.loads(bridge.to_json(
            [asdict(a) for a in forecast.arrivals(real, case, signal)]))


def test_cleared_groups_match_engine(demo, real):
    assert [(g["title"], g["found"], g["why"], sorted(g["tids"])) for g in demo["cleared"]] == [
        (g.title, g.found, g.why, sorted(g.operations["transaction_id"]))
        for g in cleared(real)]


def test_engine_archive_is_up_to_date():
    # Файлы NetworkX не сравниваем: её версия зависит от Python, на котором собирали сайт.
    expected = {name: path for path, name in build_site.engine_files()
                if not name.startswith("networkx/")}
    assert {"trace_lite/assistant.py", "trace_lite/tape.py", "bridge.py"} <= set(expected)
    with zipfile.ZipFile(SITE / "engine.zip") as archive:
        names = set(archive.namelist())
        assert {"networkx/__init__.py", "networkx/LICENSE.txt"} <= names
        assert {n for n in names if not n.startswith("networkx/")} == set(expected)
        for name, path in expected.items():
            assert archive.read(name) == path.read_bytes(), f"{name} {REBUILD}"


def test_shared_parts_are_up_to_date():
    for name, path in build_site.shared_files().items():
        assert (SITE / name).read_bytes() == path.read_bytes(), f"{name} {REBUILD}"
    assert read("content.json") == json.loads(bridge.to_json(build_site.content())), REBUILD
    for name in build_site.SAMPLES:
        assert (SITE / name).read_bytes() == (ROOT / "data" / name).read_bytes()


def test_bad_file_keeps_the_open_one():
    good = (SITE / "test_transactions.csv").read_bytes()
    assert "error" not in json.loads(bridge.calculate(good))
    kept = bridge.opened
    assert "не хватает колонок" in json.loads(bridge.calculate(b"a,b\n1,2\n"))["error"]
    assert bridge.opened is kept
    assert json.loads(bridge.ask("case", 1))["holders"]


def test_labels_and_wallets():
    sample = (ROOT / "data" / "labelled_demo_synthetic.csv").read_bytes()
    quality = json.loads(bridge.calculate(sample))["quality"]
    assert quality["column"] and 0 < quality["precision"] <= 1 and 0 < quality["recall"] <= 1
    assert read("demo.json")["quality"] is None  # у организаторов разметки нет
    wallets = json.loads(bridge.ask("crypto", b"timestamp,amount\n"))
    assert "error" in wallets


def test_every_linked_file_exists():
    page = (SITE / "index.html").read_text(encoding="utf-8")
    links = re.findall(r'(?:src|href)="([^"#?]+)', page)
    assert "app.js" in links and all((SITE / link).is_file() for link in links)
    for kind in bridge.QUERIES:
        assert (SITE / "demo" / f"{kind}.json").is_file()
    schemes = read("content.json")["schemes"]
    assert "gathering" in schemes and all(s.startswith("<svg") for s in schemes.values())


def test_people_are_not_called_suspects():
    texts = [p for p in SITE.rglob("*") if p.suffix in {".js", ".json", ".html", ".py"}
             and "runtime" not in p.parts and p.stat().st_size < 5_000_000]
    for path in texts:
        assert not re.search(r"подозреваем(?:ый|ого|ые)|(?<!не)винов(?:ен|на|ны)\b",
                             path.read_text(encoding="utf-8")), path.name

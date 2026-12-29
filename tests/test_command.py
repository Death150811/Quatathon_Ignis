"""Помощник: понимает вопрос, честно говорит о непонятом и отвечает одинаково в обеих версиях."""

import json
import shutil
import subprocess
from dataclasses import asdict

import pytest
from conftest import ROOT

from trace_lite.cases import KINDS, build_cases
from trace_lite.command import EXAMPLES, WORDS, reply

SITE = ROOT / "site"
QUESTIONS = [
    *EXAMPLES, "сколько операций через банкомат высокого риска", "переводы от 100 до 300 тысяч",
    "операции больше 1 млн", "покажи переводы с 2 до 5 часов", "18 ноября больше 500к",
    "с 10 по 15 ноября подозрительные", "счета посредники", "кто сборщик", "дело 3", "дело 99",
    "переводы на ACC0137 больше 50 тысяч", "переводы от acc0188", "риск больше 80 в Алматы",
    "топ 5", "новые счета больше 100 000 ₸", "что проверить первым", "сколько времени есть",
    "погода в париже", "самые крупные в выходные", "какая точность", "клиенты с высоким риском",
    "деньги по кругу", "переводы 25.11", "меньше 5000 тенге картой", "Где деньги из дела 1?",
    "Почему у ACC0188 такая оценка", "ночные платежи из шымкента", "от 200000 до 250000",
    "100 самых крупных", "Обычное объяснение ACC0066", "", "?!", "вечером в будни через сайт",
    "меньше 1,5 тыс", "с 22 до 4", "средний риск 3 декабря", "что ты умеешь",
]


def ids(real, text):
    return reply(real, text).ids


def test_filters_match_the_table(real):
    table = real.transactions
    hour, amount = table["timestamp"].dt.hour, table["amount"]
    expected = {
        "ночью больше 100 тысяч": (hour < 6) & (amount >= 100_000),
        "от 200 000 до 250 000 ₸": amount.between(200_000, 250_000),
        "меньше 5000 тенге картой": (amount <= 5000) & (table["channel"] == "card"),
        "риск больше 80 в Алматы": (table["risk_score"] >= 80) & (table["city"] == "Алматы"),
        "с 22 до 4": (hour >= 22) | (hour < 4),
        "переводы на ACC0137 больше 1000": (table["receiver_account"] == "ACC0137")
            & (amount >= 1000),
        "в выходные через банкомат": (table["timestamp"].dt.dayofweek >= 5)
            & (table["channel"] == "atm"),
    }
    for text, keep in expected.items():
        assert set(ids(real, text)) == set(table[keep]["transaction_id"]), text


def test_points_to_the_right_place(real):
    cases = build_cases(real)
    assert reply(real, "Почему T000181?").view == "operation"
    assert (reply(real, "Куда ушли деньги с ACC0137?").question,
            ids(real, "Куда ушли деньги с ACC0137?")) == ("money", ["ACC0137"])
    assert ids(real, "Цепочки") == [c.number for c in cases if c.kind == "chain"]
    assert reply(real, "дело 99").text.startswith("Дела 99 нет")
    assert reply(real, "Сколько времени на звонок?").view == "forecast"
    roles = real.accounts.set_index("account")["role"]
    assert {roles[a] for a in ids(real, "счета посредники")} == {"Посредник"}
    assert len(ids(real, "топ 5")) == 5


def test_unknown_words_are_reported_not_invented(real):
    answer = reply(real, "погода в париже")
    assert (answer.view, answer.ids, answer.unknown) == ("help", [], ["погода", "париже"])
    assert reply(real, "переводы больше 100 тысяч для Аскара").unknown == ["аскара"]
    assert {k for k, _ in WORDS["kind"]} <= {k for k, _, _ in KINDS}
    for example in EXAMPLES:
        assert not reply(real, example).unknown, example


@pytest.mark.skipif(not shutil.which("node"), reason="нужен Node.js")
def test_site_gives_the_same_answers(real, tmp_path):
    script = tmp_path / "ask.cjs"
    script.write_text(
        "const fs=require('fs'),[,,site,list]=process.argv,read=n=>JSON.parse(fs.readFileSync("
        "site+'/'+n,'utf8'));require(site+'/learning.js');require(site+'/command.js');"
        "const {prepare,reply}=TraceCommand,"
        "file=prepare(read('demo.json'),read('content.json'));"
        "console.log(JSON.stringify(JSON.parse(list).map(q=>reply(file,q))))", encoding="utf-8")
    found = subprocess.run(["node", script, SITE, json.dumps(QUESTIONS)], capture_output=True,
                           encoding="utf-8", check=True).stdout
    for text, answer in zip(QUESTIONS, json.loads(found), strict=True):
        assert answer == asdict(reply(real, text)), text

"""Сводки по колонкам CSV сходятся с самим файлом."""

import pandas as pd
from conftest import DATA, run, tx, at

from trace_lite.summary import by_age, by_channel, by_city, by_hour, file_facts


def test_every_breakdown_adds_up_to_the_whole_file(real):
    raw = pd.read_csv(DATA)
    for breakdown in (by_channel, by_city, by_hour, by_age):
        table = breakdown(real)
        assert table["operations"].sum() == len(raw)
        assert table["amount"].sum() == raw["amount"].sum()
        assert table["high"].sum() == (real.transactions["risk_score"] >= 70).sum()
    assert dict(zip(by_city(real)["name"], by_city(real)["operations"])) == \
        raw["city"].value_counts().to_dict()
    assert len(by_hour(real)) == 24


def test_facts_match_the_file(real):
    raw, facts = pd.read_csv(DATA), file_facts(real)
    assert facts["total"] == raw["amount"].sum() and facts["median"] == raw["amount"].median()
    assert facts["accounts"] == len(set(raw["sender_account"]) | set(raw["receiver_account"]))


def test_missing_values_are_named_not_guessed():
    analysis = run([tx("X", at(5), "A00", "A01", 500, channel="", city="", age=-1)])
    for breakdown in (by_channel, by_city, by_age):
        assert "не указан" in set(breakdown(analysis)["name"])

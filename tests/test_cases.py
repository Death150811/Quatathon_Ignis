"""Дела и прослеживание денег."""

from datetime import timedelta

import pytest
from conftest import CHAIN, at, background, make_csv, run, scores, tx

from trace_lite import analyze, load_csv
from trace_lite.cases import build_cases, duration
from trace_lite.early import Alarm, alarm_text, first_alarm
from trace_lite.rules import INNOCENT
from trace_lite.tracing import trace_money

CHAIN_IDS = ("C1", "C2", "C3", "C4")


@pytest.fixture(scope="module")
def cases(real):
    return build_cases(real)


def test_every_high_risk_operation_belongs_to_exactly_one_case(real, cases):
    table = real.transactions
    expected = set(table.loc[table["risk_score"] >= 70, "transaction_id"])
    in_cases = [tid for case in cases for tid in case.tids]
    assert sorted(in_cases) == sorted(expected)
    assert [case.number for case in cases] == list(range(1, len(cases) + 1))


def test_case_is_explained_and_has_a_place_to_start(cases):
    for case in cases:
        assert case.summary and case.check and case.innocent
        assert 1 <= len(case.why) <= 3
        assert case.start_account in case.accounts
        assert case.score >= 70
        assert case.start <= case.end


def test_single_transfers_come_after_schemes(cases):
    kinds = [case.kind == "single" for case in cases]
    assert kinds == sorted(kinds)


def test_chain_is_one_case_and_money_is_traced_to_its_end():
    analysis = run(CHAIN)
    case = next(c for c in build_cases(analysis) if "C1" in c.tids)
    assert case.kind == "chain" and case.tids == CHAIN_IDS
    assert case.amount == 500_000

    trace = trace_money(analysis, case.tids)
    assert trace.start == 500_000  # пересылки не считаются повторно
    assert trace.holders == {"END": 470_000, "M1": 10_000, "M2": 10_000, "M3": 10_000}
    assert sum(trace.holders.values()) == pytest.approx(trace.start)


def test_tracing_follows_later_spending_within_the_horizon_only():
    analysis = run([
        tx("S1", at(10, 10), "PAYER", "KEEPER", 100_000),
        tx("S2", at(10, 12), "KEEPER", "SHOP1", 60_000),
        tx("S3", at(18, 12), "SHOP1", "SHOP2", 60_000),  # через 8 дней
    ])
    trace = trace_money(analysis, ["S1"])
    assert trace.holders == {"SHOP1": 60_000, "KEEPER": 40_000}
    assert [f.tid for f in trace.flows] == ["S1", "S2"]
    assert trace.until <= at(10, 10) + timedelta(hours=72)


def test_duration_wording():
    assert duration(47) == "47 мин"
    assert duration(120) == "2 ч"
    assert duration(135) == "2 ч 15 мин"
    assert duration(3 * 1440) == "3 дня"


def test_innocent_explanation_fits_the_scheme():
    """Цепочку нельзя объяснять «крупной покупкой»: объяснение берётся от самой схемы."""
    analysis = run([
        tx("C1", at(10, 10, 0), "OLD", "M1", 400_000, age=900),
        tx("C2", at(10, 10, 20), "M1", "M2", 390_000, age=9),
        tx("C3", at(10, 10, 45), "M2", "M3", 380_000, age=12),
        tx("C4", at(10, 11, 5), "M3", "END", 370_000, age=15),
    ])
    case = build_cases(analysis)[0]
    assert case.kind == "chain" and case.innocent == INNOCENT["chain"]


def test_slow_chain_between_old_accounts_is_one_case():
    analysis = run([
        tx("L1", at(10, 9), "A", "B", 400_000, age=900),
        tx("L2", at(10, 11), "B", "C", 392_000, age=800),
        tx("L3", at(10, 13), "C", "D", 385_000, age=700),
        tx("L4", at(10, 15, 30), "D", "E", 377_000, age=600),
    ])
    case = next(c for c in build_cases(analysis) if "L1" in c.tids)
    assert case.kind == "chain" and set(case.tids) == {"L1", "L2", "L3", "L4"}
    # Пауза 8 часов — уже за пределами того, что мы считаем одной цепочкой.
    late = run([
        tx("L1", at(10, 6), "A", "B", 400_000, age=900),
        tx("L2", at(10, 14), "B", "C", 392_000, age=800),
        tx("L3", at(10, 22), "C", "D", 385_000, age=700),
    ])
    assert not any(c.hops >= 3 for c in late.chains)


def test_first_alarm_sees_only_the_past():
    rows = background() + [
        tx("C1", at(20, 10, 0), "OLD", "M1", 400_000, age=900),
        tx("C2", at(20, 10, 20), "M1", "M2", 390_000, age=9),
        tx("C3", at(20, 10, 45), "M2", "M3", 380_000, age=12),
    ]
    raw = load_csv(make_csv(rows)).df
    alarm = first_alarm(raw, ("C1", "C2", "C3"))
    assert alarm.total == 3 and alarm.score >= 70
    until = analyze(raw[raw["timestamp"] <= alarm.time].reset_index(drop=True))
    assert scores(until)[alarm.tid] == alarm.score or alarm.step > 1
    assert first_alarm(raw, ("B0001", "B0002")) is None


def test_collector_case_counts_everyone_who_paid():
    """Взносы с оценкой ниже 70 тоже часть сбора: иначе выходило «0 человек перевели»."""
    analysis = run([tx(f"P{i}", at(10, 9 + i), f"PAYER{i}", "HUB", 26_000 + 1_000 * i)
                    for i in range(5)] + [tx("OUT", at(10, 18), "HUB", "BOSS", 135_000)])
    case = next(c for c in build_cases(analysis) if "OUT" in c.tids)
    assert case.kind == "collector" and case.amount == 140_000
    assert case.summary.startswith("5 человек перевели 140 000 ₸ на HUB")
    assert set(case.tids) == {"OUT", "P0", "P1", "P2", "P3", "P4"}


@pytest.mark.parametrize("left, words", [(40, "есть время позвонить"), (2, "мало для звонка")])
def test_alarm_does_not_promise_a_call_in_two_minutes(left, words):
    case = next(c for c in build_cases(run(CHAIN)) if "C1" in c.tids)
    alarm = Alarm(1, 4, "C1", case.end - timedelta(minutes=left), 80)
    assert words in alarm_text(alarm, case)

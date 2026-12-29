"""Прогноз: числа считаются по файлу, проверяются на чужих делах и не приукрашиваются."""

import pandas as pd
from conftest import CHAIN, at, run, tx

from trace_lite.cases import build_cases
from trace_lite.early import first_alarm
from trace_lite.forecast import (WATCH, Stay, arrivals, next_move, not_arrived, overview, stays,
                                 still_there, survival, waits)


def test_survival_counts_unfinished_observations():
    # Классический пример: 4 суммы, ушли на 10-й и 30-й минуте, за одной перестали следить на 20-й.
    rows = [Stay("a", 1, 10, True, True), Stay("b", 1, 20, False, True),
            Stay("c", 1, 30, True, True), Stay("d", 1, 40, False, True)]
    steps = survival(rows)
    assert steps == [(0.0, 1.0), (10, 0.75), (30, 0.375)]
    assert [still_there(steps, m) for m in (0, 9.9, 10, 29, 500)] == [1, 1, 0.75, 0.75, 0.375]


def test_stay_ends_when_half_of_the_money_left():
    analysis = run([tx("F1", at(10, 12, 0), "X", "Y", 500_000),
                    tx("F2", at(10, 12, 20), "Y", "Z", 100_000),
                    tx("F3", at(10, 12, 45), "Y", "W", 200_000)])
    stay = next(s for s in stays(analysis) if s.tid == "F1")
    assert (stay.minutes, stay.left) == (45, True)


def test_suspicious_money_leaves_and_ordinary_stays(real):
    data = overview(real)
    risky, other = data["curves"]["high"], data["curves"]["other"]
    marks = dict(map(tuple, risky["marks"]))
    assert risky["left"] > 20 and other["left"] == 0
    assert marks[15] > 0.9 and marks[60] < 0.6
    assert marks[60] >= marks[1440] >= marks[WATCH]


def test_forecast_does_not_peek_into_its_own_case(real):
    data, cases = overview(real), {c.number: c for c in build_cases(real)}
    everything = sum(len(waits(real, c)) for c in cases.values())
    for move in data["moves"]:
        own = waits(real, cases[move["case"]])
        assert move["seen"] == everything - len(own)
        assert move["soonest"] <= move["typical"] <= move["latest"]
    assert data["stops"] == sum(len(m["actual"]) for m in data["moves"])
    assert 0.6 < data["hits"] / data["stops"] < 1  # честная проверка, а не подгонка


def test_no_forecast_without_other_examples():
    lonely = run(CHAIN)
    assert any(waits(lonely, c) for c in build_cases(lonely))
    assert all(next_move(lonely, c) is None for c in build_cases(lonely))


def test_money_that_has_not_arrived(real, real_loaded):
    case = next(c for c in build_cases(real) if c.kind == "chain")
    signal = first_alarm(real_loaded.df, case.tids).time
    found = arrivals(real, case, signal)
    last = real.transactions.set_index("transaction_id").loc[case.tids[-1]]
    assert len(found) == 1  # у цепочки один последний счёт
    assert found[0].amount == last["amount"]
    assert found[0].minutes == (last["timestamp"] - signal) / pd.Timedelta(minutes=1)
    assert not_arrived(found, found[0].minutes - 1) == (last["amount"], 1)
    assert not_arrived(found, found[0].minutes) == (0, 0)

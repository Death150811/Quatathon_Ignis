"""Счёт с тысячами операций не должен подвешивать приложение и разваливать дело."""

import time
from datetime import timedelta

from conftest import at, run, tx

from trace_lite.cases import build_cases
from trace_lite.tracing import trace_money
from trace_lite.tape import MAX_DRAWN, tape_data

N = 3000


def hub_rows() -> list[str]:
    start = at(3, 0, 30)
    burst = [tx(f"B{i}", start + timedelta(seconds=5 * i), "BOT", f"R{i}", 3000)
             for i in range(N)]
    split = [tx(f"S{i}", start + timedelta(seconds=20 * i), "SMURF", f"D{i % 20}", 199_000)
             for i in range(N)]
    crowd = [tx(f"C{i}", at(5, 9) + timedelta(seconds=10 * i), f"P{i}", "ORG", 2000 + i % 900)
             for i in range(N)]
    usual = [tx(f"U{i}", at(1 + i % 20, 12, i % 60), f"A{i % 300}", f"A{(i + 7) % 300}",
                1000 + i % 9000) for i in range(2000)]
    return burst + split + crowd + usual


def test_busy_accounts_are_analysed_quickly_and_stay_one_case():
    rows = hub_rows()
    started = time.perf_counter()
    analysis = run(rows)
    cases = build_cases(analysis)
    # Раньше такой файл считался минутами; запас по времени большой, чтобы тест не мигал.
    assert time.perf_counter() - started < 60

    smurf = [c for c in cases if "SMURF" in c.accounts]
    assert len(smurf) == 1 and len(smurf[0].tids) > 1000

    flows = [f for f in trace_money(analysis, smurf[0].tids).flows if f.tid in smurf[0].tids]
    assert len(tape_data(analysis, flows, "", "")["flows"]) == MAX_DRAWN

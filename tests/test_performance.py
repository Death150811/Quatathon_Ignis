import time

from conftest import at, make_csv, tx
from trace_lite import analyze, load_csv


def test_organisers_file_is_fast(real_loaded):
    start = time.perf_counter()
    analyze(real_loaded.df)
    assert time.perf_counter() - start < 10


def test_twenty_thousand_rows():
    rows = [tx(f"L{i}", at(1 + i % 28, i % 24, (i * 7) % 60), f"A{i % 900}",
               f"A{(i * 13 + 1) % 900}", 500 + (i * 7919) % 90000) for i in range(20000)]
    df = load_csv(make_csv(rows)).df
    start = time.perf_counter()
    analysis = analyze(df)
    assert time.perf_counter() - start < 90
    assert len(analysis.transactions) == 20000

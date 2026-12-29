"""Крипто-модуль: загрузка второго CSV, связи со счетами, цепочки кошельков."""

import importlib.util

import pytest
from conftest import ROOT, at, run, tx

from trace_lite import DataError
from trace_lite.crypto import (HIGH_CONFIDENCE, LOW_CONFIDENCE, PAID, RECEIVED,
                               find_links, find_matches, find_peel_chains, load_crypto)
from trace_lite.figures import crypto_figure

DEMO = ROOT / "data" / "crypto_demo_synthetic.csv"
COLUMNS = "timestamp,wallet_from,wallet_to,amount_kzt"


def crypto(*rows: str, header: str = COLUMNS):
    return load_crypto("\n".join([header, *rows]).encode())


def row(time, sender, receiver, amount) -> str:
    return f"{time:%Y-%m-%d %H:%M:%S},{sender},{receiver},{amount}"


@pytest.fixture(scope="module")
def paid():
    """Покупатель трижды платит продавцу и через минуты получает крипту."""
    return run([
        tx("P1", at(3, 10, 0), "BUYER", "SELLER", 251_300),
        tx("P2", at(9, 15, 0), "BUYER", "SELLER", 187_450),
    ])


def test_matching_time_and_amount_links_both_sides(paid):
    data = crypto(row(at(3, 10, 4), "W-S", "W-B", 250_000),
                  row(at(9, 15, 7), "W-S", "W-B", 186_900))
    links = find_links(paid, data)
    assert {(x.account, x.wallet, x.side) for x in links} == {
        ("BUYER", "W-B", PAID), ("SELLER", "W-S", RECEIVED)}
    assert all(len(x.matches) == 2 and x.confidence == HIGH_CONFIDENCE for x in links)


@pytest.mark.parametrize("time, amount", [
    (at(3, 11, 0), 251_000),  # через час
    (at(3, 10, 4), 230_000),  # другая сумма
])
def test_far_in_time_or_amount_is_not_a_match(paid, time, amount):
    assert find_matches(paid, crypto(row(time, "W-S", "W-B", amount))) == []


def test_common_amount_is_reported_as_weak():
    rows = [tx(f"R{i}", at(1 + i % 25, 12, i % 60), f"X{i}", f"Y{i}", 10_000) for i in range(120)]
    link = find_links(run(rows), crypto(row(at(1, 12, 1), "W-S", "W-B", 10_000)))[0]
    assert link.confidence == LOW_CONFIDENCE


def test_peel_chain_is_followed():
    data = crypto(
        row(at(1, 10, 0), "W0", "W1", 1_000_000),
        row(at(1, 11, 0), "W1", "W2", 900_000), row(at(1, 11, 1), "W1", "S1", 100_000),
        row(at(1, 12, 0), "W2", "W3", 800_000), row(at(1, 12, 1), "W2", "S2", 100_000),
        row(at(1, 13, 0), "W3", "W4", 700_000), row(at(1, 13, 1), "W3", "S3", 100_000),
    )
    [chain] = find_peel_chains(data)
    assert chain.wallets == ("W1", "W2", "W3", "W4")
    assert chain.start == 1_000_000 and chain.end == 700_000 and chain.peeled == 300_000


def test_short_column_names_and_missing_ids():
    data = crypto("14.11.2026 03:12;W-1;5 000,50", header="time;wallet;amount")
    assert data.transfers[["id", "wallet_to", "amount_kzt"]].values.tolist() == [
        ["C00001", "W-1", 5000.5]]


@pytest.mark.parametrize("content, message", [
    (b"", "пустой"),
    (b"a,b\n1,2\n", "не хватает колонок"),
    (f"{COLUMNS}\nbad,W,V,0\n".encode(), "ни одной строки"),
])
def test_unusable_crypto_file(content, message):
    with pytest.raises(DataError, match=message):
        load_crypto(content)


def test_demo_file_is_what_the_script_builds_and_shows_its_planted_pairs(real):
    spec = importlib.util.spec_from_file_location("demo", ROOT / "scripts/make_crypto_demo.py")
    script = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(script)
    assert script.build().to_csv(index=False, lineterminator="\n") == DEMO.read_text("utf-8")

    data = load_crypto(DEMO)
    links = [x for x in find_links(real, data) if x.confidence != LOW_CONFIDENCE]
    assert {m.tid for x in links for m in x.matches} == {tid for tid, *_ in script.PAIRED}
    assert [c.wallets[-1] for c in find_peel_chains(data)] == ["TEST-W-EXCHANGE"]
    assert len(crypto_figure(links, data.transfers, {}).data) >= len(links)

"""Общие помощники тестов. Все данные здесь синтетические и нужны только для проверки кода."""

from __future__ import annotations

import sys
from datetime import datetime, timedelta
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from trace_lite import analyze, load_csv  # noqa: E402

DATA = ROOT / "data" / "transactions.csv"
HEADER = ("transaction_id,timestamp,sender_account,receiver_account,amount,"
          "channel,city,sender_account_age_days")
START = datetime(2026, 11, 1)


def at(day: int, hour: int = 12, minute: int = 0) -> datetime:
    return START + timedelta(days=day - 1, hours=hour, minutes=minute)


def tx(tid, time, sender, receiver, amount, channel="mobile", city="Актобе", age=400) -> str:
    return f"{tid},{time:%Y-%m-%d %H:%M:%S},{sender},{receiver},{amount},{channel},{city},{age}"


def background(count: int = 200) -> list[str]:
    """Обычные дневные переводы с большими паузами: ни серий, ни цепочек, ни сборов."""
    return [
        tx(f"B{i:04d}", at(1 + i // 4, 9 + 3 * (i % 4)), f"A{i % 40:02d}",
           f"A{(i * 7 + 3) % 40:02d}", 1000 + (i * 137) % 19000)
        for i in range(count)
    ]


def make_csv(rows: list[str], header: str = HEADER) -> bytes:
    return "\n".join([header, *rows]).encode()


def run(rows: list[str], **kwargs):
    """Анализ обычного фона вместе с проверяемыми строками."""
    return analyze(load_csv(make_csv(background() + rows)).df, **kwargs)


def scores(analysis) -> dict[str, int]:
    return dict(zip(analysis.transactions["transaction_id"], analysis.transactions["risk_score"]))


def rules_of(analysis, tid: str) -> set[str]:
    return {s.rule for s in analysis.signals[tid]}


CHAIN = [
    tx("C1", at(10, 12, 0), "SRC", "M1", 500000),
    tx("C2", at(10, 12, 10), "M1", "M2", 490000),
    tx("C3", at(10, 12, 20), "M2", "M3", 480000),
    tx("C4", at(10, 12, 35), "M3", "END", 470000),
]


@pytest.fixture(scope="session")
def real_loaded():
    return load_csv(DATA)


@pytest.fixture(scope="session")
def real(real_loaded):
    return analyze(real_loaded.df)

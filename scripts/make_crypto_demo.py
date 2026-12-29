"""Учебный крипто-файл для демонстрации модуля: data/crypto_demo_synthetic.csv.

Все переводы крипты выдуманы. Часть из них нарочно подогнана по времени и сумме под
операции демо-файла, чтобы показать, что модуль их находит; остальные просто случайный фон.
Это не данные организаторов и не результат анализа.

Запуск: python scripts/make_crypto_demo.py
"""

from __future__ import annotations

import random
import sys
from datetime import timedelta
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from trace_lite import load_csv  # noqa: E402

OUTPUT = ROOT / "data" / "crypto_demo_synthetic.csv"
# Операции демо-файла, «оплаченные» криптой: (номер, кошелёк продавца, кошелёк покупателя)
PAIRED = [
    ("T000730", "TEST-W-SELLER-A", "TEST-W-COLLECT"),  # вывод сбора
    ("T000808", "TEST-W-SELLER-B", "TEST-W-ORG"),  # три части, собранные на одном счёте
    ("T000809", "TEST-W-SELLER-B", "TEST-W-ORG"),
    ("T000810", "TEST-W-SELLER-B", "TEST-W-ORG"),
]
PEEL = ["TEST-W-ORG", "TEST-W-HOP1", "TEST-W-HOP2", "TEST-W-HOP3", "TEST-W-EXCHANGE"]
NOISE = 60


def build(seed: int = 7) -> pd.DataFrame:
    rng = random.Random(seed)
    bank = load_csv(ROOT / "data" / "transactions.csv").df.set_index("transaction_id")
    rows = []

    def add(time, sender, receiver, amount) -> None:
        rows.append({"timestamp": pd.Timestamp(time).floor("s"), "wallet_from": sender,
                     "wallet_to": receiver, "amount_kzt": int(round(amount, -2))})

    for tid, seller, buyer in PAIRED:
        operation = bank.loc[tid]
        add(operation["timestamp"] + timedelta(minutes=rng.uniform(2, 9)), seller, buyer,
            operation["amount"] * rng.uniform(0.992, 0.997))

    time = max(row["timestamp"] for row in rows)
    amount = 780_000
    for step, (sender, receiver) in enumerate(zip(PEEL, PEEL[1:])):
        time += timedelta(minutes=rng.uniform(20, 90))
        add(time, sender, receiver, amount)
        if step:  # с промежуточного кошелька одновременно отделяют малую часть
            add(time + timedelta(minutes=3), sender, f"TEST-W-SIDE{step}", 60_000)
        amount -= 60_000

    start, end = bank["timestamp"].min(), bank["timestamp"].max()
    for _ in range(NOISE):
        sender, receiver = rng.sample(range(1, 25), 2)
        add(start + (end - start) * rng.random(), f"TEST-W-{sender:02d}",
            f"TEST-W-{receiver:02d}", 10 ** rng.uniform(3.7, 5.7))

    table = pd.DataFrame(rows).sort_values(["timestamp", "wallet_from"]).reset_index(drop=True)
    table.insert(0, "tx_id", [f"C{i:05d}" for i in range(1, len(table) + 1)])
    return table


def main() -> None:
    table = build()
    table.to_csv(OUTPUT, index=False, lineterminator="\n")
    print(f"Сохранено {len(table)} выдуманных переводов: {OUTPUT}")


if __name__ == "__main__":
    main()

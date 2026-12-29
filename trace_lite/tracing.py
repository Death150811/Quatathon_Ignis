"""«Где сейчас деньги»: проследить полученную сумму по следующим переводам.

Остатков на счетах в файле нет, поэтому это оценка по простому допущению: деньги,
пришедшие по отслеживаемым операциям, тратятся со счёта первыми. Всё, что счёт
отправил потом, сначала списывается из них.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import timedelta

import pandas as pd

from .engine import Analysis

HORIZON = timedelta(hours=72)
MIN_SHARE = 0.01  # более мелкие остатки не показываем


@dataclass(frozen=True)
class Flow:
    tid: str
    time: pd.Timestamp
    sender: str
    receiver: str
    amount: float  # сколько из отслеживаемых денег прошло этим переводом


@dataclass(frozen=True)
class Trace:
    start: float  # сколько денег отслеживали
    flows: list[Flow]  # пересылки после исходных операций
    holders: dict[str, float]  # счёт -> сколько из них на нём осталось (оценка)
    until: pd.Timestamp


def trace_money(analysis: Analysis, tids: list[str] | tuple[str, ...],
                horizon: timedelta = HORIZON) -> Trace:
    """Следит за деньгами операций tids: куда они ушли в течение horizon.

    Операция из tids добавляет отслеживаемые деньги получателю, только если они не
    являются пересылкой уже отслеживаемых: цепочка не считается дважды.
    """
    table = analysis.transactions.sort_values(["timestamp", "transaction_id"])
    origin = set(tids)
    begin = table[table["transaction_id"].isin(origin)]["timestamp"]
    # «Сейчас» — не позже последней операции в файле: дальше данных нет.
    until = min(begin.max() + horizon, table["timestamp"].max())
    window = table[(table["timestamp"] >= begin.min()) & (table["timestamp"] <= until)]

    held: dict[str, float] = {}
    flows: list[Flow] = []
    total = 0.0
    for row in window.itertuples():
        available = held.get(row.sender_account, 0.0)
        moved = min(available, row.amount)
        if moved > 0:
            held[row.sender_account] = available - moved
            held[row.receiver_account] = held.get(row.receiver_account, 0.0) + moved
        if row.transaction_id in origin:
            fresh = row.amount - moved  # новые деньги, пришедшие в схему
            if fresh > 0:
                held[row.receiver_account] = held.get(row.receiver_account, 0.0) + fresh
                total += fresh
            flows.append(Flow(row.transaction_id, row.timestamp, row.sender_account,
                              row.receiver_account, float(row.amount)))
        elif moved >= MIN_SHARE * total and moved > 0:
            flows.append(Flow(row.transaction_id, row.timestamp, row.sender_account,
                              row.receiver_account, float(moved)))

    holders = {a: round(v, 2) for a, v in held.items() if total and v >= MIN_SHARE * total}
    return Trace(total, flows, dict(sorted(holders.items(), key=lambda x: -x[1])), until)

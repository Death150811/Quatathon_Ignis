"""Общие индексы по транзакциям, которыми пользуются все правила."""

from __future__ import annotations

from bisect import bisect_left, bisect_right
from collections import defaultdict
from dataclasses import dataclass
from datetime import datetime, timedelta

import numpy as np
import pandas as pd


@dataclass(frozen=True)
class Tx:
    i: int  # позиция в списке, отсортированном по времени
    tid: str
    time: datetime
    sender: str
    receiver: str
    amount: float
    channel: str
    city: str
    age: int  # возраст счёта отправителя в днях, -1 если неизвестен


class Context:
    def __init__(self, df: pd.DataFrame):
        ordered = df.sort_values(["timestamp", "transaction_id"], kind="stable")
        self.tx: list[Tx] = [
            Tx(
                i=i,
                tid=str(row.transaction_id),
                time=row.timestamp.to_pydatetime(),
                sender=row.sender_account,
                receiver=row.receiver_account,
                amount=float(row.amount),
                channel=row.channel,
                city=row.city,
                age=int(row.sender_account_age_days),
            )
            for i, row in enumerate(ordered.itertuples(index=False))
        ]

        self.out_by: dict[str, list[Tx]] = defaultdict(list)
        self.in_by: dict[str, list[Tx]] = defaultdict(list)
        for t in self.tx:
            self.out_by[t.sender].append(t)
            self.in_by[t.receiver].append(t)
        self._out_times = {a: [t.time for t in v] for a, v in self.out_by.items()}
        self._in_times = {a: [t.time for t in v] for a, v in self.in_by.items()}
        self._out_amounts = {a: sorted(t.amount for t in v) for a, v in self.out_by.items()}

        amounts = np.array([t.amount for t in self.tx])
        self.p50, self.p75, self.p97 = (
            float(x) for x in np.percentile(amounts, [50, 75, 97])
        )
        self.accounts = sorted(set(self.out_by) | set(self.in_by))

    @property
    def big(self) -> float:
        """Что считать крупной суммой. Ограничено тройной медианой: в файле с большими
        деловыми платежами верхний квартиль иначе скрывал бы обычные схемы."""
        return min(self.p75, 3 * self.p50)

    # --- выборки по времени -------------------------------------------------

    def outgoing(self, account: str, start: datetime, end: datetime) -> list[Tx]:
        """Переводы со счёта в промежутке [start, end]."""
        times = self._out_times.get(account)
        if not times:
            return []
        return self.out_by[account][bisect_left(times, start):bisect_right(times, end)]

    def incoming(self, account: str, start: datetime, end: datetime) -> list[Tx]:
        """Переводы на счёт в промежутке [start, end]."""
        times = self._in_times.get(account)
        if not times:
            return []
        return self.in_by[account][bisect_left(times, start):bisect_right(times, end)]

    def count_outgoing(self, account: str, start: datetime, end: datetime) -> int:
        times = self._out_times.get(account, [])
        return bisect_right(times, end) - bisect_left(times, start)

    def last_incoming(self, account: str, before: datetime) -> Tx | None:
        """Последнее поступление на счёт строго до указанного времени."""
        times = self._in_times.get(account)
        k = bisect_left(times, before) if times else 0
        return self.in_by[account][k - 1] if k else None

    # --- обычное поведение счёта --------------------------------------------

    def usual_amount(self, t: Tx) -> tuple[float | None, int]:
        """Медиана остальных переводов отправителя и их количество."""
        amounts = self._out_amounts[t.sender]
        left = len(amounts) - 1
        if not left:
            return None, 0
        # Медиана без самой операции: берём из уже отсортированного списка, пропуская её сумму.
        skip = bisect_left(amounts, t.amount)

        def other(k: int) -> float:
            return amounts[k if k < skip else k + 1]

        middle = other(left // 2)
        return (middle if left % 2 else (other(left // 2 - 1) + middle) / 2), left


def minutes(delta: timedelta) -> int:
    return max(1, int(delta.total_seconds() // 60))


def pause(gap: int) -> str:
    """Пауза словами: минуты, а с двух часов — часы и минуты."""
    if gap < 120:
        return f"{gap} мин"
    hours, rest = divmod(gap, 60)
    return f"{hours} ч {rest} мин" if rest else f"{hours} ч"


def minutes_text(minutes: float) -> str:
    """«26 мин», «1,9 ч», «3 дня» — как на сайте."""
    if minutes < 90:
        return f"{minutes:.0f} мин"
    if minutes < 2880:
        return f"{round(minutes / 60, 1):g} ч".replace(".", ",")
    days = round(minutes / 1440)
    return f"{days} {plural(days, 'день', 'дня', 'дней')}"


def money(value: float) -> str:
    return f"{value:,.0f}".replace(",", " ") + " ₸"


def plural(n: int, one: str, few: str, many: str) -> str:
    n = abs(int(n))
    if n % 10 == 1 and n % 100 != 11:
        return one
    if 2 <= n % 10 <= 4 and not 12 <= n % 100 <= 14:
        return few
    return many

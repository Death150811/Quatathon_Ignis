"""«Если бы смотрели вживую»: на каком переводе схемы появился бы первый сигнал.

Файл проигрывается заново: на каждом шаге оценки считаются только по операциям,
которые к этому моменту уже случились. Будущих операций система не видит.
"""

from __future__ import annotations

from dataclasses import dataclass

import pandas as pd

from .cases import Case, duration
from .engine import analyze
from .scoring import HIGH


ENOUGH_TO_CALL = 10  # минут


@dataclass(frozen=True)
class Alarm:
    step: int  # номер перевода схемы, на котором появился сигнал
    total: int
    tid: str
    time: pd.Timestamp
    score: int


def alarm_text(alarm: Alarm, case: Case) -> str:
    if alarm.step == alarm.total:
        return (f"Сигнал появился бы только на последнем переводе, {alarm.time:%d.%m %H:%M}: "
                "раньше данных не хватало.")
    left = (case.end - alarm.time).total_seconds() / 60
    where = ("уже на первом переводе" if alarm.step == 1
             else f"на переводе {alarm.step} из {alarm.total}")
    return (f"Сигнал (оценка {alarm.score}) появился бы {where}, {alarm.time:%d.%m %H:%M}. "
            f"До последнего перевода оставалось {duration(left)}"
            + (": есть время позвонить клиенту." if left >= ENOUGH_TO_CALL
               else ": мало для звонка, но хватит, чтобы приложение переспросило клиента."))


def first_alarm(raw: pd.DataFrame, tids: list[str] | tuple[str, ...]) -> Alarm | None:
    """Первый момент, когда хотя бы одна операция схемы получила 70+. raw — LoadResult.df."""
    times = raw.set_index("transaction_id")["timestamp"]
    ordered = sorted(tids, key=lambda t: (times[t], t))
    for step, tid in enumerate(ordered, 1):
        seen = analyze(raw[raw["timestamp"] <= times[tid]].reset_index(drop=True)).transactions
        scores = seen.loc[seen["transaction_id"].isin(ordered), "risk_score"]
        if scores.max() >= HIGH:
            return Alarm(step, len(ordered), tid, times[tid], int(scores.max()))
    return None

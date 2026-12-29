"""Прогноз: сколько у аналитика времени, пока подозрительные деньги не ушли дальше.

Три вопроса, все ответы посчитаны по открытому файлу:
1. Сколько крупная сумма остаётся на счёте получателя. Кривая Каплана — Мейера: так в медицине
   считают время до события, когда у части наблюдений событие ещё не наступило.
2. Сколько денег ещё не дошло до последнего счёта схемы через N минут после первого сигнала.
3. Когда ждать следующий перевод в деле. Прогноз строится по остальным делам и проверяется:
   каждое дело предсказываем так, будто его в файле нет.
"""

from __future__ import annotations

from dataclasses import dataclass

import pandas as pd

from .cases import Case, build_cases
from .engine import Analysis
from .scoring import HIGH

LARGE_SHARE = 0.10  # крупные — десятая часть операций с самыми большими суммами
GONE_SHARE = 0.5  # деньги ушли, когда со счёта отправили половину пришедшей суммы
WATCH = 72 * 60  # минут: дальше не следим, как и в «Где деньги сейчас»
FEW_WAITS = 5  # меньше остановок в других делах — прогноз не строим
RANGE = (0.1, 0.9)  # восемь остановок из десяти


@dataclass(frozen=True)
class Stay:
    """Крупная сумма на счёте получателя."""
    tid: str
    amount: float
    minutes: float  # до ухода половины суммы или до конца наблюдения
    left: bool
    high: bool


def large_amount(analysis: Analysis) -> float:
    return float(analysis.transactions["amount"].quantile(1 - LARGE_SHARE))


def stays(analysis: Analysis) -> list[Stay]:
    """Сколько каждая крупная сумма пролежала на счёте, прежде чем уйти."""
    table = analysis.transactions.sort_values(["timestamp", "transaction_id"])
    sent = {account: list(zip(rows["timestamp"], rows["amount"]))
            for account, rows in table.groupby("sender_account")}
    end, found = table["timestamp"].max(), []
    for row in table[table["amount"] >= large_amount(analysis)].itertuples():
        minutes = min(WATCH, (end - row.timestamp).total_seconds() / 60)
        spent, left = 0.0, False
        for time, amount in sent.get(row.receiver_account, ()):
            after = (time - row.timestamp).total_seconds() / 60
            if after <= 0:
                continue
            if after > minutes:
                break
            spent += amount
            if spent >= GONE_SHARE * row.amount:
                minutes, left = after, True
                break
        found.append(Stay(row.transaction_id, float(row.amount), minutes, left,
                          row.risk_score >= HIGH))
    return found


def survival(rows: list[Stay]) -> list[tuple[float, float]]:
    """Ступени кривой Каплана — Мейера: (минута, доля сумм, которые ещё на счёте)."""
    share, steps = 1.0, [(0.0, 1.0)]
    for minute in sorted({s.minutes for s in rows if s.left}):
        waiting = sum(s.minutes >= minute for s in rows)
        gone = sum(s.left and s.minutes == minute for s in rows)
        share *= 1 - gone / waiting
        steps.append((minute, share))
    return steps


def still_there(steps: list[tuple[float, float]], minute: float) -> float:
    return next(share for at, share in reversed(steps) if at <= minute)


def _moves(analysis: Analysis, case: Case) -> pd.DataFrame:
    table = analysis.transactions
    return table[table["transaction_id"].isin(case.tids)].sort_values(
        ["timestamp", "transaction_id"])


def waits(analysis: Analysis, case: Case) -> list[float]:
    """Минуты между приходом денег на счёт и следующей отправкой с него внутри дела."""
    known = analysis.cache.setdefault("waits", {})
    if case.number not in known:
        known[case.number] = _waits(analysis, case)
    return known[case.number]


def _waits(analysis: Analysis, case: Case) -> list[float]:
    came, found = {}, []
    for row in _moves(analysis, case).itertuples():
        if row.sender_account in came:
            found.append((row.timestamp - came.pop(row.sender_account)).total_seconds() / 60)
        came[row.receiver_account] = row.timestamp
    return found


@dataclass(frozen=True)
class NextMove:
    """Когда ждать следующий перевод: по остановкам денег в остальных делах."""
    typical: float
    soonest: float
    latest: float
    seen: int  # на скольких остановках построен прогноз
    actual: tuple[float, ...]  # как было в этом деле
    hits: int  # сколько из них попало в прогноз


def next_move(analysis: Analysis, case: Case) -> NextMove | None:
    others = [m for other in build_cases(analysis) if other.number != case.number
              for m in waits(analysis, other)]
    actual = waits(analysis, case)
    if len(others) < FEW_WAITS or not actual:
        return None
    soonest, typical, latest = pd.Series(others).quantile([RANGE[0], 0.5, RANGE[1]])
    return NextMove(float(typical), float(soonest), float(latest), len(others), tuple(actual),
                    sum(soonest <= m <= latest for m in actual))


@dataclass(frozen=True)
class Arrival:
    """Деньги дошли до последнего счёта дела."""
    case: int
    minutes: float  # после первого сигнала; ноль и меньше — сигнал опоздал
    amount: float


def arrivals(analysis: Analysis, case: Case, signal: pd.Timestamp) -> list[Arrival]:
    """Переводы на счета, с которых внутри дела деньги дальше не уходили."""
    moves = _moves(analysis, case)
    last_sent = moves.groupby("sender_account")["timestamp"].max().to_dict()
    return [Arrival(case.number, (row.timestamp - signal).total_seconds() / 60, float(row.amount))
            for row in moves.itertuples()
            if last_sent.get(row.receiver_account, row.timestamp) <= row.timestamp]


def not_arrived(found: list[Arrival], minutes: float) -> tuple[float, int]:
    """Сколько денег и в скольких делах ещё не дошло до последнего счёта."""
    ahead = [a for a in found if a.minutes > minutes]
    return sum(a.amount for a in ahead), len({a.case for a in ahead})


# --- Для экрана: одни и те же числа в приложении и на сайте ------------------------------------

MARKS = (10, 15, 20, 30, 45, 60, 120, 1440, WATCH)


def overview(analysis: Analysis) -> dict:
    """Кривые «сколько денег ещё на счёте» и проверка прогноза следующего перевода."""
    found = stays(analysis)
    curves = {}
    for key in ("high", "other"):
        rows = [s for s in found if s.high == (key == "high")]
        steps = survival(rows)
        curves[key] = {"sums": len(rows), "left": sum(s.left for s in rows), "steps": steps,
                       "marks": [[m, still_there(steps, m)] for m in MARKS]}
    moves = []
    for case in build_cases(analysis):
        found_move = next_move(analysis, case)
        if found_move:
            moves.append({"case": case.number, "title": case.title, **vars(found_move)})
    return {"large": large_amount(analysis), "curves": curves, "moves": moves,
            "hits": sum(m["hits"] for m in moves), "stops": sum(len(m["actual"]) for m in moves)}

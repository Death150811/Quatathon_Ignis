"""Распознавание обычных для банка ситуаций, чтобы не поднимать ложную тревогу."""

from __future__ import annotations

from datetime import timedelta
from statistics import median

from .context import Context

MERCHANT_MIN_SENDERS = 10
MERCHANT_MAX_RETURNS = 0.05  # доля возвратов в обороте торгового счёта
BATCH_MIN_RECEIVERS = 8
BATCH_WINDOW = timedelta(hours=2)


def find_merchants(ctx: Context) -> set[str]:
    """Торговый счёт: принимает деньги от многих людей равномерно много дней и сам никому не
    платит, кроме небольших возвратов покупателям."""
    if not ctx.tx:
        return set()
    span_days = (ctx.tx[-1].time - ctx.tx[0].time).days + 1
    need_days = max(3, min(8, span_days // 3))
    merchants = set()
    for account, incoming in ctx.in_by.items():
        payers = {t.sender for t in incoming}
        if len(payers) < MERCHANT_MIN_SENDERS:
            continue
        # Редкие возвраты своим покупателям торговый счёт не отменяют.
        returned = ctx.out_by.get(account, [])
        if (any(t.receiver not in payers for t in returned)
                or sum(t.amount for t in returned)
                > MERCHANT_MAX_RETURNS * sum(t.amount for t in incoming)):
            continue
        if len({t.time.date() for t in incoming}) < need_days:
            continue
        # Всплеск (половина всех поступлений за сутки) торговле не свойствен.
        busiest = max(
            len(ctx.incoming(account, t.time, t.time + timedelta(hours=24))) for t in incoming
        )
        if busiest < 0.5 * len(incoming):
            merchants.add(account)
    return merchants


def find_regular_payees(ctx: Context) -> dict[str, int]:
    """Кому много дней подряд платят одни и те же люди: репетитор, кружок, площадка объявлений.

    Возвращает: счёт -> сколько у него постоянных плательщиков. У сборщика-«дропа» деньги
    приходят одним всплеском и от новых людей, поэтому сюда он не попадает.
    """
    span_days = (ctx.tx[-1].time - ctx.tx[0].time).days + 1 if ctx.tx else 0
    regular = {}
    for account, incoming in ctx.in_by.items():
        if len({t.time.date() for t in incoming}) < max(3, min(8, span_days // 3)):
            continue
        days: dict[str, set] = {}
        for t in incoming:
            days.setdefault(t.sender, set()).add(t.time.date())
        returning = sum(len(d) > 1 for d in days.values())
        busiest = max(
            len(ctx.incoming(account, t.time, t.time + timedelta(hours=24))) for t in incoming
        )
        if len(days) >= 4 and returning >= 0.5 * len(days) and busiest <= len(incoming) / 3:
            regular[account] = returning
    return regular


def find_batch_payments(ctx: Context) -> dict[int, tuple[int, int]]:
    """Массовые выплаты (зарплата): много разных получателей днём, без поступлений перед этим.

    Возвращает: перевод -> (сколько получателей, за сколько минут).
    """
    batch: dict[int, tuple[int, int]] = {}
    for sender, outgoing in ctx.out_by.items():
        for first in outgoing:
            window = ctx.outgoing(sender, first.time, first.time + BATCH_WINDOW)
            receivers = {t.receiver for t in window}
            if len(receivers) < BATCH_MIN_RECEIVERS:
                continue
            if not all(8 <= t.time.hour < 20 and (t.age < 0 or t.age >= 365) for t in window):
                continue
            funded = ctx.incoming(sender, first.time - timedelta(hours=48), window[-1].time)
            if any(u.amount >= ctx.p75 for u in funded):
                continue  # деньги только что пришли: это не выплата из своих средств
            inside = {t.i for t in window}
            others = [u.amount for u in outgoing if u.i not in inside]
            if len(others) >= 3 and median(t.amount for t in window) > 3 * median(others):
                continue  # обычно тратит понемногу: это не плательщик зарплаты
            span = int((window[-1].time - window[0].time).total_seconds() // 60)
            for t in window:
                if t.i not in batch or batch[t.i][0] < len(receivers):
                    batch[t.i] = (len(receivers), span)
    return batch

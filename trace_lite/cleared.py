"""«Похоже на тревогу, но не отмечено»: честные ситуации, которые система узнала.

Показывает аналитику, что именно не попало в список и почему, чтобы это решение тоже
можно было проверить.
"""

from __future__ import annotations

from dataclasses import dataclass

import pandas as pd

from .accounts import TAG_PAYER
from .context import plural
from .engine import Analysis
from .rules import YOUNG_DAYS
from .scoring import HIGH, MEDIUM


ACCOUNTS = ("счёт", "счёта", "счетов")
OPERATIONS = ("операция", "операции", "операций")
FORWARDING = {"transit", "transit_in", "chain", "cycle", "split_merge", "collector_out"}


@dataclass(frozen=True)
class Cleared:
    title: str
    found: str  # сколько таких счетов или операций
    why: str
    operations: pd.DataFrame


def _kept(table: pd.DataFrame, gathered: pd.DataFrame, account: str) -> bool:
    """За сутки после сбора со счёта ушло меньше пятой части собранного."""
    came = gathered[gathered["receiver_account"] == account]
    last = came["timestamp"].max()
    sent = table[(table["sender_account"] == account)
                 & (table["timestamp"] >= came["timestamp"].min())
                 & (table["timestamp"] <= last + pd.Timedelta(hours=24))]
    return sent["amount"].sum() < 0.2 * came["amount"].sum()


def cleared(analysis: Analysis) -> list[Cleared]:
    table = analysis.transactions
    calm = table[table["risk_score"] < HIGH]
    has = {rule: calm["rules"].map(lambda r, rule=rule: rule in r)
           for rule in ("amount_spike", "night")}
    to_shop = calm["receiver_account"].isin(analysis.merchants)
    accounts = analysis.accounts
    payers = set(accounts.loc[accounts["tags"].map(lambda t: TAG_PAYER in t), "account"])
    young = calm["sender_account_age_days"].between(0, YOUNG_DAYS - 1)

    # Складчина: за день от четырёх и более людей, и дальше эти деньги не ушли.
    people = calm[~to_shop]
    day = [people["receiver_account"], people["timestamp"].dt.normalize()]
    gathered = people[people.groupby(day)["sender_account"].transform("nunique") >= 4]
    forwarded = table["rules"].map(lambda r: "collector_forwarded" in r)
    collectors = table.loc[forwarded, "receiver_account"]
    gathered = gathered[~gathered["receiver_account"].isin(collectors)]
    # Проверяем слова «деньги дальше не ушли» по самим операциям, а не по сработавшим правилам.
    gathered = gathered[gathered["receiver_account"].map(
        lambda account: _kept(table, gathered, account)).astype(bool)]
    forwards = calm["rules"].map(lambda r: bool(FORWARDING & set(r)))
    usual_new = young & (calm["risk_score"] < MEDIUM) & ~forwards
    groups = [
        ("Магазины и сервисы", calm[to_shop], "receiver_account", ACCOUNTS,
         "Много разных плательщиков день за днём, а сам счёт никому не платит (разве что мелкие "
         "возвраты): это торговля, а не сбор денег."),
        ("Покупки выше обычного", calm[to_shop & has["amount_spike"]], None, OPERATIONS,
         "Сумма необычна для клиента, но получатель торговый счёт. Оценка ниже 70: посмотреть "
         "можно, срочности нет."),
        ("Зарплатные выплаты", calm[calm["sender_account"].isin(payers)], "sender_account",
         ("плательщик", "плательщика", "плательщиков"),
         "Много переводов подряд, но днём, разным людям и без крупных поступлений перед этим."),
        ("Сборы в складчину", gathered, "receiver_account", ACCOUNTS,
         "Много отправителей, но суммы небольшие, и за сутки деньги дальше не ушли."),
        ("Новые счета без других признаков", calm[usual_new], "sender_account", ACCOUNTS,
         "Сам по себе возраст счёта ничего не значит: сильных признаков нет, полученные деньги "
         "дальше не пересылали."),
        ("Ночные покупки", calm[has["night"] & to_shop], None, OPERATIONS,
         "Покупка ночью без других признаков остаётся с низкой оценкой."),
    ]
    result = []
    for title, operations, by, unit, why in groups:
        if len(operations):
            count = operations[by].nunique() if by else len(operations)
            found = f"{count} {plural(count, *unit)}"
            if by:
                found += f", {len(operations)} {plural(len(operations), *OPERATIONS)}"
            result.append(Cleared(title, found, why, operations))
    return result

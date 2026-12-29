"""Что лежит в файле: все колонки CSV в цифрах. Одни и те же сводки в приложении и на сайте."""

from __future__ import annotations

import pandas as pd

from .engine import Analysis
from .rules import YOUNG_DAYS
from .scoring import HIGH

CHANNELS = {"mobile": "приложение", "web": "сайт", "card": "карта", "atm": "банкомат"}
UNKNOWN = "не указан"


def channel_name(value: str) -> str:
    return CHANNELS.get(value, value) or UNKNOWN


def _breakdown(table: pd.DataFrame, key: pd.Series, name: str) -> pd.DataFrame:
    """Операций, сумма и сколько из них высокого риска по каждому значению."""
    grouped = table.assign(high=table["risk_score"] >= HIGH).groupby(key.rename(name), sort=False)
    result = grouped.agg(operations=("amount", "size"), amount=("amount", "sum"),
                         high=("high", "sum"))
    return result.reset_index()


def by_channel(analysis: Analysis) -> pd.DataFrame:
    table = analysis.transactions
    return _breakdown(table, table["channel"].map(channel_name), "name").sort_values(
        ["operations", "name"], ascending=[False, True], ignore_index=True)


def by_city(analysis: Analysis) -> pd.DataFrame:
    table = analysis.transactions
    return _breakdown(table, table["city"].where(table["city"] != "", UNKNOWN), "name"
                      ).sort_values(["operations", "name"], ascending=[False, True],
                                    ignore_index=True)


def by_hour(analysis: Analysis) -> pd.DataFrame:
    """Все 24 часа, даже пустые."""
    table = analysis.transactions
    hours = _breakdown(table, table["timestamp"].dt.hour, "name").set_index("name")
    return hours.reindex(range(24), fill_value=0).rename_axis("name").reset_index()


AGES = ((0, YOUNG_DAYS, f"до {YOUNG_DAYS} дней"), (YOUNG_DAYS, 180, "1–6 месяцев"),
        (180, 365, "6–12 месяцев"), (365, 10**9, "больше года"))


def by_age(analysis: Analysis) -> pd.DataFrame:
    """Возраст счёта отправителя на момент операции."""
    table = analysis.transactions
    age = table["sender_account_age_days"]
    names = pd.Series(UNKNOWN, index=table.index)
    for low, high, title in AGES:
        names[(age >= low) & (age < high)] = title
    order = [title for _, _, title in AGES] + [UNKNOWN]
    found = _breakdown(table, names, "name").set_index("name")
    return found.reindex([n for n in order if n in found.index]).reset_index()


def file_facts(analysis: Analysis) -> dict:
    table = analysis.transactions
    senders, receivers = set(table["sender_account"]), set(table["receiver_account"])
    return {
        "operations": len(table), "accounts": len(senders | receivers),
        "senders": len(senders), "receivers": len(receivers),
        "total": float(table["amount"].sum()), "mean": float(table["amount"].mean()),
        "median": float(table["amount"].median()), "high": int((table["risk_score"] >= HIGH).sum()),
        "start": table["timestamp"].min(), "end": table["timestamp"].max(),
    }

"""Данные: проверка файла, все операции с фильтрами и сводка по каждой колонке CSV."""

from __future__ import annotations

from math import ceil, floor

import pandas as pd
import streamlit as st

from trace_lite import Analysis, LoadResult, figures
from trace_lite.context import money, plural
from trace_lite.rules import RULES
from trace_lite.scoring import HIGH, MEDIUM
from trace_lite.summary import (AGES, UNKNOWN, by_age, by_channel, by_city, by_hour,
                                channel_name, file_facts)

from .common import chart, file_notes, find, show_table, transactions_view
from .widgets import breakdown, text_table

AMOUNTS = ((0, 5_000, "до 5 тыс. ₸"), (5_000, 10_000, "5-10 тыс. ₸"),
           (10_000, 20_000, "10-20 тыс. ₸"), (20_000, 50_000, "20-50 тыс. ₸"),
           (50_000, 100_000, "50-100 тыс. ₸"), (100_000, 500_000, "100-500 тыс. ₸"),
           (500_000, 1_000_000, "0,5-1 млн ₸"), (1_000_000, float("inf"), "от 1 млн ₸"))
MAX_CITIES = 12  # длиннее список не прочитать, остальное одной строкой


def render(loaded: LoadResult, analysis: Analysis) -> None:
    facts = file_facts(analysis)
    if not loaded.warnings and not analysis.warnings:
        st.success("Файл проверен: все колонки на месте, ошибочных строк нет.")
    for warning in sum(file_notes(loaded, analysis), []):
        st.warning(warning)
    if len(loaded.skipped):
        show_table(loaded.skipped)

    cards = {
        "Транзакций": f"{facts['operations']}", "Уникальных счетов": f"{facts['accounts']}",
        "Общая сумма": money(facts["total"]), "Высокий риск, 70+": f"{facts['high']}",
    }
    for column, (label, value) in zip(st.columns(4), cards.items()):
        column.metric(label, value, border=True)

    operations, columns, charts = st.tabs(
        ["Операции", "Колонки файла", "Риск и активность"])
    with operations:
        all_operations(analysis)
    with columns:
        column_summary(analysis, facts)
    with charts:
        risk_and_activity(analysis)


def all_operations(analysis: Analysis) -> None:
    """Таблица всех операций; фильтр есть по каждой колонке CSV."""
    table = analysis.transactions
    first = st.columns([2, 1, 1])
    search = first[0].text_input("Номер операции или счёта", key="data_search",
                                 placeholder="например, T000803 или ACC0223")
    low, top = first[1].slider("Оценка риска", 0, 100, (0, 100))
    period = first[2].date_input(
        "Даты", (table["timestamp"].min().date(), table["timestamp"].max().date()),
        format="DD.MM.YYYY")

    second = st.columns(4)
    amount_from = second[0].number_input("Сумма от, ₸", 0, value=floor(table["amount"].min()),
                                         step=1000)
    amount_to = second[1].number_input("Сумма до, ₸", 0, value=ceil(table["amount"].max()),
                                       step=1000)
    hours = second[2].slider("Час суток", 0, 23, (0, 23))
    ages = second[3].multiselect("Возраст счёта отправителя", [title for *_, title in AGES],
                                 placeholder="любой", key="data_age")

    third = st.columns(4)
    picked = {
        "sender_account": third[0].multiselect(
            "Отправитель", sorted(set(table["sender_account"])), placeholder="все"),
        "receiver_account": third[1].multiselect(
            "Получатель", sorted(set(table["receiver_account"])), placeholder="все"),
        "channel": third[2].multiselect("Канал", sorted(set(table["channel"]) - {""}),
                                        placeholder="все", format_func=channel_name),
        "city": third[3].multiselect("Город", sorted(set(table["city"]) - {""}),
                                     placeholder="все"),
    }

    days = table["sender_account_age_days"]
    mask = (table["risk_score"].between(low, top)
            & table["amount"].between(amount_from, amount_to)
            & table["timestamp"].dt.hour.between(*hours))
    if len(period) == 2:
        mask &= table["timestamp"].dt.date.between(*period)
    for column, values in picked.items():
        if values:
            mask &= table[column].isin(values)
    if ages:
        limits = [(start, end) for start, end, title in AGES if title in ages]
        mask &= pd.concat([(days >= a) & (days < b) for a, b in limits], axis=1).any(axis=1)
    found = find(table, search)
    if found is not None:
        mask &= table.index.isin(found.index)

    shown = table[mask].sort_values(["timestamp", "transaction_id"])
    st.markdown(f"Показано операций: **{len(shown)}** из {len(table)}, на сумму "
                f"{money(shown['amount'].sum())}. Нажмите на заголовок колонки, чтобы "
                "отсортировать.")
    view = transactions_view(shown)
    view.insert(5, "Канал", shown["channel"].map(channel_name))
    view.insert(6, "Город", shown["city"])
    view.insert(7, "Счёту, дней", days[mask].where(days >= 0))
    show_table(view, height=560, column_config={
        "Время": st.column_config.DatetimeColumn(format="DD.MM.YYYY HH:mm:ss"),
        "Счёту, дней": st.column_config.NumberColumn(
            help="Возраст счёта отправителя на момент операции."),
    })


def by_amount(analysis: Analysis) -> pd.DataFrame:
    table = analysis.transactions
    rows = []
    for low, top, title in AMOUNTS:
        part = table[(table["amount"] >= low) & (table["amount"] < top)]
        rows.append({"name": title, "operations": len(part), "amount": part["amount"].sum(),
                     "high": int((part["risk_score"] >= HIGH).sum())})
    return pd.DataFrame(rows)


def shorten(table: pd.DataFrame, limit: int = MAX_CITIES) -> pd.DataFrame:
    """Первые строки сводки, остальные сложены в одну."""
    if len(table) <= limit:
        return table
    rest = table.iloc[limit - 1:]
    return pd.concat([table.iloc[:limit - 1], pd.DataFrame([{
        "name": f"ещё {len(rest)}", "operations": rest["operations"].sum(),
        "amount": rest["amount"].sum(), "high": rest["high"].sum()}])], ignore_index=True)


def file_columns(analysis: Analysis, facts: dict) -> pd.DataFrame:
    """Восемь колонок CSV: что значит каждая и что в ней лежит."""
    table = analysis.transactions
    absent = "нет в файле"

    def names(column: str, word: tuple[str, str, str], label=str) -> str:
        counts = table.loc[table[column] != "", column].value_counts()
        if counts.empty:
            return absent
        listed = ", ".join(label(v) for v in counts.index[:4])
        return (f"{len(counts)} {plural(len(counts), *word)}: {listed}"
                + (" и другие" if len(counts) > 4 else ""))

    days = table.loc[table["sender_account_age_days"] >= 0, "sender_account_age_days"]
    accounts = ("счёт", "счёта", "счетов")
    count = len(table)
    rows = [
        ("transaction_id", "номер операции",
         f"{count} {plural(count, 'разный номер', 'разных номера', 'разных номеров')}"),
        ("timestamp", "дата и время",
         f"с {facts['start']:%d.%m.%Y %H:%M} по {facts['end']:%d.%m.%Y %H:%M}"),
        ("sender_account", "счёт отправителя",
         f"{facts['senders']} {plural(facts['senders'], *accounts)}"),
        ("receiver_account", "счёт получателя",
         f"{facts['receivers']} {plural(facts['receivers'], *accounts)}"),
        ("amount", "сумма в тенге",
         f"от {money(table['amount'].min())} до {money(table['amount'].max())}, средняя "
         f"{money(facts['mean'])}, половина операций не больше {money(facts['median'])}"),
        ("channel", "канал", names("channel", ("канал", "канала", "каналов"), channel_name)),
        ("city", "город", names("city", ("город", "города", "городов"))),
        ("sender_account_age_days", "сколько дней счёту отправителя",
         f"от {days.min()} до {days.max()} {plural(days.max(), 'дня', 'дней', 'дней')}"
         if len(days) else absent),
    ]
    return pd.DataFrame(rows, columns=["Колонка", "Что это", "Что в файле"])


def column_summary(analysis: Analysis, facts: dict) -> None:
    text_table(file_columns(analysis, facts))
    st.info("Город, канал и возраст счёта сами по себе высокий риск не дают: без необычного "
            f"поведения оценка не поднимется выше {HIGH - 1}. Большое число в строке значит "
            "только, что там больше операций.", icon=":material/balance:")
    st.caption(f"Полоска показывает число операций, столбец «{HIGH}+» сколько из них "
               "высокого риска.")

    left, right = st.columns(2, gap="medium")
    for column, title, table in ((left, "Канал", by_channel(analysis)),
                                 (left, "Возраст счёта", by_age(analysis)),
                                 (right, "Город", shorten(by_city(analysis)))):
        with column:
            if list(table["name"]) == [UNKNOWN]:
                st.markdown(f"**{title}:** в файле не указан, сводки нет.")
            else:
                breakdown(title, table)
    breakdown("Сумма перевода", by_amount(analysis))

    hours = by_hour(analysis)
    names = [f"{hour:02d}" for hour in hours["name"]]
    figure = figures.activity_by_day(names, hours["operations"] - hours["high"], hours["high"])
    for trace, level in zip(figure.data, ("низкий и средний", "высокий риск")):
        trace.hovertemplate = f"%{{x}}:00-%{{x}}:59, операций: %{{y}}<extra>{level}</extra>"
    figure.update_xaxes(type="category", tickangle=0)
    chart("Час суток", figure, pd.DataFrame({
        "час": [f"{name}:00" for name in names], "операций": hours["operations"],
        "сумма, ₸": hours["amount"].round().astype("int64"), "из них 70+": hours["high"]}),
        "c_hours")


def risk_and_activity(analysis: Analysis) -> None:
    table, accounts = analysis.transactions, analysis.accounts
    levels = ["высокий", "средний", "низкий"]
    counts = [int((table["level"] == x).sum()) for x in levels]
    limits = (f"{HIGH}-100", f"{MEDIUM}-{HIGH - 1}", f"0-{MEDIUM - 1}")
    chart("Операции по уровню риска", figures.bars(
        [f"{x} ({span})" for x, span in zip(levels, limits)], counts,
        colors=[figures.RISK_COLORS[x] for x in levels], height=140),
        pd.DataFrame({"уровень": levels, "операций": counts}), "c_levels")

    left, right = st.columns(2, gap="large")
    with left:
        busiest = accounts.sort_values(["tx_count", "account"], ascending=[False, True]).head(10)
        chart("Самые активные счета", figures.bars(
            list(busiest["account"]), list(busiest["tx_count"]), height=340),
            busiest[["account", "tx_count", "role", "risk_score"]].rename(columns={
                "account": "счёт", "tx_count": "операций", "role": "роль",
                "risk_score": "риск"}), "c_busy")
    with right:
        risky = table.loc[table["risk_score"] >= HIGH, "rules"].explode()
        found = risky[risky != "ml_anomaly"].value_counts().head(10)
        titles = [RULES[r].title for r in found.index]
        if titles:
            chart("Что найдено в операциях высокого риска", figures.bars(
                titles, [int(v) for v in found], height=340),
                pd.DataFrame({"признак": titles, "операций": found.values}), "c_patterns")

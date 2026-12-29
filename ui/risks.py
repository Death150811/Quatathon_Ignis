"""Риски: слева список операций по убыванию оценки, справа карточка выбранной."""

from __future__ import annotations

import pandas as pd
import streamlit as st

from trace_lite import Analysis
from trace_lite.cases import build_cases
from trace_lite.context import money
from trace_lite.rules import INNOCENT, RULES
from trace_lite.scoring import HIGH, MEDIUM
from trace_lite.summary import UNKNOWN, channel_name

from .common import (TALL_ROW, age, brief, find, fit, go_to, picked_row, plain,
                     review_button, show_table, transactions_view)
from .widgets import heading, pairs, score_build

FILTERS = {"Высокий, 70+": HIGH, "Все от 40": MEDIUM, "Все": 0}


def card(analysis: Analysis, row: pd.Series) -> None:
    tid = row["transaction_id"]
    heading(tid, int(row["risk_score"]))
    st.markdown(f"**{plain(row['sender_account'])} → {plain(row['receiver_account'])}**, "
                f"{money(row['amount'])}")
    pairs([("Время", f"{row['timestamp']:%d.%m.%Y %H:%M:%S}"),
           ("Канал", channel_name(row["channel"])), ("Город", row["city"] or UNKNOWN),
           ("Возраст счёта отправителя", age(row["sender_account_age_days"]))])
    st.markdown("#### Почему такая оценка")
    st.markdown("\n".join(f"- {plain(reason)}" for reason in row["reasons"]))
    for note in row["notes"]:
        st.info(f"Смягчающее обстоятельство: {note}")
    review_button("операция", tid, int(row["risk_score"]), key=f"review_{tid}", main=True)
    case = next((c for c in build_cases(analysis) if tid in c.tids), None)
    if case:
        st.button(f"Открыть дело {case.number}: {case.title}", on_click=go_to, args=("Дела",),
                  kwargs={"selected_case": case.number}, width="stretch")

    signals = analysis.signals[tid]
    if signals:
        st.markdown("#### Как сложилась оценка")
        score_build(signals, int(row["risk_score"]), row["reasons"])
    excuses = [INNOCENT[s.rule] for s in signals if s.rule in INNOCENT]
    if excuses and row["risk_score"] >= MEDIUM:
        st.markdown("#### Возможные обычные объяснения")
        st.markdown("\n".join(f"- {text}" for text in list(dict.fromkeys(excuses))[:3]))

    for side in ("sender_account", "receiver_account"):
        st.button(f"Открыть счёт {row[side]}", on_click=go_to, args=("Счета",),
                  key=f"open_{side}", kwargs={"selected_account": row[side]}, width="stretch")
    st.button("Показать отправителя на графе", on_click=go_to, args=("Граф",),
              kwargs={"selected_account": row["sender_account"],
                      "graph_view": "Соседи счёта"}, width="stretch")

    if signals:
        with st.expander("Все сработавшие признаки"):
            show_table(pd.DataFrame({
                "признак": [RULES[s.rule].title for s in signals],
                "вклад": [round(100 * s.contribution) for s in signals],
                "пояснение": [s.text for s in signals],
            }), column_config={"пояснение": st.column_config.TextColumn(width="large")})
    related = {t for s in signals for t in s.related} - {tid}
    if related:
        with st.expander(f"Связанные операции ({len(related)})"):
            table = analysis.transactions
            show_table(transactions_view(
                table[table["transaction_id"].isin(related)].sort_values("timestamp")
            )[["Операция", "Риск", "Отправитель", "Получатель", "Сумма, ₸"]])


def render(analysis: Analysis) -> None:
    table = analysis.by_risk()
    left, right = st.columns([13, 7], vertical_alignment="bottom", gap="medium")
    threshold = left.segmented_control("Уровень риска", list(FILTERS), default="Высокий, 70+",
                                       key="risk_filter") or "Высокий, 70+"
    search = right.text_input("Поиск по номеру операции или счёта",
                              placeholder="например, T000803 или ACC0223", key="risk_search")
    # Поиск идёт по всем операциям: фильтр уровня не мешает найти нужную.
    found = find(table, search)
    shown = table[table["risk_score"] >= FILTERS[threshold]] if found is None else found
    if len(shown) == 0:
        st.info("Ничего не найдено. Поиск идёт по номерам операций и счетов."
                if found is not None else "Операций с такой оценкой в файле нет.")
        return

    listing, details = st.columns([13, 7], gap="medium")
    with listing:
        st.markdown(f"Операций: **{len(shown)}**" + (" по всему файлу" if found is not None else "")
                    + ", по убыванию риска. Нажмите на любую, чтобы открыть.")
        view = transactions_view(shown)
        view["Отправитель"] = view["Отправитель"].map(brief)
        view["Получатель"] = view["Получатель"].map(brief)
        view["Главная причина"] = shown["reasons"].str[0].map(lambda text: fit(text, 62))
        event = show_table(
            view[["Риск", "Операция", "Отправитель", "Получатель", "Сумма, ₸",
                  "Главная причина"]],
            height=min(632, 38 + TALL_ROW * len(shown)), row_height=TALL_ROW,
            on_select="rerun", selection_mode="single-cell",
            column_config={"Главная причина": st.column_config.TextColumn(width=195)},
            key=f"risk_table_{threshold}_{search}")
    with details, st.container(border=True):
        card(analysis, shown.iloc[picked_row(event) or 0])

"""Обзор: с чего начать, что похоже на тревогу и сколько операций было каждый день."""

from __future__ import annotations

import pandas as pd
import streamlit as st

from trace_lite import Analysis, LoadResult, figures
from trace_lite.accounts import MIDDLE
from trace_lite.cases import build_cases
from trace_lite.cleared import cleared
from trace_lite.context import money, plural
from trace_lite.scoring import HIGH

from .cases import REPLAY_AT_ONCE, case_queue
from .common import chart, file_notes, go_to, show_table, transactions_view
from .forecast import hurry
from .quality import summary_line
from .widgets import fact_list


def big_money(value: float) -> str:
    if value >= 1_000_000:
        return f"{value / 1e6:.1f} млн ₸".replace(".", ",")
    return f"{value:,.0f} ₸".replace(",", " ")


def render(loaded: LoadResult, analysis: Analysis) -> None:
    table, accounts = analysis.transactions, analysis.accounts
    high = int((table["risk_score"] >= HIGH).sum())
    cases = build_cases(analysis)

    if len(loaded.skipped):
        left, right = st.columns([5, 1], vertical_alignment="center")
        left.warning(f"Строк с ошибками: {len(loaded.skipped)}. Они не участвуют в анализе.",
                     icon=":material/warning:")
        right.button("Показать", on_click=go_to, args=("Данные",), width="stretch")
    whole = (f"В файле **{len(table)} {plural(len(table), 'операция', 'операции', 'операций')}** "
             f"между **{len(accounts)} {plural(len(accounts), 'счётом', 'счетами', 'счетами')}** "
             f"на общую сумму **{money(table['amount'].sum())}**.")
    if high:
        found = f"{len(cases)} {plural(len(cases), 'дело', 'дела', 'дел')}"
        risky = f"{high} {plural(high, 'операции', 'операций', 'операций')}"
        st.markdown(f"{whole} Высокий риск у **{risky}**. Из них собрано **{found}**: разбирать "
                    "нужно схемы, а не отдельные строки.")
    else:
        st.markdown(f"{whole} Операций высокого риска нет.")
    for warning in file_notes(loaded, analysis)[0]:
        st.caption(f":material/info: {warning}")

    with st.container(key="kpis"):
        row = st.columns(5)
        row[0].metric("Дел для проверки", len(cases), border=True,
                      help="В одно дело собраны связанные операции с оценкой 70 и выше. Всего в "
                           f"этих схемах {big_money(sum(c.amount for c in cases))}: пересылки "
                           "одних и тех же денег дважды не считаются.")
        row[1].metric("Операций высокого риска", high, border=True,
                      help="Операции с оценкой 70 и выше. Их стоит проверить первыми, вероятность "
                           "мошенничества оценка не показывает.")
        row[2].metric("Возможных посредников", int((accounts["role"] == MIDDLE).sum()),
                      border=True, help="Счета, которые быстро пересылали полученные деньги "
                                        "дальше.")
        row[3].metric("Объём переводов", big_money(table["amount"].sum()), border=True)
        row[4].metric("Счетов в файле", len(accounts), border=True)

    summary_line(loaded, analysis)
    hurry_line(analysis)
    st.header("С чего начать")
    case_queue(analysis, limit=5)

    not_flagged(analysis)

    daily_chart(analysis)


def hurry_line(analysis: Analysis) -> None:
    """Сколько есть времени: одна фраза и переход в «Прогноз»."""
    if len(analysis.transactions) > REPLAY_AT_ONCE or not (share := hurry(analysis)):
        return
    with st.container(key="hurry"):
        left, right = st.columns([5, 1], vertical_alignment="center")
        left.html(f'<p class="tl-hurry"><strong>{share}</strong> уходит со счёта такая доля '
                  'крупных подозрительных сумм. Сколько денег можно успеть остановить звонком, '
                  'показано в «Прогнозе».</p>')
        right.button("Что можно успеть", on_click=go_to, args=("Прогноз",), type="primary",
                     width="stretch", key="hurry_open")


def not_flagged(analysis: Analysis) -> None:
    groups = cleared(analysis)
    if not groups:
        return
    st.header("Похоже на тревогу, но не отмечено")
    st.markdown("Эти операции простое правило могло бы принять за подозрительные. Система их "
                "узнала и не подняла в высокий риск.")
    fact_list([(g.title, g.found, g.why) for g in groups])
    with st.expander("Проверить это решение по операциям"):
        title = st.selectbox("Группа", [g.title for g in groups], key="cleared_group")
        picked = next(g for g in groups if g.title == title)
        show_table(transactions_view(picked.operations.sort_values("amount", ascending=False)),
                   height=320)


def daily_chart(analysis: Analysis) -> None:
    table = analysis.transactions
    daily = pd.DataFrame({
        "день": table["timestamp"].dt.normalize(),
        "низкий и средний": table["risk_score"] < HIGH,
        "высокий риск": table["risk_score"] >= HIGH,
    }).groupby("день").sum().reset_index()
    chart("Операции по дням", figures.activity_by_day(
        daily["день"], daily["низкий и средний"], daily["высокий риск"]),
        daily.assign(день=daily["день"].dt.strftime("%d.%m.%Y")), "c_days")
    st.button("Все операции и колонки файла", on_click=go_to, args=("Данные",))

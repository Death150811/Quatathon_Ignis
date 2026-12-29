"""Счета: слева список по убыванию оценки, справа карточка, ниже вопросы и история."""

from __future__ import annotations

import pandas as pd
import streamlit as st

from trace_lite import Analysis
from trace_lite.accounts import TAG_VICTIM
from trace_lite.cases import build_cases
from trace_lite.context import money
from trace_lite.notes import DRAFT_LABEL, VICTIM_NOTE, account_note, account_operations
from trace_lite.scoring import MEDIUM

from . import assistant
from .common import (TALL_ROW, age, brief, fit, go_to, picked_row, plain, review_button,
                     show_table, transactions_view)
from .crypto import wallet_note
from .widgets import heading, numbers


def accounts_view(accounts: pd.DataFrame) -> pd.DataFrame:
    return pd.DataFrame({
        "Риск": accounts["risk_score"],
        "Счёт": accounts["account"].map(brief),
        "Роль": accounts["role"],
        "Причины": accounts["reasons"].map("; ".join).map(lambda text: fit(text, 108)),
        "Операций": accounts["tx_count"],
        "Получено, ₸": accounts["received_sum"].round().astype("int64"),
        "Отправлено, ₸": accounts["sent_sum"].round().astype("int64"),
        "Связан со счетами": accounts["counterparties"],
        "Метки": accounts["tags"].map(", ".join),
    })


def profile(analysis: Analysis, account: str) -> None:
    row = analysis.accounts.set_index("account").loc[account]
    heading(account, int(row["risk_score"]))
    facts = [f"Роль: **{row['role'].lower()}**"]
    if row["tags"]:
        facts.append(", ".join(row["tags"]))
    if not pd.isna(row["age_days"]):
        facts.append(f"счёту {age(row['age_days'])}")
    st.markdown(", ".join(facts) + ".")
    if TAG_VICTIM in row["tags"]:
        st.info(VICTIM_NOTE, icon=":material/support:")

    st.markdown("#### Почему такая оценка")
    st.markdown("\n".join(f"- {plain(reason)}" for reason in row["reasons"]))

    numbers(Получено=money(row["received_sum"]), Отправлено=money(row["sent_sum"]))
    st.caption(f"Операций: {int(row['tx_count'])}, связан со счетами: "
               f"{int(row['counterparties'])}.")
    review_button("счёт", account, int(row["risk_score"]), key=f"review_{account}", main=True)
    case = next((c for c in build_cases(analysis) if account in c.accounts), None)
    if case:
        st.button(f"Открыть дело {case.number}: {case.title}", on_click=go_to, args=("Дела",),
                  kwargs={"selected_case": case.number}, width="stretch")
    left, right = st.columns(2)
    left.button("На графе", on_click=go_to, args=("Граф",),
                kwargs={"selected_account": account, "graph_view": "Соседи счёта"},
                width="stretch")
    right.button("Отчёт PDF, CSV", on_click=go_to, args=("Экспорт",),
                 kwargs={"selected_account": account}, width="stretch")
    if row["components"]:
        with st.expander("Из чего складывается оценка"):
            show_table(pd.DataFrame({
                "часть": list(row["components"]),
                "вклад": [round(100 * v) for v in row["components"].values()]}))


def render(analysis: Analysis) -> None:
    accounts = analysis.accounts
    names = list(accounts["account"])
    if st.session_state.get("selected_account") not in names:
        st.session_state["selected_account"] = names[0]
    left, right = st.columns([13, 7], gap="medium", vertical_alignment="bottom")
    with left:
        only_risky = st.toggle("Только средний и высокий риск", value=True, key="accounts_risky")
    shown = accounts[accounts["risk_score"] >= MEDIUM] if only_risky else accounts

    listing, details = st.columns([13, 7], gap="medium")
    with listing:
        st.markdown(f"Счетов: **{len(shown)}** из {len(accounts)}. Нажмите на строку или "
                    "выберите счёт по номеру.")
        event = show_table(accounts_view(shown), height=632, row_height=TALL_ROW, on_select="rerun",
                           selection_mode="single-cell",
                           key=f"account_table_{only_risky}",
                           column_config={"Причины": st.column_config.TextColumn(width=330)})
    # Клик по строке меняет выбранный счёт; список справа позволяет найти любой.
    picked = picked_row(event)
    clicked = None if picked is None else shown.iloc[picked]["account"]
    if clicked and clicked != st.session_state.get("clicked_account"):
        st.session_state["selected_account"] = clicked
    st.session_state["clicked_account"] = clicked
    account = right.selectbox("Счёт", names, key="selected_account")
    with details, st.container(border=True):
        profile(analysis, account)

    wallet_note(analysis, [account])
    ask_tab, note_tab, history_tab = st.tabs(
        ["Спросить о счёте", "Справка", "История операций"])
    with ask_tab:
        assistant.render(analysis, account)
    with note_tab:
        st.caption(DRAFT_LABEL)
        for section, items in account_note(analysis, account).items():
            st.markdown(f"**{section}**")
            st.markdown("\n".join(f"- {item}" for item in items))
    with history_tab:
        show_table(transactions_view(account_operations(analysis, account)))

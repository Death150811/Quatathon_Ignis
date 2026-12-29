"""Помощник: вопрос обычными словами, ответ из открытого файла, без интернета и модели."""

from __future__ import annotations

from html import escape

import streamlit as st

from trace_lite import Analysis
from trace_lite.assistant import QUESTIONS, answer
from trace_lite.cases import build_cases
from trace_lite.command import EXAMPLES, Reply, reply
from trace_lite.learning import hint

from .accounts import accounts_view
from .cases import case_row
from .common import decisions, go_to, plain, show_table, transactions_view

ROWS = 50


def suggest() -> None:
    picked = st.pills("Например", EXAMPLES, key="ask_example")
    if picked and picked != st.session_state.get("asked"):
        st.session_state["asked"] = picked
        st.rerun()


def render(analysis: Analysis) -> None:
    st.markdown("Спросите о переводах обычными словами. Ответ считается по открытому файлу, "
                "интернет и языковая модель не нужны.")
    typed = st.container().chat_input("Например: куда ушли деньги с ACC0207?", key="ask_text")
    if typed:
        st.session_state["asked"] = typed
        st.session_state["ask_example"] = None
    suggest()
    asked = st.session_state.get("asked")
    if not asked:
        st.caption("Помощник понимает номера счетов и операций, суммы, даты, время суток, города, "
                   "каналы, роли, уровни риска и виды схем. Если чего-то не понял, так и напишет.")
        return
    with st.container(border=True):
        st.caption(f"Вы спросили: {plain(asked)}")
        show(analysis, reply(analysis, asked, decisions(build_cases(analysis))))


def show(analysis: Analysis, found: Reply) -> None:
    chips = [f"<span>{escape(x)}</span>" for x in found.understood]
    chips += [f'<span class="tl-odd">не понял: {escape(x)}</span>' for x in found.unknown]
    if chips:
        st.html(f'<div class="tl-chips">{"".join(chips)}</div>')
    if found.view == "help":
        st.markdown("#### Такой вопрос я пока не понимаю")
        st.markdown("Попробуйте один из примеров выше.")
        return
    if found.view in ("forecast", "method"):
        page = "Прогноз" if found.view == "forecast" else "Методология"
        st.markdown(f"#### Ответ в разделе «{page}»")
        st.button("Открыть", type="primary", on_click=go_to, args=(page,), key="ask_page")
        return
    st.markdown(f"#### {plain(found.text)}")
    SHOW[found.view](analysis, found)
    if len(found.ids) > ROWS:
        st.caption(f"Показаны первые {ROWS} из {len(found.ids)}.")


def _operations(analysis: Analysis, found: Reply) -> None:
    table = analysis.transactions.set_index("transaction_id", drop=False).loc[found.ids]
    if len(table):
        show_table(transactions_view(table.head(ROWS)))


def _accounts(analysis: Analysis, found: Reply) -> None:
    table = analysis.accounts.set_index("account", drop=False).loc[found.ids]
    if len(table):
        show_table(accounts_view(table.head(ROWS)))


def _cases(analysis: Analysis, found: Reply) -> None:
    cases = build_cases(analysis)
    decided = decisions(cases)
    for number in found.ids[:ROWS]:
        case_row(cases[number - 1], hint(analysis, cases[number - 1], decided).text)


def _operation(analysis: Analysis, found: Reply) -> None:
    tid = found.ids[0]
    left, right = st.columns(2)
    left.button("Открыть операцию", type="primary", width="stretch", on_click=go_to,
                args=("Риски",), kwargs={"risk_filter": "Все", "risk_search": tid}, key="ask_tx")
    case = next((c for c in build_cases(analysis) if tid in c.tids), None)
    if case:
        right.button(f"Дело {case.number}: {case.title}", width="stretch", on_click=go_to,
                     args=("Дела",), kwargs={"selected_case": case.number}, key="ask_case")


def _account(analysis: Analysis, found: Reply) -> None:
    account = found.ids[0]
    left, right = st.columns(2)
    left.button("Открыть счёт", type="primary", width="stretch", on_click=go_to, args=("Счета",),
                kwargs={"selected_account": account}, key="ask_account")
    right.button("Соседи на графе", width="stretch", on_click=go_to, args=("Граф",),
                 kwargs={"selected_account": account, "graph_view": "Соседи счёта"},
                 key="ask_graph")
    st.markdown(f"**{QUESTIONS[found.question]}**")
    st.markdown("\n".join(f"- {line}".replace("[", "\\[")
                          for line in answer(analysis, account, found.question)))


SHOW = {"operations": _operations, "accounts": _accounts, "cases": _cases, "case": _cases,
        "operation": _operation, "account": _account}

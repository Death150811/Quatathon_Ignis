"""«Объясни этот счёт»: ответы на вопросы и, по желанию, черновик от Claude API."""

from __future__ import annotations

import os

import streamlit as st

from trace_lite import Analysis
from trace_lite.assistant import QUESTIONS, answer
from trace_lite.llm import DEFAULT_QUESTION, LLMUnavailable, ask, build_payload

from .common import show_table, transactions_view


def render(analysis: Analysis, account: str) -> None:
    st.caption("Ответы собраны из результатов анализа, без интернета. В квадратных скобках — "
               "номера операций.")
    question = st.pills("Вопрос", list(QUESTIONS), format_func=QUESTIONS.get, default="money",
                        key="assistant_question", label_visibility="collapsed") or "money"
    # Квадратные скобки экранируем: иначе markdown примет их за ссылку.
    st.markdown("\n".join(f"- {line}".replace("[", "\\[")
                          for line in answer(analysis, account, question)))
    external(analysis, account)


def external(analysis: Analysis, account: str) -> None:
    with st.expander("Спросить Claude (внешняя модель, необязательно)"):
        # Запрос собирается только по желанию: на большом файле это заметная работа.
        if not st.toggle("Подготовить запрос", key="llm_prepare"):
            st.caption("Без этого всё выше работает на вашем компьютере, без интернета.")
            return
        payload = build_payload(analysis, account)
        st.markdown("Наружу уходят только посчитанные признаки и номера операций: без сумм, "
                    "номеров счетов и названий городов. Вместо счетов и городов стоят обозначения "
                    "(SUBJ, CP1, CITY1), настоящие подставляются обратно на вашем компьютере.")
        st.caption("Ровно это будет отправлено — нажмите, чтобы раскрыть:")
        st.json(payload.data, expanded=False)

        key = ""
        if not os.environ.get("ANTHROPIC_API_KEY"):
            key = st.text_input("Ключ API Anthropic", type="password", key="api_key",
                                help="Хранится только в памяти этой вкладки, на диск не "
                                     "записывается.")
        question = st.text_input("Ваш вопрос", value=DEFAULT_QUESTION, key="llm_question",
                                 help="Не вводите имена и другие личные данные.")
        answers = st.session_state.setdefault("llm_answers", {})
        if st.button("Отправить в Claude API", key=f"llm_send_{account}",
                     disabled=not (key or os.environ.get("ANTHROPIC_API_KEY"))):
            with st.spinner("Жду ответ модели…"):
                try:
                    answers[account] = ask(payload, question, key)
                except LLMUnavailable as error:
                    answers.pop(account, None)
                    st.error(str(error))

        result = answers.get(account)
        if result is None:
            return
        st.warning("Черновик ИИ: проверьте каждое утверждение по операциям. Решение принимает "
                   "человек.", icon=":material/edit_note:")
        st.markdown(result.text.replace("[", "\\["))
        if result.truncated:
            st.caption("Ответ обрезан по длине.")
        if result.unknown:
            st.error("Модель сослалась на то, чего не было в запросе: "
                     f"{', '.join(result.unknown)}. Не доверяйте этим утверждениям.")
        if result.cited:
            st.caption(f"Операции, на которые ссылается ответ ({len(result.cited)}), — все есть "
                       "в данных:")
            table = analysis.transactions
            show_table(transactions_view(table[table["transaction_id"].isin(result.cited)]))
        else:
            st.caption("Ответ не ссылается ни на одну операцию — относитесь к нему с "
                       "осторожностью.")

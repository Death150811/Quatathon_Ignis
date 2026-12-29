"""Выгрузки: results.csv, подозрительные операции, отчёт по счёту, список на проверку."""

from __future__ import annotations

import pandas as pd
import streamlit as st

from trace_lite import Analysis
from trace_lite.context import plural
from trace_lite.reporting import account_csv, account_pdf, safe_csv
from trace_lite.scoring import HIGH

from .common import REVIEW_STATUSES, review_list


@st.cache_data(max_entries=20, show_spinner="Готовлю отчёт…")
def cached_pdf(_analysis: Analysis, data_key: str, account: str) -> bytes:
    return account_pdf(_analysis, account)


def render(analysis: Analysis, data_key: str, skipped: int = 0) -> None:
    if review_list():
        marked()
    st.subheader("Итоговый файл results.csv")
    count = len(analysis.transactions)
    st.write(f"Номер операции и её оценка: {count} "
             f"{plural(count, 'строка', 'строки', 'строк')}. Те же оценки, что на экране.")
    if skipped:
        st.warning(f"Строки с ошибками ({skipped}) не получили оценку и в results.csv не входят. "
                   "Список — в разделе «Данные».")
    st.download_button("Скачать results.csv",
                       analysis.results().to_csv(index=False, lineterminator="\n"),
                       "results.csv", "text/csv", type="primary", on_click="ignore")

    st.subheader("Подозрительные операции")
    high = analysis.by_risk()
    high = high[high["risk_score"] >= HIGH].assign(reasons=lambda t: t["reasons"].map("; ".join))
    st.download_button(
        f"Скачать операции высокого риска ({len(high)})",
        table_csv(high[["transaction_id", "timestamp", "sender_account", "receiver_account",
                        "amount", "channel", "city", "sender_account_age_days",
                        "risk_score", "reasons"]]),
        "suspicious_transactions.csv", "text/csv", on_click="ignore")

    st.subheader("Отчёт по счёту")
    names = list(analysis.accounts["account"])
    if st.session_state.get("selected_account") not in names:
        st.session_state["selected_account"] = names[0]
    account = st.selectbox("Счёт", names, key="selected_account")
    left, right = st.columns(2)
    left.download_button("Скачать отчёт PDF (с графом)",
                         cached_pdf(analysis, data_key, account),
                         f"trace_lite_{account}.pdf", "application/pdf", width="stretch",
                         on_click="ignore")
    right.download_button("Скачать операции счёта CSV", account_csv(analysis, account),
                          f"trace_lite_{account}.csv", "text/csv", width="stretch",
                          on_click="ignore")

    if not review_list():
        st.caption("Здесь появится и ваш список на проверку: кнопка «Отметить для проверки» есть "
                   "в деле, у операции и у счёта.")


def save(item: str, column: str, key: str) -> None:
    review_list()[item][column] = st.session_state[key]


def marked() -> None:
    """Список на проверку: статус и комментарий по каждой отметке."""
    st.subheader("Отмечено для проверки")
    review = review_list()
    for item, row in list(review.items()):
        with st.container(border=True):
            name, status, note, remove = st.columns([4, 5, 4, 2], vertical_alignment="bottom")
            name.markdown(f"**{item}**")
            name.caption(f"Оценка {row['риск']}, {row['отмечено']}")
            # Виджет забывается при уходе из раздела, поэтому начальное значение берём из списка.
            st.session_state.setdefault(f"status_{item}", row["статус"])
            st.session_state.setdefault(f"note_{item}", row["комментарий"])
            # Запись — в момент ввода: иначе комментарий терялся бы при переходе в другой раздел.
            status.selectbox("Статус", REVIEW_STATUSES, key=f"status_{item}",
                             on_change=save, args=(item, "статус", f"status_{item}"))
            note.text_input("Комментарий", key=f"note_{item}",
                            placeholder="например, позвонить клиенту",
                            on_change=save, args=(item, "комментарий", f"note_{item}"))
            remove.button("Убрать", key=f"drop_{item}", on_click=review.pop, args=(item, None),
                          width="stretch")
    st.download_button("Скачать список CSV", table_csv(pd.DataFrame(review.values())),
                       "review_list.csv", "text/csv", on_click="ignore")
    st.caption("Список хранится только в этой вкладке браузера: скачайте его перед закрытием.")


def table_csv(table: pd.DataFrame) -> bytes:
    """Пустые клетки остаются пустыми: safe_csv ставит апостроф и перед пустой строкой."""
    return safe_csv(table.replace("", None))

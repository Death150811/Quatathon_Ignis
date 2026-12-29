"""TRACE Lite — рабочее место аналитика. Запуск: streamlit run app.py"""

from __future__ import annotations

from pathlib import Path

import streamlit as st

from ui import (accounts, ask, cases, crypto, data, export, forecast, graph, landing, methodology,
                overview, risks)
from ui.common import (GROUPS, PAGES, accept_upload, go_to, review_list, run_analysis,
                       upload_problem, uploader_key)
from ui.style import CSS

HERE = Path(__file__).resolve().parent
RENDER = {
    "Обзор": overview.render,
    "Дела": cases.render,
    "Риски": lambda loaded, analysis: risks.render(analysis),
    "Счета": lambda loaded, analysis: accounts.render(analysis),
    "Граф": lambda loaded, analysis: graph.render(analysis),
    "Прогноз": forecast.render,
    "Помощник": lambda loaded, analysis: ask.render(analysis),
    "Крипто": lambda loaded, analysis: crypto.render(analysis),
    "Данные": data.render,
    "Методология": methodology.render,
    "Экспорт": lambda loaded, analysis: export.render(
        analysis, st.session_state["data_key"], len(loaded.skipped)),
}

st.set_page_config(page_title="TRACE Lite", page_icon=str(HERE / "static" / "icon.svg"),
                   layout="wide")
st.html(f"<style>{CSS}</style>")
st.logo(str(HERE / "static" / "logo.svg"), size="large",
        icon_image=str(HERE / "static" / "icon.svg"))


def show(title: str) -> None:
    """Один раздел. Пока файла нет, на любом адресе открывается стартовая страница."""
    problem = upload_problem(title)
    if "data" not in st.session_state:
        if problem:
            st.error(problem)
        landing.render()
        return
    if problem:
        st.error(f"{problem} Открыт прежний файл: {st.session_state['data_name']}"
                 + (", отметки на месте." if review_list() else "."))
    loaded, analysis = run_analysis(st.session_state["data"])
    st.title(title)
    RENDER[title](loaded, analysis)


def on_upload() -> None:
    accept_upload(st.session_state.get(uploader_key("upload")))


def page_for(title: str) -> st.Page:
    icon, address = PAGES[title]
    return st.Page(lambda: show(title), title=title, icon=icon, url_path=address,
                   default=title == "Обзор")


pages = {title: page_for(title) for title in PAGES}
current = st.navigation({group: [pages[t] for t in titles] for group, titles in GROUPS.items()},
                        position="sidebar" if "data" in st.session_state else "hidden")
if target := st.session_state.pop("_go", None):  # кнопки «Открыть счёт», «На графе» и т. п.
    st.switch_page(pages[target])

with st.sidebar:
    opened = "data" in st.session_state
    if opened:
        st.caption(f"Файл: {st.session_state['data_name']}")
    st.file_uploader("Загрузить CSV с транзакциями", type=["csv"], key=uploader_key("upload"),
                     on_change=on_upload)
    if opened:
        if landing.DEMO_FILE.is_file():
            st.button("Открыть демо-файл", on_click=landing.open_demo, width="stretch",
                      key="demo_side")
        if marked := len(review_list()):
            st.button(f"Отмечено для проверки: {marked}", on_click=go_to, args=("Экспорт",),
                      icon=":material/flag:", width="stretch", key="marked_side")
        st.caption("Оценка — подсказка, что проверить первым, а не доказательство. Решение "
                   "принимает человек.")

current.run()

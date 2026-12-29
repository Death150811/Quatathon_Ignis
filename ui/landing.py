"""Стартовая страница: зачем нужна программа, заставка и открытие файла."""

from __future__ import annotations

from pathlib import Path

import streamlit as st

from trace_lite.loader import OPTIONAL_COLUMNS, REQUIRED_COLUMNS
from trace_lite.notes import ETHICS

from . import motion
from .common import open_sample

DEMO_FILE = Path(__file__).resolve().parent.parent / "data" / "transactions.csv"


def open_demo() -> None:
    open_sample(DEMO_FILE.name, DEMO_FILE.read_bytes())


def render() -> None:
    left, right = st.columns([5, 3], vertical_alignment="bottom", gap="large")
    left.title("Какие переводы проверить первыми и куда ушли деньги")
    left.markdown("TRACE Lite читает банковскую выписку, находит связанные подозрительные "
                  "переводы и объясняет каждую оценку простыми словами.")
    with right:
        if DEMO_FILE.is_file():
            st.button("Открыть демо-файл", on_click=open_demo, type="primary", width="stretch",
                      key="demo_main", icon=":material/play_arrow:")
        st.caption("1000 вымышленных операций от организаторов. Свой CSV загружается в меню "
                   "слева. Операции никуда не отправляются.")

    motion.story()

    st.caption(ETHICS)
    with st.expander("Какие колонки нужны в CSV"):
        st.markdown(f"**Обязательные:** `{'`, `'.join(REQUIRED_COLUMNS)}`  \n"
                    f"**Желательные:** `{'`, `'.join(OPTIONAL_COLUMNS)}`")
    st.caption("Follow the money. Reveal the network. Protect the people.")

"""Качество правил: точность и полнота, если в файле есть разметка."""

from __future__ import annotations

from pathlib import Path

import streamlit as st

from trace_lite import Analysis, LoadResult
from trace_lite.quality import evaluate
from trace_lite.scoring import HIGH, MEDIUM

from .common import open_sample, show_table, transactions_view

SAMPLE = Path(__file__).resolve().parent.parent / "data" / "labelled_demo_synthetic.csv"


def percent(value: float | None) -> str:
    return "нет данных" if value is None else f"{value:.0%}"


def summary_line(loaded: LoadResult, analysis: Analysis) -> None:
    """Короткая строка на главной странице, если в файле есть разметка."""
    if not loaded.labels:
        return
    quality = evaluate(analysis, loaded.labels)
    st.info(f"В файле есть разметка (колонка `{loaded.label_column}`): точность (precision) "
            f"{percent(quality.precision)}, найдено (recall) {percent(quality.recall)}. "
            "Ошибки и пропуски смотрите в разделе «Методология».", icon=":material/target:")


def render(loaded: LoadResult, analysis: Analysis) -> None:
    st.subheader("Качество правил на этом файле")
    if not loaded.labels:
        st.markdown("В этом файле нет разметки, поэтому точность и полнота неизвестны. Если в "
                    "CSV есть колонка `is_suspicious`, `is_fraud` или `label` (1 значит "
                    "подозрительная), здесь появится измерение точности. Сами правила эту колонку "
                    "не видят.")
        if SAMPLE.is_file():
            st.button("Открыть размеченный синтетический пример", on_click=_open_sample)
        return

    st.caption(f"Разметка из колонки `{loaded.label_column}`; правила её не видят. Подозрительной "
               f"считаем операцию с оценкой {HIGH}+.")
    if st.session_state.get("data_name") == SAMPLE.name:
        st.warning("Это синтетический пример: переводы и разметку придумала команда. Цифры "
                   "показывают, как считается качество, и не говорят о точности на настоящих "
                   "данных.", icon=":material/science:")
    quality = evaluate(analysis, loaded.labels)
    cells = st.columns(4)
    cells[0].metric("Точность (precision)", percent(quality.precision), border=True,
                    help="Какая доля отмеченных операций действительно подозрительна.")
    cells[1].metric("Найдено (recall)", percent(quality.recall), border=True,
                    help="Какая доля подозрительных операций найдена.")
    cells[2].metric("Пропущено", f"{len(quality.missed)} из {quality.positives}", border=True)
    cells[3].metric("Ложных тревог", f"{len(quality.false_alarms)} из {quality.clean}",
                    border=True)
    softer = evaluate(analysis, loaded.labels, MEDIUM)
    st.caption(f"Если проверять и средний риск ({MEDIUM}+): точность {percent(softer.precision)}, "
               f"найдено {percent(softer.recall)}.")
    missed, alarms = st.tabs([f"Пропуски ({len(quality.missed)})",
                              f"Ложные тревоги ({len(quality.false_alarms)})"])
    for tab, table, empty in ((missed, quality.missed, "Пропусков нет."),
                              (alarms, quality.false_alarms, "Ложных тревог нет.")):
        with tab:
            if len(table):
                show_table(transactions_view(table))
            else:
                st.write(empty)


def _open_sample() -> None:
    open_sample(SAMPLE.name, SAMPLE.read_bytes())

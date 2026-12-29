"""Прогноз: сколько времени у аналитика, пока деньги не ушли дальше."""

from __future__ import annotations

import pandas as pd
import streamlit as st

from trace_lite import Analysis, LoadResult, figures
from trace_lite.cases import build_cases
from trace_lite.context import minutes_text, money, plural
from trace_lite.forecast import Arrival, arrivals, not_arrived, overview, still_there

from .cases import REPLAY_AT_ONCE, first_signal
from .common import show_table

FEW_SUMS = 10  # если крупных подозрительных сумм меньше, доля ничего не значит
CAVEATS = """
- Быстрая пересылка сама повышает оценку, поэтому среди подозрительных сумм быстрых больше, чем
  было бы при случайном отборе.
- Остатков на счетах в файле нет. Считаем, что первыми тратятся пришедшие деньги.
- Случаев мало. На другом файле числа изменятся, и страница посчитает их заново.
- Прогноз подсказывает, кому звонить раньше. Система не блокирует деньги и не советует это делать
  автоматически.
"""


@st.cache_data(max_entries=4, show_spinner="Считаю, сколько деньги лежат на счетах")
def curves(data_key: str, _analysis: Analysis) -> dict:
    return overview(_analysis)


def hurry(analysis: Analysis) -> str | None:
    """Одна фраза для «Обзора»: какая доля крупных подозрительных сумм уходит за полчаса."""
    risky = curves(st.session_state["data_key"], analysis)["curves"]["high"]
    if risky["sums"] < FEW_SUMS:
        return None
    return f"{1 - still_there(risky['steps'], 30):.0%} за 30 минут"


def render(loaded: LoadResult, analysis: Analysis) -> None:
    st.markdown("Как долго деньги лежат на счёте и когда уходят дальше. Всё посчитано по открытому "
                "файлу.")
    reaction = st.container()  # проигрывание файла дольше остального, поэтому заполняется последним
    data = curves(st.session_state["data_key"], analysis)
    how_fast(data)
    next_moves(data)
    st.header("Чего этот прогноз не знает")
    st.markdown(CAVEATS)
    with reaction:
        st.header("Что можно успеть после первого сигнала")
        found = all_arrivals(loaded, analysis)
        if found:
            call(found, analysis)
        elif found == []:
            st.info("В файле нет дел из нескольких переводов, считать нечего.")


def all_arrivals(loaded: LoadResult, analysis: Analysis) -> list[Arrival] | None:
    """Когда деньги дошли до последнего счёта в каждом деле; None: ещё не посчитано."""
    cases = [c for c in build_cases(analysis) if len(c.tids) > 1]
    key = st.session_state["data_key"]
    if len(loaded.df) > REPLAY_AT_ONCE and st.session_state.get("all_arrivals") != key:
        st.markdown("Чтобы узнать, когда появился бы первый сигнал, файл проигрывается заново для "
                    "каждого дела. Это может занять несколько минут.")
        st.button(f"Посчитать, дел: {len(cases)}", type="primary", key="count_arrivals",
                  on_click=st.session_state.update, kwargs={"all_arrivals": key})
        return None
    found, bar = [], st.empty()
    for i, case in enumerate(cases):
        bar.progress(i / len(cases), f"Проигрываю файл заново: дело {i + 1} из {len(cases)}")
        signal = first_signal(key, case.tids, loaded.df)
        if signal:
            found += arrivals(analysis, case, signal.time)
    bar.empty()
    return found


@st.fragment
def call(found: list[Arrival], analysis: Analysis) -> None:
    left, right = st.columns([2, 5], gap="large")
    with left:
        minutes = st.slider("Через сколько минут позвонить клиенту", 0, 180, 30, 5,
                            format="%d мин", key="call_minutes")
        total, (saved, ahead) = sum(a.amount for a in found), not_arrived(found, minutes)
        st.metric("Ещё не дошло до последнего счёта", money(saved), border=True)
        st.progress(saved / total)
        count = len({a.case for a in found})
        st.markdown(f"Это {ahead} {plural(ahead, 'дело', 'дела', 'дел')} из {count} и "
                    f"{saved / total:.0%} денег в них: всего {money(total)}.")
        st.caption("Время идёт от первого сигнала, когда система впервые дала бы 70 и "
                   "выше, видя только прошлые переводы.")
    titles = {c.number: f"{c.number}. {c.title}" for c in build_cases(analysis)}
    with right:
        st.plotly_chart(figures.arrivals_figure(found, titles, minutes), width="stretch",
                        config={"displayModeBar": False}, key="f_arrivals")
        st.caption("Точка это перевод на последний счёт дела, размер зависит от суммы. Синяя черта "
                   "показывает ваш звонок: красные точки правее неё ещё не случились.")


def how_fast(data: dict) -> None:
    st.header("Как быстро уходят крупные суммы")
    risky, other = data["curves"]["high"], data["curves"]["other"]
    if not risky["sums"]:
        st.info("Крупных подозрительных сумм в файле нет.")
        return
    st.markdown(f"Доля сумм от **{money(round(data['large']))}**, которые ещё лежат на счёте "
                "получателя.")
    st.plotly_chart(figures.survival_figure(risky["steps"], other["steps"]), width="stretch",
                    config={"displayModeBar": False}, key="f_survival")
    marks = (15, 30, 60, 120, 1440)
    show_table(pd.DataFrame([
        {"Суммы": f"{name}, {curve['sums']}"}
        | {minutes_text(m): f"{still_there(curve['steps'], m):.0%}" for m in marks}
        for name, curve in (("Подозрительные", risky), ("Обычные", other))]))
    st.caption("Деньги считаются ушедшими, когда со счёта отправили половину пришедшей суммы. "
               "Следим не дольше 72 часов.")


def next_moves(data: dict) -> None:
    moves = data["moves"]
    if not moves:
        return
    st.header(f"Прогноз следующего перевода: {data['hits']} из {data['stops']} попали")
    st.markdown("Каждое дело предсказано так, будто его в файле нет. По расчёту в прогноз должно "
                "попадать около 8 из 10.")
    st.plotly_chart(figures.moves_figure(moves), width="stretch",
                    config={"displayModeBar": False}, key="f_moves")
    with st.expander("Таблица с цифрами"):
        show_table(pd.DataFrame([{
            "Дело": f"{m['case']}. {m['title']}",
            "Обычно": minutes_text(m["typical"]),
            "Восемь из десяти": f"от {minutes_text(m['soonest'])} до {minutes_text(m['latest'])}",
            "Как было": ", ".join(minutes_text(x) for x in m["actual"]),
            "Попали": f"{m['hits']} из {len(m['actual'])}",
        } for m in moves]))

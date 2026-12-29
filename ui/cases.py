"""Дела: одна схема целиком. Что случилось, почему это важно, что проверить, где деньги."""

from __future__ import annotations

from html import escape

import pandas as pd
import streamlit as st

from trace_lite import Analysis, LoadResult
from trace_lite.cases import Case, build_cases, duration
from trace_lite.context import minutes_text, money, plural
from trace_lite.early import Alarm, alarm_text, first_alarm
from trace_lite.forecast import next_move
from trace_lite.learning import advice_text, agreement, hint, queue
from trace_lite.tape import MAX_DRAWN, tape_data
from trace_lite.tracing import Trace, trace_money

from . import motion
from .common import (case_item, decide, decisions, go_to, plain, review_button, show_table,
                     transactions_view)
from .crypto import wallet_note
from .widgets import heading, scheme, score_pill

REPLAY_AT_ONCE = 2000  # на файлах побольше проигрывание запускается кнопкой


def all_operations() -> None:
    st.button("Показать все операции", on_click=go_to, args=("Риски",),
              kwargs={"risk_filter": "Все", "risk_search": ""})


def case_row(case: Case, note: str = "") -> None:
    count = len(case.tids)
    when = (f"{case.start:%d.%m, %H:%M}. {count} "
            f"{plural(count, 'операция', 'операции', 'операций')}")
    route = f": {case.route}" if case.route else f", начать со счёта {case.start_account}"
    with st.container(border=True):
        left, right = st.columns([5, 1], vertical_alignment="center")
        left.html(
            f'<div class="tl-case">{scheme(case.kind)}<div>'
            f'<h4>{case.number}. {escape(case.summary)}</h4>'
            f'<p>{score_pill(case.score)} {escape(case.title)}</p>'
            f'<p class="tl-muted">{escape(when + route)}</p>'
            + (f'<p class="tl-muted">{escape(note)}</p>' if note else "") + '</div></div>')
        right.button("Открыть дело", key=f"case_open_{case.number}",
                     on_click=go_to, args=("Дела",),
                     kwargs={"selected_case": case.number}, width="stretch")


def case_queue(analysis: Analysis, limit: int) -> None:
    """Первые дела на главной странице: рисунок схемы, что случилось и что проверить."""
    cases = build_cases(analysis)
    if not cases:
        st.info("Операций высокого риска нет, отдельные дела не открыты.")
        all_operations()
        return
    decided = decisions(cases)
    solved = [(case, None) for case in cases if case.number in decided]
    for case, found in (queue(analysis, decided) + solved)[:limit]:
        case_row(case, found.text if found else "Разобрано.")
    left, right = st.columns([5, 1], vertical_alignment="center")
    left.caption("Порядок учитывает ваши решения, разобранные дела в конце." if decided else
                 "Сверху дела с большей оценкой, при равной с большей суммой. Одиночные необычные "
                 "переводы в конце.")
    right.button(f"Все дела ({len(cases)})", on_click=go_to, args=("Дела",), width="stretch")


@st.cache_data(max_entries=60, show_spinner="Проигрываю файл заново, операция за операцией")
def first_signal(data_key: str, tids: tuple[str, ...], _raw: pd.DataFrame) -> Alarm | None:
    return first_alarm(_raw, tids)


def picture(loaded: LoadResult, analysis: Analysis, case: Case, trace: Trace) -> None:
    """Лента денег и проверка «когда это заметили бы вживую»."""
    own = set(case.tids)
    flows = [f for f in trace.flows if f.tid in own]
    asked = (len(loaded.df) <= REPLAY_AT_ONCE
             or st.session_state.get("alarm_case") == case.number)
    alarm = (first_signal(st.session_state["data_key"], case.tids, loaded.df)
             if asked and len(flows) > 1 else None)
    flag = None
    if alarm:
        flag = {"tid": alarm.tid, "text": f"Первый сигнал: {alarm.score}"}
    done = ("Все переводы дела показаны. Справа видно, у кого деньги были в этот момент."
            if len(flows) > 1 else "Это единственный перевод в деле.")
    clicked = motion.tape(tape_data(analysis, flows, case.title, done, flag),
                          key=f"tape_{case.number}")
    if clicked:
        go_to("Счета", selected_account=clicked)
        st.rerun()

    note = ("Полоса: деньги лежат на счёте. Лента: переходят на другой счёт. Чем толще, тем больше "
            "сумма, цвет зависит от роли счёта. Долгие паузы сжаты. Синий курсор можно тянуть, "
            "пробел запускает показ, J и L листают переводы. На номер счёта можно нажать.")
    if len(flows) > MAX_DRAWN:
        note += f" Показаны {MAX_DRAWN} самых крупных переводов из {len(flows)}."
    if alarm:
        st.success(alarm_text(alarm, case), icon=":material/notifications_active:")
        note += (" Чтобы найти первый сигнал, файл проигран заново: на каждом шаге оценки "
                 "считались только по операциям, которые уже случились.")
    st.caption(note)
    if len(flows) > 1 and not asked:
        st.button("Когда сработал бы сигнал?", key=f"alarm_{case.number}",
                  icon=":material/notifications_active:", on_click=st.session_state.update,
                  kwargs={"alarm_case": case.number},
                  help="Программа проиграет файл заново, видя только прошлые операции.")


def show_case(loaded: LoadResult, analysis: Analysis, case: Case) -> None:
    """Как на сайте: слева рабочий стол с лентой, справа свойства дела."""
    heading(case.summary, case.score)
    span = duration((case.end - case.start).total_seconds() / 60) if case.end > case.start else ""
    st.caption(f"{case.title}. {case.start:%d.%m.%Y %H:%M}" + (f", длилось {span}" if span else "")
               + f". Операций: {len(case.tids)}, счетов: {len(case.accounts)}.")
    trace = trace_money(analysis, case.tids)
    desk, properties = st.columns([5, 2], gap="medium")
    with properties, st.container(border=True):
        inspector(analysis, case)
    with desk:
        picture(loaded, analysis, case, trace)
        wallet_note(analysis, case.accounts)
        where, operations = st.tabs(["Где деньги сейчас", "Операции дела"])
        with where:
            money_now(analysis, case, trace)
        with operations:
            table = analysis.transactions
            show_table(transactions_view(
                table[table["transaction_id"].isin(case.tids)].sort_values("timestamp")))


def verdict(analysis: Analysis, case: Case) -> None:
    """Решение аналитика и что из него следует для остальных дел."""
    st.markdown("#### Ваше решение")
    decided = decisions(build_cases(analysis))
    mine = decided.get(case.number)
    for value, label in ((True, "Подтвердилось"), (False, "Обычный перевод")):
        st.button(label, key=f"decide_{case.number}_{value}", width="stretch",
                  type="primary" if mine is value else "secondary",
                  on_click=decide, args=(case, value))
    if mine is None:
        found = hint(analysis, case, decided)
        st.markdown(f"{found.text} По вашим решениям "
                    + ("скорее подтвердится." if found.chance >= 0.5 else
                       "скорее обычный перевод.") if found.text else
                    "Отметьте итог проверки, и порядок остальных дел подстроится под ваши решения.")
    else:
        text, order = advice_text(analysis, decided)
        st.markdown(text)
        if order:
            st.button(f"Открыть дело {order[0]}", key="next_case", on_click=go_to,
                      args=("Дела",), kwargs={"selected_case": order[0]}, width="stretch")
    hits, total = agreement(analysis, decided)
    if total:
        st.caption(f"Подсказка совпала с вашим решением: {hits} из {total}.")


def inspector(analysis: Analysis, case: Case) -> None:
    verdict(analysis, case)
    st.markdown("#### Почему обратить внимание\n" + "\n".join(
        f"- {plain(text)}" for text in case.why))
    st.markdown("#### Что проверить")
    st.markdown(f"{case.check} Начните со счёта **{plain(case.start_account)}**.")
    review_button("дело", case_item(case), case.score,
                  key=f"review_case_{case.number}", main=True)
    st.button(f"Открыть счёт {case.start_account}", on_click=go_to, args=("Счета",),
              kwargs={"selected_account": case.start_account}, width="stretch")
    st.button("Соседи на графе", on_click=go_to, args=("Граф",),
              kwargs={"selected_account": case.start_account,
                      "graph_view": "Соседи счёта"}, width="stretch")
    st.markdown("#### Возможное обычное объяснение")
    st.markdown(case.innocent[0].upper() + case.innocent[1:] + ".")
    st.markdown("#### Прогноз")
    move = next_move(analysis, case)
    if move is None:
        st.markdown("В этом деле деньги не пересылались дальше, или в файле мало похожих случаев. "
                    "Прогноз не строим.")
        return
    st.markdown(f"Следующий перевод обычно уходит через **{minutes_text(move.typical)}**, в восьми "
                f"случаях из десяти от {minutes_text(move.soonest)} до "
                f"{minutes_text(move.latest)}.")
    st.caption(f"Как было в этом деле: {', '.join(map(minutes_text, move.actual))}. Прогноз "
               f"построен по остановкам денег в других делах ({move.seen}), это дело он не видел.")


def money_now(analysis: Analysis, case: Case, trace: Trace) -> None:
    st.markdown(f"В схему вошло **{money(trace.start)}**. Лента выше кончается последним переводом "
                f"дела, а здесь учтены и следующие траты. Вот где эти деньги по оценке к "
                f"{trace.until:%d.%m %H:%M}:")
    accounts = analysis.accounts.set_index("account")
    show_table(pd.DataFrame([{
        "Счёт": account, "Сколько там, ₸": round(amount), "Доля": f"{amount / trace.start:.0%}",
        "Риск счёта": int(accounts.loc[account, "risk_score"]),
        "Роль": ", ".join(accounts.loc[account, "tags"]) or accounts.loc[account, "role"].lower(),
    } for account, amount in trace.holders.items()]))
    rest = trace.start - sum(trace.holders.values())
    if rest >= 1:
        st.markdown(f"Ещё {money(rest)} ({rest / trace.start:.0%}) разошлись мелкими тратами: "
                    "меньше 1% на каждом счёте.")
    st.caption("Цифры примерные, остатков на счетах в файле нет. Считаем, что пришедшие "
               "деньги тратятся первыми, и смотрим не дальше 72 часов.")
    later = [f for f in trace.flows if f.tid not in set(case.tids)]
    if later:
        with st.expander(f"Куда тратили дальше (переводов: {len(later)})"):
            show_table(pd.DataFrame([{
                "Операция": f.tid, "Время": f"{f.time:%d.%m %H:%M}", "Откуда": f.sender,
                "Куда": f.receiver, "Из отслеживаемых, ₸": round(f.amount),
            } for f in later]))


def render(loaded: LoadResult, analysis: Analysis) -> None:
    cases = build_cases(analysis)
    if not cases:
        st.info("Операций высокого риска нет, разбирать нечего.")
        all_operations()
        return
    numbers = [case.number for case in cases]
    if st.session_state.get("selected_case") not in numbers:
        st.session_state["selected_case"] = numbers[0]
    decided = decisions(cases)
    if decided:
        numbers = [case.number for case, _ in queue(analysis, decided)] + sorted(decided)
    number = st.selectbox(f"Дело (всего {len(cases)}, "
                          + (f"разобрано {len(decided)}, порядок по вашим решениям)" if decided
                             else "сверху самые серьёзные)"), numbers, key="selected_case",
                          format_func=lambda n: cases[n - 1].label
                          + (", разобрано" if n in decided else ""))
    show_case(loaded, analysis, cases[number - 1])

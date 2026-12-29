"""Граф связей, цепочки посредников и группы счетов."""

from __future__ import annotations

from collections import Counter

import pandas as pd
import streamlit as st

from trace_lite import Analysis, figures
from trace_lite.cases import duration
from trace_lite.context import minutes, money, plural
from trace_lite.network import (MAX_NODES, build_graph, communities,
                                flow_layout, money_flow_layout, neighborhood, route_layout,
                                suspicious_groups, web_layout)
from trace_lite.rules import RULES
from trace_lite.tape import tape_data
from trace_lite.tracing import Flow

from . import motion
from .common import fit, go_to, show_table
from .widgets import heading

# Колесо мыши листает страницу, масштаб не меняет: иначе с графа не уйти вниз.
PLOTLY = {"displayModeBar": False, "scrollZoom": False}


NODES = 1  # первым на рисунок ложится слой подсказок к стрелкам, вторым сами счета


def _centre(key: str, nodes: list[str]) -> None:
    """Нажали на счёт на графе: он становится центральным."""
    for point in st.session_state[key].selection.points:
        if point["curve_number"] == NODES:
            st.session_state["selected_account"] = nodes[point["point_index"]]


def neighbours_tab(analysis: Analysis, graph) -> None:
    names = list(analysis.accounts["account"])
    if st.session_state.get("selected_account") not in names:
        st.session_state["selected_account"] = names[0]
    first, second, third = st.columns([2, 1, 2], vertical_alignment="bottom")
    account = first.selectbox("Счёт (по убыванию риска)", names, key="selected_account")
    hops = second.radio("Шагов", [1, 2], horizontal=True, index=0, key="hops")
    layout = third.radio("Расположение", ["Поток денег", "Сеть"], horizontal=True, key="layout")

    everything = hops == 2 and st.toggle("Показать все связи второго шага", value=False,
                                         key="everything")
    sub, hidden = neighborhood(graph, account, hops, everything=everything)
    positions = (money_flow_layout(sub, account) if layout == "Поток денег"
                 else web_layout(sub))
    row = analysis.accounts.set_index("account").loc[account]
    heading(account, int(row["risk_score"]))
    st.markdown(f"Роль: {row['role'].lower()}. Главная причина: {row['reasons'][0]}.")
    # Высота растёт вместе с самым длинным столбцом, чтобы подписи не слипались.
    tallest = max(Counter(round(x, 2) for x, _ in positions.values()).values(), default=1)
    height = max(560, 56 * tallest + 100) if layout == "Поток денег" else 600
    key = f"neighbours_{account}_{hops}_{everything}_{layout}"
    figure = figures.network_figure(sub, positions, focus=account, height=height)
    st.plotly_chart(figure, width="stretch", config=PLOTLY, key=key, selection_mode="points",
                    on_select=lambda: _centre(key, list(sub.nodes)))
    # Когда красных стрелок много, суммы на них не подписываются.
    signed = any(note.text for note in figure.layout.annotations)
    note = ("Нажмите на любой счёт, чтобы перейти к его соседям. Стрелка показывает, куда шли "
            f"деньги. Красным отмечены операции высокого риска{', рядом сумма' if signed else ''}. "
            "Чем крупнее знак, тем больше оборот счёта.")
    if layout == "Поток денег":
        note += (" Слева те, от кого пришли деньги, в центре выбранный счёт, справа те, кому "
                 "они ушли.")
    if hops == 2 and not everything:
        note += " На втором шаге показаны только подозрительные связи."
    if hidden:
        note += f" Скрыто соседей: {hidden}."
    st.caption(note)
    st.button(f"Открыть счёт {account}", on_click=go_to, args=("Счета",))

    with st.expander(f"Таблица переводов на графе ({sub.number_of_edges()})"):
        edges = pd.DataFrame([{
            "откуда": u, "куда": v, "сумма, ₸": round(d["amount"]), "переводов": d["count"],
            "макс. риск": d["score"], "операции": ", ".join(d["tids"]),
        } for u, v, d in sub.edges(data=True)])
        if len(edges):
            show_table(edges.sort_values("макс. риск", ascending=False))


def accounts_word(n: int) -> str:
    return plural(n, "счёт", "счёта", "счетов")


def chain_label(chain) -> str:
    kind = "Круг" if chain.accounts[0] == chain.accounts[-1] else "Цепочка"
    return (f"{kind}: {' > '.join(chain.accounts)}, {money(chain.amount)}, "
            f"{chain.txs[0].time:%d.%m}")


def chains_tab(analysis: Analysis, graph) -> None:
    # Сначала длинные цепочки посредников, потом круги и короткие пересылки.
    routes = [c for c in analysis.chains if c.hops >= 3] + analysis.cycles
    routes += [c for c in analysis.chains if c.hops == 2]
    if not routes:
        st.info("Цепочек пересылок в этом файле не найдено.")
        return
    st.markdown("Цепочка: получатель вскоре отправляет почти всю сумму дальше. Круг: деньги "
                "возвращаются тому, кто их отправил.")
    index = st.selectbox(f"Маршрут (всего {len(routes)})", range(len(routes)),
                         format_func=lambda i: chain_label(routes[i]), key="route")
    chain = routes[index]
    accounts = list(dict.fromkeys(chain.accounts))
    kept = chain.txs[-1].amount / chain.amount
    flows = [Flow(t.tid, t.time, t.sender, t.receiver, t.amount) for t in chain.txs]
    clicked = motion.tape(tape_data(
        analysis, flows, chain_label(chain),
        f"{money(chain.amount)} прошли через {len(accounts)} {accounts_word(len(accounts))} за "
        f"{duration(chain.duration.total_seconds() / 60)}, до конца дошло {kept:.0%}"),
        key=f"route_{index}")
    if clicked:
        go_to("Счета", selected_account=clicked)
        st.rerun()

    st.markdown("#### Где эта цепочка среди соседних счетов")
    around = set(accounts)
    for account in accounts:
        near = sorted(set(graph.successors(account)) | set(graph.predecessors(account)),
                      key=lambda a: -graph.nodes[a].get("volume", 0))
        around.update(near[:6])
    sub = graph.subgraph(around).copy()
    links = {(t.sender, t.receiver): t.amount for t in chain.txs}
    layout = route_layout(sub, accounts, closed=chain.accounts[0] == chain.accounts[-1])
    # Связи между самими соседями не рисуем: они не про эту цепочку.
    sub.remove_edges_from([(u, v) for u, v in sub.edges
                           if (u, v) not in links and u not in accounts and v not in accounts])
    with st.container(key="wide_chain"):  # на телефоне прокручивается вбок
        st.plotly_chart(
            figures.network_figure(sub, layout, highlight=links, dim=True, height=520),
            width="stretch", config=PLOTLY, key="chain_graph")
    st.caption("Синим показана цепочка с суммой каждого шага, бледным остальные переводы "
               "этих счетов.")

    table = analysis.transactions.set_index("transaction_id")
    steps = []
    for i, t in enumerate(chain.txs, 1):
        previous = chain.txs[i - 2] if i > 1 else None
        steps.append({
            "шаг": i, "операция": t.tid, "время": f"{t.time:%d.%m %H:%M}",
            "откуда": t.sender, "куда": t.receiver, "сумма, ₸": round(t.amount),
            "пауза, мин": str(minutes(t.time - previous.time)) if previous else "",
            "от предыдущей суммы": f"{t.amount / previous.amount:.0%}" if previous else "",
            "риск": int(table.loc[t.tid, "risk_score"]),
        })
    with st.expander("Шаги и участники таблицей"):
        show_table(pd.DataFrame(steps))
        by_account = analysis.accounts.set_index("account")
        show_table(pd.DataFrame([{
            "счёт": a, "риск": int(by_account.loc[a, "risk_score"]),
            "роль": by_account.loc[a, "role"], "главная причина": by_account.loc[a, "reasons"][0],
        } for a in accounts]))


def groups_tab(analysis: Analysis, graph) -> None:
    st.markdown("#### Счета, связанные операциями высокого риска")
    groups = suspicious_groups(analysis)
    if not groups:
        st.info("Операций высокого риска нет.")
    else:
        show_table(pd.DataFrame([{
            "группа": i, "счетов": len(g["accounts"]), "операций": g["operations"],
            "оборот, ₸": round(g["amount"]), "макс. риск": g["max_score"],
            "что найдено": fit(", ".join(RULES[p].title for p in g["patterns"]), 60),
        } for i, g in enumerate(groups, 1)]),
            column_config={"что найдено": st.column_config.TextColumn(width=520)})
        st.caption("Оборот складывается из всех переводов группы: пересланные дальше деньги "
                   "посчитаны на каждом шаге. Сколько денег вошло в схему, видно в деле.")
        number = st.selectbox(
            "Нарисовать группу", range(1, len(groups) + 1), format_func=lambda i: (
                f"Группа {i}: {len(groups[i - 1]['accounts'])} "
                f"{accounts_word(len(groups[i - 1]['accounts']))}, операций высокого риска: "
                f"{groups[i - 1]['operations']}"))
        members = groups[number - 1]["accounts"]
        if len(members) > MAX_NODES:
            members = sorted(members, key=lambda a: -graph.nodes[a].get("volume", 0))[:MAX_NODES]
            st.caption(f"Группа большая: показаны {MAX_NODES} счетов с наибольшим оборотом.")
        sub = graph.subgraph(members).copy()
        sub.remove_edges_from([(u, v) for u, v, d in sub.edges(data=True) if d["score"] < 70])
        # Большую группу слева направо не разложить: получается клубок.
        big = len(sub) > 12
        positions = web_layout(sub) if big else flow_layout(sub)
        st.markdown("Что найдено: " + ", ".join(
            RULES[p].title.lower() for p in groups[number - 1]["patterns"]) + ".")
        with st.container(key="wide_group"):
            st.plotly_chart(figures.network_figure(sub, positions, height=680 if big else 460),
                            width="stretch", config=PLOTLY, key="group_graph")
        with st.expander("Все счета этой группы"):
            st.markdown(", ".join(groups[number - 1]["accounts"]))

    st.markdown("#### Кто чаще всего переводит друг другу")
    st.caption("Группы тесно связанных счетов по всем переводам. Само по себе участие в группе "
               "ни о чём не говорит.")
    show_table(pd.DataFrame([{
        "группа": i, "счетов": len(g["accounts"]), "операций внутри": g["operations"],
        "из них высокого риска": g["high_risk"], "доля": f"{g['share']:.0%}",
        "счета": fit(", ".join(g["accounts"]), 60),
    } for i, g in enumerate(communities(analysis), 1)]))


def render(analysis: Analysis) -> None:
    graph = build_graph(analysis.transactions, analysis.accounts)
    st.session_state.setdefault("graph_view", "Соседи счёта")
    view = st.segmented_control("Раздел графа", ["Соседи счёта", "Цепочки и круги", "Группы"],
                                key="graph_view",
                                label_visibility="collapsed") or "Соседи счёта"
    {"Соседи счёта": neighbours_tab, "Цепочки и круги": chains_tab,
     "Группы": groups_tab}[view](analysis, graph)

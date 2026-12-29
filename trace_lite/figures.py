"""Графики Plotly в светлой теме приложения.

Цвета из палитры Salt (ui/palette.css). Для риска три цвета (серый /
оранжевый / красный), рядом всегда есть подпись или легенда. Обычные величины
всегда синие.
"""

from __future__ import annotations

from math import hypot, log1p, log10, sqrt

import networkx as nx
import plotly.graph_objects as go

from .context import minutes_text, money

SURFACE = "#ffffff"
INK = "#292e33"
MUTED = "#5f646a"
GRID = "#e6e9eb"
AXIS = "#b1b5b9"
BASE = "#91959a"  # обычные величины: серый, чтобы красным был только риск
CALM = "#b1b5b9"  # обычный перевод
RISK_COLORS = {"низкий": "#91959a", "средний": "#c75300", "высокий": "#ba1729"}
ROLE_SYMBOLS = {
    "Источник": "triangle-right",
    "Посредник": "diamond",
    "Сборщик": "square",
    "Получатель": "star",
    "Не определена": "circle",
}
FONT = "SourceSans3, sans-serif"


def _style(figure: go.Figure, height: int, **layout) -> go.Figure:
    base = dict(
        height=height,
        paper_bgcolor=SURFACE,
        plot_bgcolor=SURFACE,
        font=dict(family=FONT, color=INK, size=14),
        margin=dict(l=12, r=12, t=12, b=12),
        hoverlabel=dict(bgcolor="#ffffff", bordercolor=AXIS, font=dict(color=INK, family=FONT)),
        legend=dict(orientation="h", yanchor="bottom", y=1.02, x=0,
                    font=dict(color=MUTED, size=14)),
    )
    base.update(layout)
    figure.update_layout(**base)
    figure.update_xaxes(gridcolor=GRID, linecolor=AXIS, zeroline=False,
                        tickfont=dict(color=MUTED, size=14))
    figure.update_yaxes(gridcolor=GRID, linecolor=AXIS, zeroline=False,
                        tickfont=dict(color=MUTED, size=14))
    return figure


def activity_by_day(days, normal, high) -> go.Figure:
    figure = go.Figure()
    figure.add_bar(x=days, y=normal, name="низкий и средний риск",
                   marker=dict(color=BASE, line=dict(color=SURFACE, width=1)),
                   hovertemplate="%{x|%d.%m}: %{y}<extra>низкий и средний</extra>")
    figure.add_bar(x=days, y=high, name="высокий риск",
                   marker=dict(color=RISK_COLORS["высокий"], line=dict(color=SURFACE, width=1)),
                   hovertemplate="%{x|%d.%m}: %{y}<extra>высокий риск</extra>")
    _style(figure, 280, barmode="stack", bargap=0.25)
    figure.update_layout(legend_traceorder="normal")
    figure.update_xaxes(tickformat="%d.%m", showgrid=False)
    if max(a + b for a, b in zip(normal, high)) <= 5:
        figure.update_yaxes(dtick=1)  # операции целые: без делений 0,2 и 0,4
    return figure


def bars(labels, values, texts=None, colors=None, height=280) -> go.Figure:
    """Горизонтальные столбики с подписями значений, самый первый сверху."""
    figure = go.Figure()
    figure.add_bar(
        x=values, y=labels, orientation="h",
        marker=dict(color=colors or BASE, cornerradius=4),
        text=texts or values, textposition="outside", textfont=dict(color=INK),
        cliponaxis=False, hovertemplate="%{y}: %{x}<extra></extra>",
    )
    _style(figure, height, bargap=0.35, showlegend=False, margin=dict(l=12, r=48, t=8, b=8))
    figure.update_yaxes(autorange="reversed", showgrid=False, type="category")
    figure.update_xaxes(showticklabels=False, showgrid=False, showline=False)
    return figure


def amount_histogram(amounts) -> go.Figure:
    edges = [0, 2_000, 5_000, 10_000, 20_000, 50_000, 100_000, 200_000, 500_000,
             1_000_000, float("inf")]
    labels = ["до 2 тыс", "2-5", "5-10", "10-20", "20-50", "50-100", "100-200", "200-500",
              "0,5-1 млн", "от 1 млн"]
    counts = [int(((amounts >= a) & (amounts < b)).sum()) for a, b in zip(edges, edges[1:])]
    figure = go.Figure()
    figure.add_bar(x=labels, y=counts, marker=dict(color=BASE, cornerradius=4),
                   hovertemplate="%{x}: %{y}<extra></extra>")
    _style(figure, 280, bargap=0.2, showlegend=False)
    figure.update_xaxes(showgrid=False, title=dict(text="сумма, тыс ₸", font=dict(color=MUTED)))
    return figure


def short_money(value: float) -> str:
    if value >= 1_000_000:
        return f"{value / 1_000_000:.1f} млн".replace(".", ",")
    if value >= 10_000:
        return f"{value / 1000:.0f} тыс"
    return f"{value:,.0f}".replace(",", " ")


def network_figure(graph: nx.DiGraph, positions: dict, focus: str | None = None,
                   highlight: dict[tuple[str, str], float] | None = None, dim: bool = False,
                   height: int = 560) -> go.Figure:
    """Граф переводов. Цвет точки показывает риск, форма роль, стрелка направление денег.

    highlight: переводы маршрута и их суммы; с dim всё остальное бледнеет.
    """
    figure = go.Figure()
    marked = highlight or {}
    path = {account for link in marked for account in link}
    faded = {n for n in graph if dim and n not in path}
    arrows = _edges(figure, graph, positions, marked, dim)
    names = _nodes(figure, graph, positions, focus, faded)
    _legend(figure, [graph.nodes[n] for n in graph if n not in faded])

    xs = [p[0] for p in positions.values()] or [0]
    ys = [p[1] for p in positions.values()] or [0]
    pad_x = 0.08 * (max(xs) - min(xs) or 1) + 0.15
    pad_y = 0.08 * (max(ys) - min(ys) or 1) + 0.18
    _style(figure, height, annotations=arrows + names)
    figure.update_xaxes(visible=False, range=[min(xs) - pad_x, max(xs) + pad_x])
    figure.update_yaxes(visible=False, range=[min(ys) - pad_y, max(ys) + pad_y])
    return figure


def _edges(figure: go.Figure, graph: nx.DiGraph, positions: dict, marked: dict,
           dim: bool) -> list[dict]:
    """Стрелки и подписи сумм; подсказки висят на невидимых точках посередине стрелок."""
    arrows, labels, x, y, text = [], [], [], [], []
    links = [(u, v, d) for u, v, d in graph.edges(data=True) if u != v]
    named = [(u, v) for u, v, d in links if ((u, v) in marked if dim else d["score"] >= 70)]
    for u, v, data in links:
        (x0, y0), (x1, y1) = positions[u], positions[v]
        if graph.has_edge(v, u):  # встречные стрелки разводим в стороны
            length = hypot(x1 - x0, y1 - y0) or 1
            dx, dy = -(y1 - y0) / length * 0.035, (x1 - x0) / length * 0.035
            x0, y0, x1, y1 = x0 + dx, y0 + dy, x1 + dx, y1 + dy
        if (u, v) in marked:
            color, width = BASE, 4
        elif dim:
            color, width = "#d3d5d8", 1.2
        else:
            color = RISK_COLORS["высокий"] if data["score"] >= 70 else CALM
            width = 1.0 + min(1.8, sqrt(data["amount"]) / 500)
        arrows.append(dict(
            x=x1, y=y1, ax=x0, ay=y0, xref="x", yref="y", axref="x", ayref="y",
            showarrow=True, arrowhead=2, arrowsize=1.1, arrowwidth=width, arrowcolor=color,
            standoff=13, startstandoff=10, text="",
        ))
        x.append((x0 + x1) / 2)
        y.append((y0 + y1) / 2)
        text.append(
            f"<b>{u} &gt; {v}</b><br>{money(data['amount'])}, переводов: {data['count']}"
            f"<br>наибольший риск: {data['score']}<br>{data['first']:%d.%m %H:%M}"
        )
        # Суммы прямо на стрелках, пока граф небольшой: видно без наведения мышью.
        if (u, v) in named and len(named) <= 14:
            labels.append(dict(
                x=x0 + 0.55 * (x1 - x0), y=y0 + 0.55 * (y1 - y0), xref="x", yref="y",
                text=short_money(marked.get((u, v), data["amount"])), showarrow=False,
                font=dict(size=14, color=INK), bgcolor="rgba(255,255,255,.92)",
            ))
    figure.add_scatter(x=x, y=y, mode="markers", showlegend=False, hovertext=text,
                       hoverinfo="text", marker=dict(size=14, color="rgba(0,0,0,0)"))
    return arrows + labels


def _nodes(figure: go.Figure, graph: nx.DiGraph, positions: dict, focus: str | None,
           faded: set[str]) -> list[dict]:
    """Узлы. Возвращает их подписи: они ложатся поверх стрелок, на светлой подложке."""
    nodes = list(graph.nodes)
    info = [graph.nodes[n] for n in nodes]
    top_volume = max((d.get("volume", 0) for d in info), default=1) or 1
    crowded = len(nodes) > 30

    def label(node: str, data: dict) -> str:
        hidden = node in faded or (crowded and node != focus and data.get("score", 0) < 70)
        # Длинный номер (например, IBAN): начало и конец, иначе на телефоне он обрезан.
        return "" if hidden else node if len(node) <= 13 else f"{node[:4]}..{node[-4:]}"

    sizes = [12 if n in faded else 16 + 20 * sqrt(d.get("volume", 0) / top_volume)
             for n, d in zip(nodes, info)]
    figure.add_scatter(
        x=[positions[n][0] for n in nodes],
        y=[positions[n][1] for n in nodes],
        mode="markers",
        showlegend=False,
        marker=dict(
            size=sizes,
            color=[RISK_COLORS[d.get("level", "низкий")] for d in info],
            opacity=[0.35 if n in faded else 1 for n in nodes],
            symbol=[ROLE_SYMBOLS[d.get("role", "Не определена")] for d in info],
            line=dict(color=[INK if n == focus else SURFACE for n in nodes],
                      width=[3 if n == focus else 1.5 for n in nodes]),
        ),
        hovertext=[
            f"<b>{n}</b><br>риск {d.get('score', 0)} ({d.get('level', 'низкий')})"
            f"<br>роль: {d.get('role', '').lower()}"
            + (f"<br>{', '.join(d['tags'])}" if d.get("tags") else "")
            for n, d in zip(nodes, info)
        ],
        hoverinfo="text",
    )
    return [dict(x=positions[n][0], y=positions[n][1], xref="x", yref="y", showarrow=False,
                 text=label(n, d), yshift=-(size / 2 + 11), borderpad=0,
                 font=dict(size=14, color=INK), bgcolor="rgba(255,255,255,.8)")
            for n, d, size in zip(nodes, info, sizes) if label(n, d)]


def _legend(figure: go.Figure, info: list[dict]) -> None:
    """Цвет и форма объясняются отдельно."""
    levels = {d.get("level", "низкий") for d in info}
    for name, color in RISK_COLORS.items():
        if name in levels:
            figure.add_scatter(x=[None], y=[None], mode="markers", name=f"{name} риск",
                               marker=dict(size=11, color=color))
    used = {d.get("role", "Не определена") for d in info}
    for role, symbol in ROLE_SYMBOLS.items():
        if role in used and role != "Не определена":
            figure.add_scatter(x=[None], y=[None], mode="markers", name=role.lower(),
                               marker=dict(size=11, symbol=symbol, color=MUTED))


WALLET = "#85438f"  # у кошельков свой цвет, с риском он не связан
MAX_WALLETS = 24


def crypto_figure(links: list, transfers, levels: dict[str, str]) -> go.Figure:
    """Счета слева, их кошельки в середине, правее видно, куда крипта ушла по кошелькам.

    Пунктир это связь счёта с кошельком (догадка по времени и сумме), сплошная
    стрелка показывает перевод крипты из файла.
    """
    linked = list(dict.fromkeys(x.wallet for x in links))
    totals = transfers.groupby(["wallet_from", "wallet_to"])["amount_kzt"].sum()
    # Столбец кошелька равен длине пути крипты до него: продавец левее покупателя.
    column = dict.fromkeys(linked, 1)
    for _ in range(len(linked)):
        for source, target in totals.index:
            if source in column and target in linked and source != target:
                column[target] = max(column[target], min(column[source] + 1, 6))
    edges = {(s, t): float(a) for (s, t), a in totals.items() if s in column and t in linked}
    frontier = list(linked)
    while frontier:
        following = []
        for wallet in frontier:
            for (source, target), amount in totals.items():
                if source != wallet or (target not in column and len(column) >= MAX_WALLETS):
                    continue
                if target not in column:
                    if column[wallet] >= 6:
                        continue
                    column[target] = column[wallet] + 1
                    following.append(target)
                edges[(wallet, target)] = float(amount)
        frontier = following

    # Порядок по вертикали: рядом с тем, с кем связан, чтобы линии меньше пересекались.
    accounts = [x.account for x in sorted(links, key=lambda x: (column[x.wallet],
                                                                  linked.index(x.wallet)))]
    accounts = list(dict.fromkeys(accounts))
    columns: dict[int, list[str]] = {}
    for wallet, depth in column.items():
        columns.setdefault(depth, []).append(wallet)
    columns[0] = accounts
    tallest = max(len(nodes) for nodes in columns.values())
    position: dict[str, tuple[float, float]] = {}

    def place(depth: int, nodes: list[str]) -> None:
        for index, node in enumerate(nodes):
            position[node] = (depth, -(index + 0.5) * tallest / len(nodes))

    def mean_height(names: list[str]) -> float:
        heights = [position[n][1] for n in names if n in position]
        return sum(heights) / len(heights) if heights else -tallest

    place(0, accounts)
    for depth in sorted(columns)[1:]:
        # Кошелёк встаёт напротив того, кто ему переводил, а если такого нет, напротив счёта.
        place(depth, sorted(columns[depth], reverse=True, key=lambda w: mean_height(
            [a for a, b in edges if b == w and column.get(a, 9) < depth]
            or [x.account for x in links if x.wallet == w])))
    # Счета переставляются вслед за кошельками, чтобы пунктиры не перекрещивались.
    place(0, sorted(accounts, reverse=True, key=lambda a: mean_height(
        [x.wallet for x in links if x.account == a])))

    figure = go.Figure()
    for link in links:
        (x0, y0), (x1, y1) = position[link.account], position[link.wallet]
        # Длинный пунктир выгибается, чтобы не пройти сквозь чужой кошелёк.
        bend = 0.32 if x1 - x0 > 1 else 0
        figure.add_scatter(x=[x0, (x0 + x1) / 2, x1], y=[y0, (y0 + y1) / 2 + bend, y1],
                           mode="lines", showlegend=False,
                           line=dict(color=MUTED, width=1 + len(link.matches), dash="dash",
                                     shape="spline"),
                           hoverinfo="text",
                           hovertext=f"{link.account}, кошелёк {link.wallet}<br>{link.side}<br>"
                                     f"совпадений: {len(link.matches)}, надёжность: "
                                     f"{link.confidence}")
    arrows = []
    for (source, target), amount in edges.items():
        (x0, y0), (x1, y1) = position[source], position[target]
        arrows.append(dict(x=x1, y=y1, ax=x0, ay=y0, xref="x", yref="y", axref="x", ayref="y",
                           text="", showarrow=True, arrowhead=2, arrowsize=1.1, arrowwidth=1.5,
                           arrowcolor=WALLET, standoff=12, startstandoff=12))
        arrows.append(dict(x=x0 + 0.55 * (x1 - x0), y=y0 + 0.55 * (y1 - y0), showarrow=False,
                           text=short_money(amount), font=dict(size=14, color=INK),
                           bgcolor=SURFACE))
    figure.add_scatter(
        x=[position[a][0] for a in accounts], y=[position[a][1] for a in accounts],
        mode="markers+text", name="банковский счёт (цвет: риск)", text=accounts,
        textposition="bottom center", hoverinfo="text", hovertext=accounts,
        marker=dict(size=20, color=[RISK_COLORS[levels.get(a, "низкий")] for a in accounts]))
    figure.add_scatter(
        x=[position[w][0] for w in column], y=[position[w][1] for w in column],
        mode="markers+text", name="кошелёк", text=[w.replace("TEST-W-", "") for w in column],
        textposition="bottom center", hoverinfo="text", hovertext=list(column),
        marker=dict(size=18, color=WALLET, symbol="square"))
    width = max(columns)
    _style(figure, max(320, 80 * tallest), showlegend=True, annotations=arrows)
    figure.update_xaxes(visible=False, range=[-0.35, width + 0.35])
    figure.update_yaxes(visible=False, range=[-tallest - 0.3, 0.1])
    return figure


# --- Прогноз -----------------------------------------------------------------------------------

ACCENT = "#005ea6"
PLAIN = "#72777d"  # обычные суммы на кривой
HIT = "#006b48"
TIME_TICKS = {5: "5 мин", 30: "30 мин", 60: "1 ч", 180: "3 ч", 720: "12 ч"}


def survival_figure(risky: list, other: list, limit: int = 180) -> go.Figure:
    """Доля крупных сумм, которые ещё на счёте, в первые часы после прихода."""
    figure = go.Figure()
    for name, steps, color in (("подозрительные", risky, RISK_COLORS["высокий"]),
                               ("обычные", other, PLAIN)):
        shown = [(m, share) for m, share in steps if m <= limit]
        shown.append((limit, shown[-1][1]))
        figure.add_scatter(x=[m for m, _ in shown], y=[100 * s for _, s in shown], name=name,
                           mode="lines", line=dict(color=color, width=2.5, shape="hv"),
                           fill="tozeroy" if steps is risky else None,
                           fillcolor="rgba(215,50,32,.13)",
                           hovertemplate="%{x:.0f} мин: %{y:.0f}%<extra>" + name + "</extra>")
    _style(figure, 300)
    figure.update_xaxes(range=[0, limit], dtick=30, ticksuffix=" мин", showgrid=False)
    figure.update_yaxes(range=[0, 104], dtick=50, ticksuffix="%")
    return figure


def arrivals_figure(found: list, titles: dict[int, str], minutes: float) -> go.Figure:
    """Когда деньги дошли до последнего счёта в каждом деле и что успевает звонок."""
    names = [titles[n] for n in dict.fromkeys(a.case for a in found)]
    most = max(a.amount for a in found)
    at = [log1p(max(0.0, min(1440.0, a.minutes))) for a in found]
    figure = go.Figure()
    figure.add_vline(x=log1p(minutes), line=dict(color=ACCENT, width=2.5), layer="below")
    figure.add_scatter(
        x=at, y=[titles[a.case] for a in found], mode="markers", showlegend=False,
        marker=dict(size=[9 + 13 * sqrt(a.amount / most) for a in found], opacity=1,
                    color=[RISK_COLORS["высокий"] if a.minutes > minutes else CALM
                           for a in found], line=dict(color=SURFACE, width=1.5)),
        hoverinfo="text", hovertext=[
            f"{money(a.amount)}: " + (f"через {minutes_text(a.minutes)} после сигнала"
                                      if a.minutes > 0 else "до сигнала или вместе с ним")
            for a in found])
    _style(figure, 60 + 27 * len(names))
    figure.update_yaxes(categoryorder="array", categoryarray=names[::-1], type="category")
    figure.update_xaxes(range=[-0.2, log1p(1440)], showgrid=True,
                        tickangle=0, tickvals=[0] + [log1p(m) for m in TIME_TICKS],
                        ticktext=["сигнал", *TIME_TICKS.values()])
    return figure


def moves_figure(moves: list[dict]) -> go.Figure:
    """Прогноз остановки денег (полоса и риска) и то, как было на самом деле (точки)."""
    figure, names = go.Figure(), [f"{m['case']}. {m['title']}" for m in moves]
    figure.add_bar(y=names, x=[m["latest"] - m["soonest"] for m in moves], orientation="h",
                   base=[m["soonest"] for m in moves], name="прогноз по другим делам",
                   marker=dict(color="#c7deff"), hoverinfo="skip")
    figure.add_scatter(y=names, x=[m["typical"] for m in moves], mode="markers",
                       name="обычно", hovertemplate="обычно %{x:.0f} мин<extra></extra>",
                       marker=dict(symbol="line-ns", size=18, line=dict(color=BASE, width=3)))
    for title, color, inside in (("как было, попали", HIT, True),
                                 ("как было, мимо", RISK_COLORS["высокий"], False)):
        spots = [(name, x) for name, m in zip(names, moves) for x in m["actual"]
                 if (m["soonest"] <= x <= m["latest"]) == inside]
        figure.add_scatter(y=[n for n, _ in spots], x=[x for _, x in spots], mode="markers",
                           name=title, marker=dict(color=color, size=10,
                                                   line=dict(color=SURFACE, width=1.5)),
                           hovertemplate="%{x:.0f} мин<extra></extra>")
    _style(figure, 90 + 34 * len(moves), bargap=0.45)
    figure.update_yaxes(categoryorder="array", categoryarray=names[::-1], type="category",
                        showgrid=False)
    figure.update_xaxes(type="log", range=[log10(7), log10(1000)],
                        tickvals=[10, 30, 60, 240, 720],
                        ticktext=["10 мин", "30 мин", "1 ч", "4 ч", "12 ч"])
    return figure

"""Ориентированный граф переводов (NetworkX): окрестности, раскладки, группы."""

from __future__ import annotations

from math import cos, pi, sin

import networkx as nx
import pandas as pd

from .engine import Analysis
from .scoring import HIGH, MEDIUM

MAX_NODES = 60


def build_graph(transactions: pd.DataFrame, accounts: pd.DataFrame | None = None) -> nx.DiGraph:
    """Узлы — счета, стрелки — переводы (несколько переводов пары объединены)."""
    graph = nx.DiGraph()
    ordered = transactions.sort_values(["timestamp", "transaction_id"])
    for row in ordered.itertuples(index=False):
        u, v = row.sender_account, row.receiver_account
        if not graph.has_edge(u, v):
            graph.add_edge(u, v, amount=0.0, count=0, score=0, first=row.timestamp,
                           last=row.timestamp, tids=[])
        edge = graph[u][v]
        edge["amount"] += float(row.amount)
        edge["count"] += 1
        edge["score"] = max(edge["score"], int(getattr(row, "risk_score", 0)))
        edge["last"] = row.timestamp
        edge["tids"].append(row.transaction_id)

    if accounts is not None:
        for row in accounts.itertuples(index=False):
            if row.account in graph:
                graph.nodes[row.account].update(
                    score=row.risk_score, level=row.level, role=row.role, tags=row.tags,
                    volume=row.sent_sum + row.received_sum,
                )
    return graph


def neighborhood(graph: nx.DiGraph, account: str, hops: int = 1,
                 max_nodes: int = MAX_NODES, everything: bool = False) -> tuple[nx.DiGraph, int]:
    """Соседи счёта на 1–2 шага в обе стороны.

    Первый шаг показывается полностью. На втором шаге по умолчанию остаются только
    подозрительные связи (средний и высокий риск), иначе граф превращается в клубок;
    everything=True показывает все. Возвращает подграф и число скрытых счетов.
    """
    if account not in graph:
        return nx.DiGraph(), 0

    def links(node):
        yield from ((v, (node, v), d) for _, v, d in graph.out_edges(node, data=True))
        yield from ((u, (u, node), d) for u, _, d in graph.in_edges(node, data=True))

    chosen = {account}
    frontier = {account}
    edges: set[tuple[str, str]] = set()
    skipped: set[str] = set()
    for step in range(1, hops + 1):
        candidates: dict[str, tuple] = {}
        used: list[tuple[str, tuple[str, str]]] = []
        for node in frontier:
            for other, edge, data in links(node):
                if step > 1 and not everything and data["score"] < MEDIUM:
                    if other not in chosen:
                        skipped.add(other)
                    continue
                used.append((other, edge))
                if other not in chosen:
                    rank = (data["score"], graph.nodes[other].get("score", 0), data["amount"])
                    candidates[other] = max(rank, candidates.get(other, rank))
        ordered = sorted(candidates, key=lambda n: (candidates[n], n), reverse=True)
        room = max_nodes - len(chosen)
        skipped |= set(ordered[room:])
        frontier = set(ordered[:room])
        chosen |= frontier
        edges |= {edge for other, edge in used if other in chosen}

    for u, v, data in graph.edges(chosen, data=True):
        if v in chosen and (everything or data["score"] >= HIGH):
            edges.add((u, v))
    result = nx.DiGraph()
    result.add_nodes_from((n, graph.nodes[n]) for n in sorted(chosen))
    result.add_edges_from((u, v, graph[u][v]) for u, v in sorted(edges))
    return result, len(skipped - chosen)


def _spread(nodes: list[str], x: float, positions: dict) -> None:
    """Расставляет счета в столбце сверху вниз; большой столбец делит на два."""
    columns = 2 if len(nodes) > 16 else 1
    rows = (len(nodes) + columns - 1) // columns
    for i, node in enumerate(nodes):
        row, column = divmod(i, columns)
        y = 0.0 if rows == 1 else 1 - 2 * row / (rows - 1)
        positions[node] = (x + 0.34 * column * (1 if x >= 0 else -1), y - (0.5 / rows) * column)


def money_flow_layout(graph: nx.DiGraph, focus: str) -> dict[str, tuple[float, float]]:
    """Выбранный счёт в центре: слева те, кто ему переводил, справа те, кому переводил он."""
    def weight(u: str, v: str) -> tuple:
        return (graph[u][v]["score"], graph[u][v]["amount"]) if graph.has_edge(u, v) else (-1, 0)

    side = {}
    for node in graph.nodes:
        if node != focus and (graph.has_edge(node, focus) or graph.has_edge(focus, node)):
            side[node] = -1 if weight(node, focus) > weight(focus, node) else 1

    positions = {focus: (0.0, 0.0)}
    for direction in (-1, 1):
        near = sorted((n for n, s in side.items() if s == direction),
                      key=lambda n: (-graph.nodes[n].get("score", 0), n))
        _spread(near, float(direction), positions)

    # Второй шаг ставится по направлению денег: кто переводил соседу — левее него,
    # кому переводил сосед — правее.
    far: dict[int, list[tuple[float, str]]] = {-1: [], 1: []}
    for node in graph.nodes:
        if node in positions:
            continue
        parents = [p for p in set(graph.successors(node)) | set(graph.predecessors(node))
                   if p in side]
        parent = max(parents, key=lambda p: (max(weight(node, p), weight(p, node)), p),
                     default=None)
        if parent is None:
            direction = 1
        else:
            direction = -1 if weight(node, parent) > weight(parent, node) else 1
        far[direction].append((-positions.get(parent, (0, 0))[1], node))
    for direction, nodes in far.items():
        _spread([n for _, n in sorted(nodes)], 2.2 * direction, positions)
    return positions


def route_layout(graph: nx.DiGraph, route: list[str],
                 closed: bool = False) -> dict[str, tuple[float, float]]:
    """Маршрут — линией слева направо (круг — по кругу), соседи каждого счёта — веером рядом."""
    count = len(route)
    if closed:
        angles = [pi - 2 * pi * i / count for i in range(count)]
        positions = {a: (cos(x), sin(x)) for a, x in zip(route, angles)}
    else:
        positions = {account: (1.5 * i, 0.0) for i, account in enumerate(route)}

    fans: dict[str, list[str]] = {account: [] for account in route}
    for node in sorted(graph.nodes):
        linked = [a for a in route if graph.has_edge(a, node) or graph.has_edge(node, a)]
        if node not in positions and linked:
            fans[min(linked, key=lambda a: (len(fans[a]), route.index(a)))].append(node)
    for i, account in enumerate(route):
        x, y = positions[account]
        if closed:  # веером наружу от круга
            for k, node in enumerate(fans[account]):
                turn = angles[i] + (k - (len(fans[account]) - 1) / 2) * 0.24
                positions[node] = (2.0 * cos(turn), 1.7 * sin(turn))
            continue
        for side, part in ((1, fans[account][::2]), (-1, fans[account][1::2])):
            for k, node in enumerate(part):
                offset = (k - (len(part) - 1) / 2) * 0.46
                positions[node] = (x + offset, side * (1.0 - 0.35 * abs(offset)))
    return positions


def flow_layout(graph: nx.DiGraph) -> dict[str, tuple[float, float]]:
    """Слева направо по ходу денег: получатель стоит правее того, от кого получил первым."""
    depth: dict[str, int] = {}
    for u, v, _ in sorted(graph.edges(data=True), key=lambda e: (e[2]["first"], e[0], e[1])):
        depth.setdefault(u, 0)
        if v not in depth:
            depth[v] = depth[u] + 1
    for node in graph.nodes:
        depth.setdefault(node, 0)

    layers: dict[int, list[str]] = {}
    for node, level in depth.items():
        layers.setdefault(level, []).append(node)

    positions: dict[str, tuple[float, float]] = {}
    for level in sorted(layers):
        def height(node: str) -> tuple[float, str]:
            placed = [positions[p][1] for p in graph.predecessors(node) if p in positions]
            return (-sum(placed) / len(placed) if placed else 0.0, node)

        _spread(sorted(layers[level], key=height), float(level), positions)
    return positions


def web_layout(graph: nx.DiGraph) -> dict[str, tuple[float, float]]:
    """Сетевая раскладка (Камада — Каваи): держит узлы на расстоянии друг от друга."""
    if not graph.nodes:
        return {}
    try:
        positions = nx.kamada_kawai_layout(graph.to_undirected())
    except ImportError:  # SciPy не загрузился: раскладка попроще, только на NumPy
        positions = nx.spring_layout(graph.to_undirected(), seed=42)
    return {n: (float(p[0]), float(p[1])) for n, p in positions.items()}


def _split(table: pd.DataFrame, components) -> tuple[list, pd.DataFrame]:
    """Операции внутри групп счетов: таблица проходится один раз, а не по разу на группу."""
    components = list(components)
    member = {node: i for i, nodes in enumerate(components) for node in nodes}
    group = table["sender_account"].map(member)
    inner = table[group == table["receiver_account"].map(member)]
    return components, inner.assign(group=group[inner.index].astype(int))


def suspicious_groups(analysis: Analysis) -> list[dict]:
    """Связные группы счетов по операциям высокого риска."""
    if "groups" not in analysis.cache:
        risky = analysis.transactions[analysis.transactions["risk_score"] >= HIGH]
        graph = build_graph(risky)
        components, inner = _split(risky, nx.connected_components(graph.to_undirected()))
        groups = []
        for number, operations in inner.groupby("group"):
            patterns = sorted({rule for rules in operations["rules"] for rule in rules
                               if rule != "ml_anomaly"})
            groups.append({
                "accounts": sorted(components[number]),
                "operations": len(operations),
                "amount": float(operations["amount"].sum()),
                "max_score": int(operations["risk_score"].max()),
                "patterns": patterns,
            })
        analysis.cache["groups"] = sorted(
            groups, key=lambda g: (-len(g["accounts"]), -g["amount"], g["accounts"][0]))
    return analysis.cache["groups"]


def communities(analysis: Analysis) -> list[dict]:
    """Сообщества метода Лувена на всём графе, отсортированы по доле рискованных операций."""
    if "communities" not in analysis.cache:
        graph = build_graph(analysis.transactions)
        undirected = nx.Graph()
        for u, v, data in graph.edges(data=True):
            weight = data["count"] + (undirected[u][v]["weight"]
                                      if undirected.has_edge(u, v) else 0)
            undirected.add_edge(u, v, weight=weight)
        found = nx.community.louvain_communities(undirected, weight="weight", seed=42)
        components, inner = _split(analysis.transactions, found)
        result = []
        for number, operations in inner.groupby("group"):
            high = int((operations["risk_score"] >= HIGH).sum())
            result.append({
                "accounts": sorted(components[number]),
                "operations": len(operations),
                "high_risk": high,
                "share": high / len(operations),
                "amount": float(operations["amount"].sum()),
            })
        analysis.cache["communities"] = sorted(
            result,
            key=lambda g: (-g["high_risk"], -g["share"], -g["amount"], g["accounts"][0]))
    return analysis.cache["communities"]

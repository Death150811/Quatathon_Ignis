import networkx as nx

from conftest import CHAIN, at, rules_of, run, tx
from trace_lite.network import (build_graph, route_layout, communities, flow_layout,
                                money_flow_layout, neighborhood, suspicious_groups, web_layout)


def test_direction_and_repeated_transfers():
    analysis = run([tx("R1", at(20), "X", "Y", 100), tx("R2", at(21), "X", "Y", 250)])
    graph = build_graph(analysis.transactions, analysis.accounts)
    assert graph.has_edge("X", "Y") and not graph.has_edge("Y", "X")
    assert graph["X"]["Y"]["count"] == 2 and graph["X"]["Y"]["amount"] == 350
    assert graph["X"]["Y"]["tids"] == ["R1", "R2"]


def test_neighbours_one_and_two_steps():
    analysis = run(CHAIN)
    graph = build_graph(analysis.transactions, analysis.accounts)
    one, _ = neighborhood(graph, "M2", 1)
    assert set(one) == {"M1", "M2", "M3"}
    two, _ = neighborhood(graph, "M2", 2)
    assert set(two) == {"SRC", "M1", "M2", "M3", "END"}


def test_unknown_account_and_empty_graph():
    sub, hidden = neighborhood(nx.DiGraph(), "NOBODY", 2)
    assert len(sub) == 0 and hidden == 0
    assert web_layout(sub) == {} and flow_layout(sub) == {}


def test_layouts_place_every_node(real):
    graph = build_graph(real.transactions, real.accounts)
    account = real.accounts["account"].iloc[0]
    sub, _ = neighborhood(graph, account, 2)
    for positions in (money_flow_layout(sub, account), web_layout(sub), flow_layout(sub)):
        assert set(positions) == set(sub)


def test_route_layout_keeps_the_route_and_its_neighbours(real):
    graph = build_graph(real.transactions, real.accounts)
    for chain, closed in ((real.chains[0], False), (real.cycles[0], True)):
        route = list(dict.fromkeys(chain.accounts))
        near = set(route).union(*(set(graph.successors(a)) | set(graph.predecessors(a))
                                  for a in route))
        positions = route_layout(graph.subgraph(near), route, closed)
        assert set(positions) == near
        # Точки не ложатся друг на друга.
        assert len({(round(x, 3), round(y, 3)) for x, y in positions.values()}) == len(near)


def test_intermediaries_and_chain():
    analysis = run(CHAIN)
    chain = max(analysis.chains, key=lambda c: c.hops)
    assert chain.accounts == ["SRC", "M1", "M2", "M3", "END"]
    roles = analysis.accounts.set_index("account")["role"]
    assert roles["SRC"] == "Источник" and roles["END"] == "Получатель"
    assert roles[["M1", "M2", "M3"]].tolist() == ["Посредник"] * 3


def test_chain_requires_time_order():
    times = [at(10, 12, 35), at(10, 12, 20), at(10, 12, 10), at(10, 12, 0)]
    rows = [tx(f"C{i + 1}", times[i], *CHAIN[i].split(",")[2:5]) for i in range(4)]
    analysis = run(rows)
    assert all(c.hops < 2 for c in analysis.chains)
    assert "chain" not in rules_of(analysis, "C2")


def test_slow_forwarding_is_not_a_chain():
    rows = [tx(f"C{i + 1}", at(10 + i, 12), *CHAIN[i].split(",")[2:5]) for i in range(4)]
    assert all(c.hops < 2 for c in run(rows).chains)


def test_cycle():
    rows = [tx("K1", at(10, 10), "A", "B", 300000), tx("K2", at(10, 12), "B", "C", 297000),
            tx("K3", at(10, 15), "C", "A", 294000)]
    analysis = run(rows)
    assert [c.accounts for c in analysis.cycles] == [["A", "B", "C", "A"]]
    assert "cycle" in rules_of(analysis, "K2")


def test_impossible_travel():
    far = run([tx("V1", at(20, 12), "A01", "A05", 5000, "card", "Актобе"),
               tx("V2", at(20, 12, 20), "A01", "A09", 5000, "card", "Алматы")])
    assert "impossible_travel" in rules_of(far, "V2")
    slow = run([tx("V1", at(20, 8), "A01", "A05", 5000, "card", "Актобе"),
                tx("V2", at(20, 20), "A01", "A09", 5000, "card", "Алматы")])
    assert "impossible_travel" not in rules_of(slow, "V2")


def test_groups_and_communities(real):
    groups = suspicious_groups(real)
    assert groups and all(len(g["accounts"]) >= 2 for g in groups)
    assert communities(real)

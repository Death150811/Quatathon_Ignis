"""Разбор набора данных и диагностика правил -> reports/data_analysis.md.

Все числа в отчёте считаются этим скриптом из файла; вручную ничего не вписано.
Запуск:  python scripts/analyze_dataset.py [путь_к_transactions.csv]
"""

from __future__ import annotations

import sys
from datetime import timedelta
from pathlib import Path

import networkx as nx

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from trace_lite import Analysis, LoadResult, analyze, load_csv  # noqa: E402
from trace_lite.cases import KINDS, TITLES, Case, build_cases  # noqa: E402
from trace_lite.context import Context, money  # noqa: E402
from trace_lite.diagnostics import rule_combinations, rule_overlaps, rule_statistics  # noqa: E402
from trace_lite.network import build_graph  # noqa: E402
from trace_lite.scoring import HIGH, MEDIUM, has_behaviour, noisy_or, round_score  # noqa: E402
from trace_lite.summary import by_age, by_channel, by_city, by_hour, file_facts  # noqa: E402

TARGET = ROOT / "reports" / "data_analysis.md"


def table(headers: list, rows: list[list]) -> str:
    lines = ["| " + " | ".join(str(h) for h in headers) + " |", "|" + "---|" * len(headers)]
    lines += ["| " + " | ".join(str(c) for c in row) + " |" for row in rows]
    return "\n".join(lines) + "\n"


def short(ids, limit: int = 12) -> str:
    ids = sorted(ids)
    return ", ".join(ids[:limit]) + (f" … (всего {len(ids)})" if len(ids) > limit else "")


def scores_of(analysis: Analysis) -> dict[str, int]:
    return dict(zip(analysis.transactions["transaction_id"], analysis.transactions["risk_score"]))


def operations_with(analysis: Analysis, rule: str) -> list[str]:
    return [tid for tid, signals in analysis.signals.items()
            if any(s.rule == rule for s in signals)]


def score_without(analysis: Analysis, tid: str, rule: str) -> int:
    return round_score(noisy_or(s.contribution for s in analysis.signals[tid] if s.rule != rule))


def high_by_kind(analysis: Analysis, cases: list[Case]) -> dict[str, list[str]]:
    """Операции 70+ по виду дела, в которое они вошли."""
    score = scores_of(analysis)
    groups: dict[str, list[str]] = {}
    seen: set[str] = set()
    for case in cases:
        for tid in case.tids:
            if score[tid] >= HIGH and tid not in seen:
                seen.add(tid)
                groups.setdefault(case.kind, []).append(tid)
    return groups


# --- кандидаты в собственные признаки, которые в систему не вошли ---------------


def reciprocal(ctx: Context) -> set[str]:
    """A -> B и крупный возврат B -> A в течение суток."""
    found: set[str] = set()
    for t in ctx.tx:
        if t.amount < ctx.p75:
            continue
        for u in ctx.outgoing(t.receiver, t.time, t.time + timedelta(hours=24)):
            if u.receiver == t.sender and u.time > t.time and u.amount >= 0.5 * t.amount:
                found |= {t.tid, u.tid}
    return found


def channel_switch(ctx: Context) -> set[str]:
    """Крупный перевод через канал, которым счёт раньше не пользовался."""
    found = set()
    for outgoing in ctx.out_by.values():
        used: set[str] = set()
        for t in outgoing:
            if len(used) == 1 and t.channel not in used and t.amount >= ctx.p75:
                found.add(t.tid)
            used.add(t.channel)
    return found


# --- разделы отчёта -------------------------------------------------------------


def contents(source: Path, loaded: LoadResult, analysis: Analysis) -> list[str]:
    t, facts = analysis.transactions, file_facts(analysis)
    senders, receivers = set(t["sender_account"]), set(t["receiver_account"])
    amounts = t["amount"]
    out = [
        "# Разбор данных и диагностика правил\n",
        f"Файл: `{source.name}`. Отчёт создаётся командой `python scripts/analyze_dataset.py`.\n",
        "Разметки мошеннических операций в файле нет, поэтому точность и полнота здесь не "
        "считаются. Всё ниже описывает статистические аномалии, а не доказанное мошенничество.\n",
        "## 1. Что лежит в файле\n",
        table(["показатель", "значение"], [
            ["операций", facts["operations"]],
            ["строк с ошибками", len(loaded.skipped)],
            ["повторов transaction_id", int(t["transaction_id"].duplicated().sum())],
            ["период", f"{facts['start']:%d.%m.%Y %H:%M} – {facts['end']:%d.%m.%Y %H:%M}"],
            ["счетов всего / отправителей / получателей",
             f"{facts['accounts']} / {facts['senders']} / {facts['receivers']}"],
            ["только получают / только отправляют",
             f"{len(receivers - senders)} / {len(senders - receivers)}"],
            ["общая сумма", money(facts["total"])],
            ["среднее / медиана", f"{money(facts['mean'])} / {money(facts['median'])}"],
            ["минимум / максимум", f"{money(amounts.min())} / {money(amounts.max())}"],
            ["перцентили 25 / 75 / 90 / 97",
             " / ".join(money(amounts.quantile(q)) for q in (0.25, 0.75, 0.9, 0.97))],
            ["ночные операции (00:00–05:59)", int((t["timestamp"].dt.hour < 6).sum())],
        ]),
        "### Канал, город, возраст счёта, час\n",
        "Те же сводки показывают приложение и сайт. Столбец «70+» — сколько операций получили "
        "высокую оценку. Это следствие найденных схем, а не причина: канал сам риска не "
        "добавляет (он только меняет силу «невозможного перемещения»), а город и возраст счёта "
        "без необычного поведения высокого риска не дают.\n",
    ]
    for name, summary in (("канал", by_channel), ("город", by_city),
                          ("возраст счёта отправителя", by_age)):
        out.append(table([name, "операций", "сумма", "70+"], [
            [row.name, row.operations, money(row.amount), row.high]
            for row in summary(analysis).itertuples(index=False)]))
    hours = by_hour(analysis)
    out.append(table(["час", *hours["name"]], [
        ["операций", *hours["operations"]],
        ["сумма, тыс ₸", *(f"{amount / 1000:.0f}" for amount in hours["amount"])],
        ["70+", *hours["high"]]]))
    return out


def behaviour(analysis: Analysis) -> list[str]:
    t = analysis.transactions
    per_sender = t.groupby("sender_account").size()
    home = t.groupby("sender_account")["city"].agg(
        lambda s: s.value_counts(normalize=True).iloc[0])
    return [
        "## 2. Поведение счетов\n",
        f"Переводов на отправителя: медиана {per_sender.median():.0f}, максимум "
        f"{per_sender.max()}. Счетов с одним-двумя исходящими переводами: "
        f"{(per_sender <= 2).sum()}. Их «обычная сумма» ненадёжна, поэтому для них берётся медиана "
        "по всему файлу.\n",
        f"Медианная доля операций счёта из одного города: {home.median():.0%}. Город — устойчивая "
        "характеристика счёта, поэтому резкая смена города заметна.\n",
    ]


def network(analysis: Analysis) -> list[str]:
    graph = build_graph(analysis.transactions, analysis.accounts)
    strong = [c for c in nx.strongly_connected_components(graph) if len(c) > 1]
    long_chains = [c for c in analysis.chains if c.hops >= 3]
    risk = analysis.accounts.set_index("account")["risk_score"]

    def top(ranking) -> list[tuple]:
        return sorted(ranking, key=lambda x: (-x[1], x[0]))[:10]

    popular = top(graph.in_degree())
    out = [
        "## 3. Граф переводов\n",
        table(["метрика", "значение"], [
            ["узлов (счетов)", graph.number_of_nodes()],
            ["рёбер (пар отправитель–получатель)", graph.number_of_edges()],
            ["плотность", f"{nx.density(graph):.4f}"],
            ["компонент слабой связности", nx.number_weakly_connected_components(graph)],
            ["компонент сильной связности из 2+ счетов", len(strong)],
            ["счетов в крупнейшей из них", max((len(c) for c in strong), default=0)],
            ["цепочек из 3+ переводов", len(long_chains)],
            ["круговых переводов с учётом времени", len(analysis.cycles)],
            ["счетов, похожих на торговые", len(analysis.merchants)],
        ]),
        "Сильная связность без учёта времени почти ничего не значит: в большой компоненте "
        "«круги» есть у множества обычных счетов. Поэтому цепочки и круги ищутся только с учётом "
        "порядка переводов, пауз и сумм.\n",
    ]
    for title, ranking in (
        ("сколько разных счетов переводили этому", popular),
        ("скольким разным счетам переводил этот", top(graph.out_degree())),
        ("доля кратчайших путей через счёт (betweenness)",
         top(nx.betweenness_centrality(graph).items())),
    ):
        out += [f"**Первые десять: {title}**\n",
                table(["счёт", "значение", "риск счёта", "торговый?"], [
                    [a, f"{v:.3f}" if isinstance(v, float) else v, risk[a],
                     "да" if a in analysis.merchants else ""] for a, v in ranking])]
    shops = sum(a in analysis.merchants for a, _ in popular)
    out.append(f"Из десяти счетов, которым переводит больше всего людей, торговых: {shops}. "
               "Поэтому сама по себе «популярность» счёта риск не повышает.\n")
    return out


def own_features(ctx: Context, analysis: Analysis) -> list[str]:
    score = scores_of(analysis)
    rows, hits = [], {}
    for name, rule in (("Невозможное перемещение (взят, главный)", "impossible_travel"),
                       ("Круговой перевод (взят)", "cycle"),
                       ("Раздробили и собрали (взят)", "split_merge")):
        found = hits[rule] = operations_with(analysis, rule)
        without = {tid: score_without(analysis, tid, rule) for tid in found}
        rows.append([name, len(found), sum(score[x] >= HIGH for x in found),
                     sum(score[x] >= HIGH > without[x] for x in found),
                     sum(without[x] < MEDIUM for x in found)])
    mutual = reciprocal(ctx)
    for name, ids in (("Взаимные переводы A↔B за сутки (отклонён)", mutual),
                      ("Крупный перевод через новый канал (отклонён)", channel_switch(ctx))):
        rows.append([name, len(ids), sum(score[x] >= HIGH for x in ids), "—", "—"])

    travel = hits["impossible_travel"]
    hidden = [x for x in travel if score_without(analysis, x, "impossible_travel") < MEDIUM]
    amounts = analysis.transactions.set_index("transaction_id").loc[hidden, "amount"]
    linked = any(s.related for x in hidden for s in analysis.signals[x]
                 if s.rule != "impossible_travel")
    capped = [x for x in travel if score[x] == HIGH - 1 and not has_behaviour(analysis.signals[x])]
    return [
        "## 4. Выбор собственного признака\n",
        "Для каждого кандидата: сколько операций он отмечает и что изменится, если его убрать.\n",
        table(["кандидат", "отмечает", "из них 70+", "70+ только благодаря ему",
               f"без него были бы ниже {MEDIUM}"], rows),
        "**Почему главный — невозможное перемещение.** Без него операции "
        f"{short(hidden) or '—'} не попали бы даже в средний риск: суммы небольшие"
        + (f" ({money(amounts.min())} – {money(amounts.max())})" if len(amounts) else "")
        + ("" if linked else ", ни серии, ни цепочки в них нет")
        + ". Круги и «раздробили и собрали» чаще подтверждают и объясняют то, что уже заметно по "
        "суммам и пересылкам.\n",
        ("Взаимных переводов в этом файле не нашлось, поэтому признак ничего не добавляет. "
         if not mutual else
         "Взаимные переводы отклонены: это пересекается с кругами и обычными займами. ")
        + "Смена канала отклонена: канал не должен быть основанием для риска, а люди меняют "
        "его свободно.\n",
        "**Этическое ограничение.** Признак опирается на город, поэтому без признака поведения "
        f"оценка не поднимается выше {HIGH - 1}. Под ограничение попали: "
        f"{short(capped) or 'нет таких операций'}.\n",
    ]


def outcome(analysis: Analysis, cases: list[Case]) -> list[str]:
    t, accounts = analysis.transactions, analysis.accounts
    score = scores_of(analysis)
    bins = [(0, 0), (1, 19), (20, 39), (40, 69), (70, 79), (80, 89), (90, 100)]
    groups = high_by_kind(analysis, cases)
    return [
        "## 5. Что получилось\n",
        table(["оценка", *[f"{a}–{b}" if a != b else a for a, b in bins]],
              [["операций", *[int(t["risk_score"].between(a, b).sum()) for a, b in bins]]]),
        f"Операций {HIGH}+: **{(t['risk_score'] >= HIGH).sum()}**, {MEDIUM}–{HIGH - 1}: "
        f"**{t['risk_score'].between(MEDIUM, HIGH - 1).sum()}**, ниже {MEDIUM}: "
        f"**{(t['risk_score'] < MEDIUM).sum()}**. Счетов: высокий риск "
        f"{(accounts['risk_score'] >= HIGH).sum()}, средний "
        f"{accounts['risk_score'].between(MEDIUM, HIGH - 1).sum()}, низкий "
        f"{(accounts['risk_score'] < MEDIUM).sum()}.\n",
        f"Операции {HIGH}+, связанные друг с другом, собраны в **{len(cases)}** дел:\n",
        table(["схема", "дел", f"операций {HIGH}+", "примеры"], [
            [title, sum(c.kind == kind for c in cases), len(groups[kind]), short(groups[kind], 8)]
            for kind, title, _ in KINDS if kind in groups]),
        "### Все дела\n",
        table(["дело", "схема", "что случилось", "операций", "оценка", "начало"], [
            [c.number, c.title, c.summary, len(c.tids), c.score, f"{c.start:%d.%m %H:%M}"]
            for c in cases]),
        "В деле может быть больше операций, чем операций 70+: сбор и раздача показываются "
        "целиком. " + _lower_in_cases(cases, score) + "\n",
        "### Цепочки из 3+ переводов и круги\n",
        table(["маршрут", "сумма", "минут", "операции"], [
            [" → ".join(c.accounts), money(c.amount), int(c.duration.total_seconds() // 60),
             ", ".join(x.tid for x in c.txs)]
            for c in [c for c in analysis.chains if c.hops >= 3] + analysis.cycles]),
    ]


def _lower_in_cases(cases: list[Case], score: dict[str, int]) -> str:
    lower = [tid for c in cases for tid in c.tids if score[tid] < HIGH]
    return (f"Операций ниже {HIGH} в делах: {len(lower)} ({short(lower)})." if lower
            else "В этом файле таких операций нет.")


def diagnostics(analysis: Analysis) -> list[str]:
    return [
        "## 6. Как сработали правила\n",
        table(["правило", "вес", "операций", "доля файла", f"из них {HIGH}+", "средний вклад",
               f"{HIGH}+ только благодаря ему"], [
            [("⭐ " if r.own else "") + r.title, f"{r.weight:.2f}", r.operations,
             f"{r.operations / len(analysis.transactions):.1%}", r.high_risk,
             f"{r.mean_contribution:.2f}", r.high_only_thanks_to_rule]
            for r in rule_statistics(analysis).itertuples()]),
        "⭐ — собственный признак, которого нет в примерах задания.\n",
        f"### Частые сочетания ({HIGH}+)\n",
        table(["сочетание", "операций"], rule_combinations(analysis).values.tolist()),
        "### Какие правила срабатывают вместе (все операции)\n",
        table(["правило", "вместе с", "операций"], rule_overlaps(analysis).values.tolist()),
    ]


def honest(analysis: Analysis, cases: list[Case]) -> list[str]:
    score = scores_of(analysis)
    noted: dict[str, list[str]] = {}
    for row in analysis.transactions.itertuples():
        for note in row.notes:
            key = ("массовая выплата" if "выплату" in note else
                   "покупка у торгового счёта" if "торговый" in note else
                   "постоянные плательщики" if "много дней" in note else "общий сбор")
            noted.setdefault(key, []).append(row.transaction_id)
    single = high_by_kind(analysis, cases).get("single", [])
    young = [x for x in operations_with(analysis, "young_account") if score[x] >= HIGH]
    alone = [x for x in young if not has_behaviour(analysis.signals[x])]
    return [
        "## 7. Где возможна ложная тревога\n",
        "Ситуации, которые система узнала как возможные обычные и пометила:\n",
        table(["ситуация", "операций", f"из них {HIGH}+", "наибольшая оценка", "примеры"], [
            [name, len(ids), sum(score[x] >= HIGH for x in ids), max(score[x] for x in ids),
             short(ids, 6)] for name, ids in sorted(noted.items(), key=lambda x: -len(x[1]))]),
        f"Самые спорные из {HIGH}+ — дела «{TITLES['single']}»: {short(single) or 'нет'}. Это "
        "может быть честная крупная покупка или возврат долга: назначения платежа в файле нет.\n",
        f"Возраст счёта участвует в оценке {len(young)} операций {HIGH}+. Из них без признака "
        f"поведения: {len(alone)}. Это гарантирует код и проверяют тесты.\n",
    ]


def main() -> int:
    source = Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT / "data" / "transactions.csv"
    loaded = load_csv(source)
    analysis = analyze(loaded.df)
    ctx, cases = Context(loaded.df), build_cases(analysis)
    parts = [
        *contents(source, loaded, analysis), *behaviour(analysis), *network(analysis),
        *own_features(ctx, analysis), *outcome(analysis, cases), *diagnostics(analysis),
        *honest(analysis, cases),
    ]
    TARGET.write_text("\n".join(parts), encoding="utf-8", newline="\n")
    print(f"Сохранено: {TARGET}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

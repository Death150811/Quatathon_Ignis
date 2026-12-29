"""Диагностика правил: сколько раз сработали, какой вклад, что меняется без них."""

from __future__ import annotations

from collections import Counter
from itertools import combinations

import pandas as pd

from .engine import Analysis
from .rules import RULES
from .scoring import HIGH, score_signals


def rule_statistics(analysis: Analysis) -> pd.DataFrame:
    """Для каждого правила: охват, средний вклад и что изменится без него."""
    scores = analysis.transactions.set_index("transaction_id")["risk_score"].to_dict()
    rows = []
    for rule in RULES.values():
        hits = {tid: s for tid, signals in analysis.signals.items()
                for s in signals if s.rule == rule.id}
        lost = 0
        for tid in hits:
            without = score_signals([s for s in analysis.signals[tid] if s.rule != rule.id])
            lost += scores[tid] >= HIGH > without
        rows.append({
            "rule": rule.id,
            "title": rule.title,
            "weight": rule.weight,
            "own": rule.own,
            "operations": len(hits),
            "high_risk": sum(scores[t] >= HIGH for t in hits),
            "mean_contribution": (
                sum(s.contribution for s in hits.values()) / len(hits) if hits else 0.0),
            "high_only_thanks_to_rule": lost,
        })
    return pd.DataFrame(rows)


def rule_combinations(analysis: Analysis, top: int = 10) -> pd.DataFrame:
    """Самые частые наборы признаков среди операций высокого риска."""
    high = analysis.transactions[analysis.transactions["risk_score"] >= HIGH]
    counts = Counter(tuple(sorted(r for r in rules if r != "ml_anomaly"))
                     for rules in high["rules"])
    return pd.DataFrame([
        {"combination": " + ".join(RULES[r].title for r in combo), "operations": n}
        for combo, n in counts.most_common(top)
    ])


def rule_overlaps(analysis: Analysis, top: int = 10) -> pd.DataFrame:
    """Пары признаков, которые чаще всего срабатывают вместе (все операции)."""
    counts: Counter = Counter()
    for rules in analysis.transactions["rules"]:
        counts.update(combinations(sorted(r for r in rules if r != "ml_anomaly"), 2))
    return pd.DataFrame([
        {"first": RULES[a].title, "second": RULES[b].title, "operations": n}
        for (a, b), n in counts.most_common(top)
    ])

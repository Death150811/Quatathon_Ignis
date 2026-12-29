"""Из сигналов в оценку 0..100 с уровнем и причинами.

Формула («вероятностное ИЛИ»): score = 100 * (1 - произведение (1 - вес * сила)).
Каждый независимый признак поднимает оценку, но она никогда не превышает 100,
а похожие признаки не складываются линейно.

Этическое ограничение: город, возраст счёта и канал не могут быть единственным
основанием высокого риска. Признакам, которые на них опираются (sensitive), нужен
хотя бы один поведенческий признак; подсказка модели таким подтверждением не считается.
"""

from __future__ import annotations

from math import floor, prod

from .rules import RULES, Signal

MEDIUM, HIGH = 40, 70
MIN_BEHAVIOUR = 0.05  # меньший вклад поведения подтверждением не считаем
NO_SIGNALS = "признаков риска не найдено"
LEVELS = {"high": "высокий", "medium": "средний", "low": "низкий"}


def level(score: int) -> str:
    return LEVELS["high" if score >= HIGH else "medium" if score >= MEDIUM else "low"]


def noisy_or(contributions) -> float:
    return 100 * (1 - prod(1 - c for c in contributions))


def round_score(value: float) -> int:
    return max(0, min(100, floor(round(value, 6) + 0.5)))


def has_behaviour(signals) -> bool:
    """Есть ли признак поведения, не связанный с городом, возрастом счёта или моделью."""
    return sum(s.contribution for s in signals
               if not RULES[s.rule].sensitive and s.rule != "ml_anomaly") >= MIN_BEHAVIOUR


def score_signals(signals: list[Signal]) -> int:
    score = round_score(noisy_or(s.contribution for s in signals))
    if score >= HIGH and not has_behaviour(signals):
        score = HIGH - 1
    return score


# При близких вкладах схема («цепочка», «круг») объясняет больше, чем размер суммы.
EXPLAIN_FIRST = {
    "cycle", "split_merge", "chain", "transit", "collector_out", "collector_forwarded",
    "impossible_travel",
}


def top_reasons(signals: list[Signal], limit: int = 3) -> list[str]:
    """Самые весомые причины. Модель называем, только если других причин мало."""
    ordered = sorted(signals, key=lambda s: (
        s.rule == "ml_anomaly",
        -(s.contribution + (0.15 if s.rule in EXPLAIN_FIRST else 0)),
        s.rule,
    ))
    return [s.text for s in ordered[:limit]] or [NO_SIGNALS]


def calculate_transaction_risk(signals: list[Signal]) -> dict:
    """Оценка одной операции по сработавшим сигналам."""
    score = score_signals(signals)
    ordered = sorted(signals, key=lambda s: -s.contribution)
    return {
        "risk_score": score,
        "risk_level": level(score),
        "risk_reasons": top_reasons(signals),
        "detected_patterns": [s.rule for s in ordered],
        "features": {s.rule: round(s.contribution, 3) for s in ordered},
    }

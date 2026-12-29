"""Очередь дел, которая учится на решениях аналитика.

Аналитик отмечает разобранное дело: подозрение подтвердилось или перевод оказался обычным.
Каждое оставшееся дело сравнивается с решёнными: похожее на подтверждённые поднимается в очереди,
похожее на обычные опускается. Меняется только порядок дел, оценки операций и results.csv
остаются прежними. Город, канал и возраст счёта в сравнение не входят.

Всё считается на этом устройстве. На сайте тот же расчёт повторяет site/learning.js, совпадение
проверяет tests/test_learning.py. Польза измерена в docs/learning.md.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from math import exp, floor, log, log1p, log2

from .cases import KINDS, Case, build_cases
from .engine import Analysis
from .rules import RULES
from .scoring import HIGH

WIDTH = 0.4  # на каком расстоянии дела ещё считаются похожими
SAME = 0.4  # с какой близости дело называем похожим в тексте
KIND_WEIGHT = 0.4
SINGLE = 0.3  # доверие к одиночному переводу, пока решений нет: схемы важнее
LOWEST, HIGHEST = 0.5, 0.9  # то же для схемы с оценкой 70 и 100

TRAIT_RULES = [r.id for r in RULES.values() if not r.sensitive]
TRAIT_KINDS = [kind for kind, _, _ in KINDS if kind != "travel"]  # travel опирается на город


@dataclass
class Hint:
    """Что говорят о деле прошлые решения."""
    chance: float  # доля подтверждений среди похожих дел вместе с исходным доверием
    like: int = 0  # номер самого похожего решённого дела, 0: похожих нет
    confirmed: bool = False  # подтвердилось ли оно
    text: str = ""


def traits(analysis: Analysis, case: Case) -> list[float]:
    """Дело в виде чисел: сила признаков, размер, длительность, сумма и вид схемы."""
    strength = dict.fromkeys(TRAIT_RULES, 0.0)
    for tid in case.tids:
        for signal in analysis.signals[tid]:
            if signal.rule in strength:
                strength[signal.rule] = max(strength[signal.rule], signal.contribution)
    minutes = (case.end - case.start).total_seconds() / 60
    usual = float(analysis.transactions["amount"].median())
    numbers = [*strength.values(), log2(len(case.tids)) / 3, log1p(minutes) / 8,
               log(case.amount / usual) / 4,
               *(KIND_WEIGHT * (case.kind == kind) for kind in TRAIT_KINDS)]
    return [round(x, 4) for x in numbers]


def all_traits(analysis: Analysis) -> dict[int, list[float]]:
    if "traits" not in analysis.cache:
        analysis.cache["traits"] = {c.number: traits(analysis, c) for c in build_cases(analysis)}
    return analysis.cache["traits"]


def closeness(a: Sequence[float], b: Sequence[float]) -> float:
    """1 у одинаковых дел, к нулю у непохожих."""
    return exp(-sum((x - y) ** 2 for x, y in zip(a, b, strict=True)) / (2 * WIDTH ** 2))


def _trust(case: Case) -> float:
    """Доверие к делу до первых решений: по оценке, одиночные переводы в конце."""
    if case.kind == "single":
        return SINGLE
    return LOWEST + (HIGHEST - LOWEST) * (case.score - HIGH) / (100 - HIGH)


def hint(analysis: Analysis, case: Case, decided: Mapping[int, bool]) -> Hint:
    """decided: номер дела -> подтвердилось ли подозрение. Само дело в расчёт не входит."""
    known, own = all_traits(analysis), all_traits(analysis)[case.number]
    near = {n: closeness(own, known[n]) for n in decided if n != case.number}
    votes = _trust(case) + sum(near[n] for n in near if decided[n])
    chance = votes / (1 + sum(near.values()))
    if not near or max(near.values()) < SAME:
        return Hint(chance)
    like = max(near, key=lambda n: (near[n], -n))
    shared = sorted((i for i in range(len(TRAIT_RULES)) if min(own[i], known[like][i]) > 0),
                    key=lambda i: (-min(own[i], known[like][i]), i))[:2]
    names = " и ".join(f"«{RULES[TRAIT_RULES[i]].title}»" for i in shared)
    text = (f"Похоже на дело {like}, где "
            + ("подозрение подтвердилось" if decided[like] else "перевод оказался обычным")
            + (f". Общее: {names}." if names else "."))
    return Hint(chance, like, decided[like], text)


def queue(analysis: Analysis, decided: Mapping[int, bool]) -> list[tuple[Case, Hint]]:
    """Неразобранные дела в том порядке, в котором их стоит открывать."""
    left = [(c, hint(analysis, c, decided)) for c in build_cases(analysis)
            if c.number not in decided]
    if not decided:
        return left
    return sorted(left, key=lambda x: (-floor(x[1].chance * 1000 + 0.5), x[0].number))


def agreement(analysis: Analysis, decided: Mapping[int, bool]) -> tuple[int, int]:
    """Сколько раз подсказка совпала с решением, если смотреть только на решения до него.
    Считаются дела, для которых к тому моменту нашлось похожее."""
    cases, before = build_cases(analysis), {}
    hits = total = 0
    for number, confirmed in decided.items():
        found = hint(analysis, cases[number - 1], before)
        if found.like:
            total += 1
            hits += (found.chance >= 0.5) == confirmed
        before[number] = confirmed
    return hits, total


def advice_text(analysis: Analysis, decided: Mapping[int, bool]) -> tuple[str, list[int]]:
    """Какое дело открыть дальше и почему: одна фраза и порядок остальных."""
    left = queue(analysis, decided)
    if not left:
        return ("Все дела этого файла разобраны." if decided else "Дел в этом файле нет."), []
    case, found = left[0]
    if not decided:
        text = (f"Начните с дела {case.number}, оно первое по оценке. Отметьте в нём решение, "
                "и порядок остальных дел начнёт подстраиваться.")
    else:
        text = (f"Дальше дело {case.number}. "
                + (found.text or "По вашим решениям оно важнее остальных, но явно похожих "
                   "среди решённых пока нет."))
    return text, [c.number for c, _ in left]

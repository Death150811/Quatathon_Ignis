"""Простая ML-модель без учителя: Isolation Forest.

Модель смотрит только на поведение (сумма, время, частота, связи).
Город, канал и возраст счёта в неё не передаются.
Вес сигнала мал: одна только модель не может сделать оценку высокой.

Модель написана на NumPy (алгоритм Liu, Ting, Zhou, 2008), без scikit-learn: на части
компьютеров с Windows его библиотеки блокирует политика управления приложениями.
"""

from __future__ import annotations

from collections import Counter
from datetime import timedelta
from math import ceil, cos, log, log1p, log2, pi, sin

import numpy as np
from .rules import Env, Findings

MIN_ROWS = 100
TOP_SHARE = 0.03
TREES = 200
SAMPLE = 256
SEED = 42


def _average_path(n: int) -> float:
    """Средняя длина пути неудачного поиска в двоичном дереве из n точек."""
    if n <= 1:
        return 0.0
    if n == 2:
        return 1.0
    return 2 * (log(n - 1) + 0.5772156649015329) - 2 * (n - 1) / n


def isolation_scores(x: np.ndarray) -> np.ndarray:
    """Чем меньше значение (от -1 до 0), тем проще отделить точку от остальных."""
    rng = np.random.default_rng(SEED)
    size = min(SAMPLE, len(x))
    depth_limit = ceil(log2(size))
    total = np.zeros(len(x))

    def grow(sample: np.ndarray, rows: np.ndarray, depth: int) -> None:
        low, high = sample.min(axis=0), sample.max(axis=0)
        usable = np.flatnonzero(high > low)
        if depth >= depth_limit or len(sample) <= 1 or not len(usable):
            total[rows] += depth + _average_path(len(sample))
            return
        column = rng.choice(usable)
        # Разрез строго ниже максимума: при почти равных значениях округление
        # иначе оставило бы одну из веток пустой.
        cut = min(rng.uniform(low[column], high[column]), np.nextafter(high[column], low[column]))
        left, to_left = sample[:, column] <= cut, x[rows, column] <= cut
        grow(sample[left], rows[to_left], depth + 1)
        grow(sample[~left], rows[~to_left], depth + 1)

    for _ in range(TREES):
        grow(x[rng.choice(len(x), size, replace=False)], np.arange(len(x)), 0)
    return -np.power(2.0, -total / TREES / _average_path(size))


def features(env: Env) -> np.ndarray:
    ctx = env.ctx
    rows = []
    seen: set[tuple[str, str]] = set()
    windows = {}  # получатель -> [начало окна, конец окна, отправители за сутки]
    for t in ctx.tx:
        usual, count = ctx.usual_amount(t)
        usual = usual if count >= 2 else ctx.p50
        last = ctx.last_incoming(t.sender, t.time)
        recent = last is not None and t.time - last.time <= timedelta(days=2)
        since_in = (t.time - last.time).total_seconds() / 60 if recent else 2880
        # Разные отправители получателю за сутки: окно сдвигается вместе со временем.
        incoming = ctx.in_by[t.receiver]
        state = windows.setdefault(t.receiver, [0, 0, Counter()])
        start, end, senders = state
        while end < len(incoming) and incoming[end].time <= t.time:
            senders[incoming[end].sender] += 1
            end += 1
        while incoming[start].time < t.time - timedelta(days=1):
            senders[incoming[start].sender] -= 1
            if not senders[incoming[start].sender]:
                del senders[incoming[start].sender]
            start += 1
        state[:2] = start, end
        angle = 2 * pi * (t.time.hour + t.time.minute / 60) / 24
        rows.append([
            log1p(t.amount),
            log1p(t.amount / usual),
            sin(angle),
            cos(angle),
            ctx.count_outgoing(t.sender, t.time - timedelta(hours=1), t.time),
            len(senders),
            log1p(since_in),
            0.0 if (t.sender, t.receiver) in seen else 1.0,
        ])
        seen.add((t.sender, t.receiver))
    return np.array(rows)


def anomaly_rule(env: Env, out: Findings) -> None:
    if len(env.ctx.tx) < MIN_ROWS:
        return
    x = features(env)
    scores = isolation_scores(x)  # чем меньше, тем необычнее
    cut_top, cut_any = np.quantile(scores, [TOP_SHARE / 3, TOP_SHARE])
    for t, score in zip(env.ctx.tx, scores):
        if score <= cut_any and t.i not in env.batch:
            out.add(t, "ml_anomaly", 1.0 if score <= cut_top else 0.6,
                    "сочетание суммы, времени и связей редкое для этого файла (подсказка модели)")

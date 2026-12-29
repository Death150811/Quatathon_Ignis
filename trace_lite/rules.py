"""Правила риска. Каждое правило выдаёт сигналы с объяснением простыми словами.

Сигнал = какое правило сработало, насколько сильно (0..1) и почему.
Веса правил собраны в RULES, итоговая оценка считается в scoring.py.
"""

from __future__ import annotations

from bisect import bisect_left, bisect_right, insort
from collections import Counter, defaultdict
from dataclasses import dataclass, field, replace
from datetime import timedelta
from itertools import islice
from math import floor, log10

import numpy as np

from .chains import CHAIN_WINDOW, MAX_FORWARD, Chain, ChainIndex
from .context import Context, Tx, minutes, money, pause, plural
from .geo import coordinates, distance_km


@dataclass(frozen=True)
class Rule:
    id: str
    title: str
    weight: float
    description: str
    own: bool = False  # наш признак, которого нет в примерах задания
    sensitive: bool = False  # опирается на город / возраст / канал: нужен ещё поведенческий признак


RULES = {
    r.id: r
    for r in [
        Rule("amount_spike", "Сумма выше обычной", 0.65,
             "Сумма в несколько раз больше медианы остальных переводов этого счёта."),
        Rule("new_receiver", "Новый получатель", 0.20,
             "Крупный или серийный перевод тому, кому счёт раньше не платил."),
        Rule("night", "Ночная операция", 0.30, "Перевод между 00:00 и 06:00."),
        Rule("burst", "Серия переводов", 0.50,
             "Три и более перевода разным получателям с паузами до 10 минут."),
        Rule("drain", "Крупная раздача новым получателям", 0.50,
             "Три и более новых получателя за 3 часа на сумму в 10+ раз больше обычного перевода."),
        Rule("below_threshold", "Дробление под порог", 0.75,
             "Суммы чуть ниже круглого порога; сильнее всего, если повторяются за сутки."),
        Rule("transit_in", "Деньги сразу ушли дальше", 0.35,
             "Получатель вскоре переслал почти всю сумму: обычно за час, новый счёт за сутки."),
        Rule("transit", "Транзитный перевод", 0.60,
             "Счёт пересылает только что полученные деньги."),
        Rule("chain", "Цепочка посредников", 0.60,
             "Перевод входит в цепочку из трёх и более переводов: с паузами до часа или до "
             "6 часов, если сумма почти не меняется."),
        Rule("collector_in", "Много отправителей на один счёт", 0.45,
             "За сутки на счёт перевели четыре и более разных людей."),
        Rule("collector_forwarded", "Взнос в сбор, который вывели", 0.55,
             "Перевод на счёт, который собрал деньги от многих и отправил почти всё дальше."),
        Rule("collector_out", "Вывод собранных денег", 0.75,
             "Счёт переводит дальше почти всё, что получил от многих людей."),
        Rule("cycle", "Круговой перевод", 0.75,
             "Деньги прошли через других и вернулись отправителю (A > B > C > A).", own=True),
        Rule("split_merge", "Раздробили и собрали", 0.55,
             "Сумму дробят по нескольким счетам, которые отправляют всё на один счёт.", own=True),
        Rule("impossible_travel", "Невозможное перемещение", 0.70,
             "Один счёт проводит операции в далёких городах быстрее, чем можно доехать.",
             own=True, sensitive=True),
        Rule("young_account", "Молодой счёт и крупная сумма", 0.30,
             "Крупный перевод со счёта или на счёт младше 30 дней.", sensitive=True),
        Rule("ml_anomaly", "Нетипично по модели", 0.15,
             "Isolation Forest считает сочетание сумм, времени и связей редким."),
    ]
}

# Как то же поведение может объясняться честно (показываем аналитику).
INNOCENT = {
    "amount_spike": "крупная покупка (машина, ремонт, жильё) или возврат долга",
    "new_receiver": "новый продавец, арендодатель или знакомый",
    "night": "человек в дороге, в ночную смену или в другом часовом поясе",
    "burst": "раздача долгов или взносов нескольким людям подряд",
    "drain": "человек платит сразу нескольким мастерам или продавцам, например после ремонта "
             "или свадьбы",
    "below_threshold": "платежи частями из-за лимита банковского приложения",
    "transit_in": "деньги передали родственнику, который сразу оплатил покупку",
    "transit": "посредничество по просьбе близких, перевод между своими картами",
    "chain": "расчёты внутри компании друзей или семьи",
    "collector_in": "сбор на подарок, взнос класса, предзаказ у частного продавца",
    "collector_forwarded": "организатор сбора оплатил покупку собранными деньгами",
    "collector_out": "организатор сбора оплатил покупку собранными деньгами",
    "cycle": "взаимные займы и возвраты между знакомыми",
    "split_merge": "общая оплата, для которой деньги сначала раздали участникам",
    "impossible_travel": "картой пользуется член семьи в другом городе или неверно указан "
                         "город терминала",
    "young_account": "клиент недавно открыл счёт и переносит на него накопления",
}

ROUND_THRESHOLDS = [50_000, 100_000, 200_000, 500_000, 1_000_000, 2_000_000, 5_000_000]
YOUNG_DAYS = 30
BURST_GAP = timedelta(minutes=10)
COLLECT_WINDOW = timedelta(hours=24)
CASHOUT_LOOKBACK = timedelta(days=7)
CASHOUT_SPLIT = timedelta(hours=6)  # вывод может идти несколькими частями
CASHOUT_SENDERS = 4
CASHOUT_MIN_PART = 0.15  # мелкие траты не считаются частями вывода
REGULAR_DAMP = 0.7  # постоянные плательщики: репетитор, кружок, площадка объявлений
SHARED_DAMP = 0.6  # по одному переводу от разных людей: возможно, платят поровну
MAX_SPEED_KMH = 800
MIN_DISTANCE_KM = 300


MAX_RELATED = 200  # сколько связанных операций запоминать в одном сигнале


@dataclass(frozen=True)
class Signal:
    rule: str
    strength: float
    text: str
    related: tuple[str, ...] = ()  # номера связанных транзакций

    @property
    def contribution(self) -> float:
        return RULES[self.rule].weight * self.strength


@dataclass
class Findings:
    signals: dict[int, dict[str, Signal]] = field(default_factory=lambda: defaultdict(dict))
    notes: dict[int, list[str]] = field(default_factory=lambda: defaultdict(list))
    warnings: list[str] = field(default_factory=list)

    def add(self, t: Tx, rule: str, strength: float, text: str, related=()) -> None:
        if strength <= 0:
            return
        strength = min(1.0, strength)
        current = self.signals[t.i].get(rule)
        if current is None or strength > current.strength:
            related = tuple(dict.fromkeys(islice(related, MAX_RELATED)))
            self.signals[t.i][rule] = Signal(rule, strength, text, related)

    def note(self, t: Tx, text: str) -> None:
        if text not in self.notes[t.i]:
            self.notes[t.i].append(text)


@dataclass
class Env:
    """Всё, что правилам нужно знать помимо самих транзакций."""

    ctx: Context
    merchants: set[str]
    batch: dict[int, tuple[int, int]]
    regular: dict[str, int]  # счета, которым регулярно платят одни и те же люди
    chains: ChainIndex
    slow_chains: list[Chain]
    cycles: list[Chain]


def _around(ids: list[str], index: int) -> list[str]:
    """Не больше MAX_RELATED номеров рядом с операцией: соседние операции ссылаются друг на
    друга, поэтому большая схема остаётся одним делом, а расчёт не замедляется."""
    low = max(0, min(index - MAX_RELATED // 2, len(ids) - MAX_RELATED))
    return ids[low:low + MAX_RELATED]


def _usual(env: Env, t: Tx) -> tuple[float, int]:
    """Обычная сумма отправителя; при короткой истории берём медиану по всем."""
    value, count = env.ctx.usual_amount(t)
    return (value, count) if count >= 2 else (env.ctx.p50, count)


def _path(chain: Chain) -> str:
    accounts = chain.accounts
    if len(accounts) > 7:
        accounts = accounts[:3] + ["..."] + accounts[-3:]
    return " > ".join(accounts)


# --- суммы, получатели, время ------------------------------------------------


def amount_rules(env: Env, out: Findings) -> None:
    ctx = env.ctx
    for t in ctx.tx:
        if t.amount < ctx.p50:
            continue
        usual, history = _usual(env, t)
        ratio = t.amount / usual
        strength = max(0.0, min(1.0, (ratio - 2.5) / 7.5))
        if strength == 0:
            continue
        if history >= 2:
            times = round(ratio)
            text = (f"сумма в {times} {plural(times, 'раз', 'раза', 'раз')} выше обычной для счёта "
                    f"({money(t.amount)} против {money(usual)})")
        else:
            strength = 1.0 if t.amount >= ctx.p97 else strength * 0.7
            times = round(ratio)
            text = (f"сумма {money(t.amount)} в {times} {plural(times, 'раз', 'раза', 'раз')} "
                    "выше типичной (у счёта мало истории)")
        if t.receiver in env.merchants:
            strength *= 0.75
            out.note(t, "получатель похож на торговый счёт (ему платят много людей): "
                        "это может быть крупная покупка")
        out.add(t, "amount_spike", strength, text)


def night_rule(env: Env, out: Findings) -> None:
    for t in env.ctx.tx:
        if t.time.hour < 6:
            out.add(t, "night", 1.0, f"перевод в {t.time:%H:%M} ночи")


def burst_rule(env: Env, out: Findings) -> None:
    """Серия: переводы одного счёта с паузами не больше 10 минут."""
    for outgoing in env.ctx.out_by.values():
        series: list[list[Tx]] = []
        for t in outgoing:
            if series and t.time - series[-1][-1].time <= BURST_GAP:
                series[-1].append(t)
            else:
                series.append([t])
        for group in series:
            receivers = len({t.receiver for t in group})
            if receivers < 3:
                continue
            span = minutes(group[-1].time - group[0].time)
            ids = [u.tid for u in group]
            for index, t in enumerate(group):
                if t.i in env.batch:
                    continue
                out.add(t, "burst", 0.8 if receivers == 3 else 1.0,
                        f"серия: {len(group)} "
                        f"{plural(len(group), 'перевод', 'перевода', 'переводов')} "
                        f"разным получателям за {span} мин",
                        _around(ids, index))


def drain_rule(env: Env, out: Findings) -> None:
    """Деньги со счёта быстро расходятся по незнакомым получателям (похоже на захват счёта).

    Окно в 3 часа сдвигается по переводам счёта, и всё внутри него обновляется на ходу,
    чтобы счёт с тысячами переводов не замедлял расчёт."""
    ctx = env.ctx
    for outgoing in ctx.out_by.values():
        if len(outgoing) < 5:  # нужно хотя бы 3 новых получателя и 2 обычных перевода
            continue
        known: set[str] = set()  # кому счёт платил до начала окна
        rest = sorted(u.amount for u in outgoing)  # суммы переводов вне окна
        fresh: dict[int, Tx] = {}  # переводы в окне новым получателям, по порядку
        by_receiver: dict[str, list[int]] = defaultdict(list)
        unmarked: set[int] = set()
        start, end, total = 0, 0, 0.0
        for first in outgoing:
            while outgoing[start].time < first.time:
                u = outgoing[start]
                insort(rest, u.amount)
                known.add(u.receiver)
                for k in by_receiver.pop(u.receiver, ()):
                    total -= fresh.pop(k).amount
                    unmarked.discard(k)
                start += 1
            while end < len(outgoing) and outgoing[end].time <= first.time + timedelta(hours=3):
                u = outgoing[end]
                del rest[bisect_left(rest, u.amount)]
                if (u.receiver not in known and u.receiver not in env.merchants
                        and u.i not in env.batch):
                    fresh[end] = u
                    by_receiver[u.receiver].append(end)
                    total += u.amount
                    unmarked.add(end)
                end += 1
            if not unmarked or len(by_receiver) < 3 or len(rest) < 2:
                continue
            usual = rest[len(rest) // 2]
            if total < 10 * usual * (1 - 1e-9):
                continue
            exact = sum(u.amount for u in fresh.values())
            if exact < 10 * usual:
                continue
            ids = [u.tid for u in islice(reversed(fresh.values()), MAX_RELATED)][::-1]
            times = plural(len(fresh), "перевод", "перевода", "переводов")
            text = (f"за 3 часа {len(fresh)} {times} "
                    f"новым получателям на {money(exact)}, "
                    f"это в {exact / usual:.0f} раз больше обычного перевода счёта")
            for k in unmarked:
                out.add(fresh[k], "drain", 1.0, text, ids)
            unmarked.clear()


def threshold_rule(env: Env, out: Findings) -> None:
    """Суммы чуть ниже круглой границы любого порядка; повторы за сутки усиливают сигнал."""
    ctx = env.ctx
    day = timedelta(hours=24)

    def near(amount: float) -> float | None:
        base = 10 ** floor(log10(amount))
        x = next((m * base for m in (1, 1.5, 2, 3, 5, 10) if m * base > amount), None)
        return x if x and amount >= 0.95 * x else None

    groups: dict[tuple, tuple] = {}

    def group(side: str, account: str, th: float) -> tuple:
        """Переводы счёта чуть ниже порога th и сколько их в сутках после каждого."""
        key = (side, account, th)
        if key not in groups:
            source = ctx.out_by if side == "out" else ctx.in_by
            same = [u for u in source[account] if near(u.amount) == th]
            times = [u.time for u in same]
            counts = np.array([bisect_right(times, x + day) - bisect_left(times, x)
                               for x in times])
            groups[key] = (same, times, counts)
        return groups[key]

    for t in ctx.tx:
        th = near(t.amount)
        # Цены магазинов часто кончаются на 990: у торговых счетов порог ни о чём не говорит.
        if th is None or t.amount < ctx.big or t.i in env.batch or t.receiver in env.merchants:
            continue
        n, best, payers = 0, [], 1
        for side, account in (("out", t.sender), ("in", t.receiver)):
            same, times, counts = group(side, account, th)
            low, high = bisect_left(times, t.time - day), bisect_right(times, t.time)
            if low == high:
                continue
            k = low + int(np.argmax(counts[low:high]))
            if counts[k] > n:
                n = int(counts[k])
                left = bisect_left(times, times[k])
                here = bisect_left(times, t.time) - n // 2 if n > MAX_RELATED else left
                first = max(left, min(here, left + n - MAX_RELATED))
                best = same[first:first + min(n, MAX_RELATED)]
                payers = len({u.sender for u in best})
        tight = t.amount >= 0.98 * th
        listed = th in ROUND_THRESHOLDS
        if n >= 3:
            strength = 1.0
        elif tight and n == 2:
            strength = 0.65
        elif tight and listed:
            strength = 0.3
        else:
            continue
        text = f"сумма {money(t.amount)} чуть ниже порога {money(th)}"
        if payers > 1 and n == payers:
            # По одному переводу от разных людей может быть и общая оплата поровну.
            strength *= SHARED_DAMP
            text += f", и столько же за сутки перевели ещё {n - 1} чел."
        elif n > 1:
            text += f", и таких переводов {n} за сутки (похоже на дробление)"
        out.add(t, "below_threshold", strength, text, [u.tid for u in best])


def new_receiver_rule(env: Env, out: Findings) -> None:
    ctx = env.ctx
    first_paid: dict[tuple[str, str], Tx] = {}
    for t in ctx.tx:
        first_paid.setdefault((t.sender, t.receiver), t)
    for t in ctx.tx:
        if t.receiver in env.merchants or t.i in env.batch:
            continue
        # Нужна история до этой операции, и в ней не должно быть этого получателя.
        if (ctx.out_by[t.sender][0].time >= t.time
                or first_paid[t.sender, t.receiver].time < t.time):
            continue
        usual, _ = _usual(env, t)
        unusual = t.amount >= max(ctx.p50, 3 * usual)
        if unusual or "burst" in out.signals.get(t.i, {}) or "drain" in out.signals.get(t.i, {}):
            out.add(t, "new_receiver", 1.0, "первый перевод этому получателю")


def young_account_rule(env: Env, out: Findings) -> None:
    ctx = env.ctx
    for t in ctx.tx:
        if t.amount < ctx.big or t.i in env.batch:
            continue
        if 0 <= t.age < YOUNG_DAYS:
            out.add(t, "young_account", 1.0,
                    f"счёту отправителя всего {t.age} {plural(t.age, 'день', 'дня', 'дней')}, "
                    "а сумма крупная")
        history = ctx.out_by.get(t.receiver)
        if history:
            first = history[0]
            age = first.age - (first.time - t.time).days if first.age >= 0 else -1
            if 0 <= age < YOUNG_DAYS:
                out.add(t, "young_account", 0.8,
                        f"получателю всего {age} {plural(age, 'день', 'дня', 'дней')}, "
                        "а сумма крупная")


# --- пересылки и цепочки ------------------------------------------------------


def transit_rules(env: Env, out: Findings) -> None:
    for t in env.ctx.tx:
        onward = env.chains.next[t.i]
        # Одиночная пересылка между давно открытыми счетами часто бывает внутри семьи.
        damp = 1.0
        if env.chains.length[t.i] == 2:
            pair = [t] + onward + env.chains.prev[t.i]
            wholes = [env.chains.gathered.get(u.i, ()) for u in pair]
            in_parts = max((len(w) for w in wholes if len({x.sender for x in w}) == 1), default=0)
            if in_parts < 3 and not any(0 <= u.age < YOUNG_DAYS for u in pair):
                damp = 0.3
        if onward:
            gap = minutes(onward[-1].time - t.time)  # до последней части, а не до первой
            whole = env.chains.gathered.get(onward[-1].i)
            if whole:
                share = onward[-1].amount / sum(u.amount for u in whole)
                text = (f"сумму прислали частями ({len(whole)}), и через {pause(gap)} получатель "
                        f"отправил {share:.0%} дальше одним переводом")
            else:
                share = sum(u.amount for u in onward) / t.amount
                parts = " частями" if len(onward) > 1 else ""
                if share > MAX_FORWARD:  # подошло несколько пересылок: называем самую похожую
                    main = min(onward, key=lambda u: (abs(t.amount - u.amount), u.time))
                    share, parts, gap = main.amount / t.amount, "", minutes(main.time - t.time)
                text = f"получатель за {pause(gap)} переслал {share:.0%} суммы дальше{parts}"
            out.add(t, "transit_in", damp, text, [u.tid for u in onward])
        sources = env.chains.prev[t.i]
        if sources:
            source = sources[-1]
            gap = minutes(t.time - source.time)
            whole = env.chains.gathered.get(t.i, [source])
            share = t.amount / sum(u.amount for u in whole)
            text = (f"деньги ушли дальше через {pause(gap)} после поступления "
                    f"({share:.0%} суммы)") if share >= 0.75 else (
                    f"часть только что полученной суммы: перевод через {pause(gap)} после "
                    f"поступления {money(source.amount)}")
            quick = 1.0 if t.time - source.time <= CHAIN_WINDOW / 2 else 0.85
            out.add(t, "transit", damp * quick, text, [u.tid for u in whole])


def chain_rule(env: Env, out: Findings) -> None:
    for chain in env.slow_chains:
        for t in chain.txs:
            out.add(t, "chain", 0.75,
                    f"часть цепочки из {chain.hops} переводов почти одной суммы за "
                    f"{chain.duration.total_seconds() / 3600:.0f} ч: {_path(chain)}",
                    [u.tid for u in chain.txs])
    for t in env.ctx.tx:
        chain = env.chains.best.get(t.i)
        if chain is None or env.chains.length[t.i] < 3:
            continue
        out.add(t, "chain", 1.0,
                f"часть цепочки из {chain.hops} переводов за {minutes(chain.duration)} мин: "
                f"{_path(chain)}",
                [u.tid for u in chain.txs])


def cycle_rule(env: Env, out: Findings) -> None:
    for cycle in env.cycles:
        hours = cycle.duration.total_seconds() / 3600
        span = f"{hours:.1f}".removesuffix(".0").replace(".", ",")
        for t in cycle.txs:
            out.add(t, "cycle", 1.0,
                    f"деньги вернулись по кругу за {span} ч: {_path(cycle)}",
                    [u.tid for u in cycle.txs])


def split_merge_rule(env: Env, out: Findings) -> None:
    ctx = env.ctx
    for source, outgoing in ctx.out_by.items():
        for first in outgoing:
            if first.i in env.batch or first.amount < ctx.big:
                continue
            parts = [
                t for t in ctx.outgoing(source, first.time, first.time + CHAIN_WINDOW)
                if t.amount >= ctx.big and t.receiver not in env.merchants
            ]
            if len({t.receiver for t in parts}) < 3:
                continue
            merges: dict[str, dict[str, tuple[Tx, Tx]]] = defaultdict(dict)
            for part in parts:
                for u in ctx.outgoing(part.receiver, part.time, part.time + 2 * CHAIN_WINDOW):
                    if u.amount >= 0.6 * part.amount and u.receiver not in env.merchants:
                        merges[u.receiver].setdefault(part.receiver, (part, u))
            for target, pairs in merges.items():
                if len(pairs) < 3 or target == source:
                    continue
                split = [p for p, _ in pairs.values()]
                merged = [u for _, u in pairs.values()]
                feed = [
                    u for u in ctx.incoming(source, split[0].time - CHAIN_WINDOW, split[0].time)
                    if u.amount >= sum(p.amount for p in split) * 0.8
                ]
                accounts = plural(len(split), "счёт", "счёта", "счетов")
                text = (f"сумму разделили на {len(split)} {accounts} и снова собрали на {target} "
                        f"(делил счёт {source})")
                related = [u.tid for u in feed + split + merged]
                for t in feed + split + merged:
                    out.add(t, "split_merge", 1.0, text, related)


def collector_rules(env: Env, out: Findings) -> None:
    ctx = env.ctx
    for account, incoming in ctx.in_by.items():
        if account in env.merchants or len(incoming) < 4:
            continue
        senders: Counter = Counter()
        amounts: list[float] = []  # суммы в окне по возрастанию
        start, end = 0, 0
        done_end, done_strength, done_small = 0, 0.0, False
        most: dict[int, int] = {}  # перевод -> наибольшее число отправителей за сутки вокруг него
        for first in incoming:
            while incoming[start].time < first.time:
                u = incoming[start]
                senders[u.sender] -= 1
                if not senders[u.sender]:
                    del senders[u.sender]
                del amounts[bisect_left(amounts, u.amount)]
                start += 1
            while end < len(incoming) and incoming[end].time <= first.time + COLLECT_WINDOW:
                senders[incoming[end].sender] += 1
                insort(amounts, incoming[end].amount)
                end += 1
            n = len(senders)
            if n < 4:
                continue
            strength = 0.5 if n == 4 else 0.75 if n == 5 else 1.0
            share = (end - start) / len(incoming)
            if share < 0.4:  # счёту и так часто переводят
                strength *= share / 0.4
            small = amounts[len(amounts) // 2] < ctx.p50
            if small:
                strength *= 0.5
            # Все участники этого окна уже получили не меньшую оценку из предыдущего.
            if end == done_end and strength <= done_strength and (done_small or not small):
                continue
            done_end, done_strength, done_small = end, strength, small
            window = incoming[start:end]
            ids = [u.tid for u in window]
            common, repeats = Counter(amounts).most_common(1)[0]
            for index, t in enumerate(window):
                most[t.i] = max(n, most.get(t.i, 0))
                out.add(t, "collector_in", strength, "", _around(ids, index))
                if small and repeats >= 0.8 * len(amounts):
                    out.note(t, f"почти все переводят по {money(common)}: "
                                "это может быть общий сбор (подарок, взнос)")
        for i, n in most.items():
            people = plural(n, "разный отправитель", "разных отправителя", "разных отправителей")
            verb = plural(n, "перевёл", "перевели", "перевели")
            out.signals[i]["collector_in"] = replace(
                out.signals[i]["collector_in"],
                text=f"на счёт {account} за сутки {verb} {n} {people}")

    _cashout_rule(env, out)


def _cashout_rule(env: Env, out: Findings) -> None:
    """Счёт получил деньги от многих и за несколько часов вывел почти всё (можно частями)."""
    ctx = env.ctx
    for account, outgoing in ctx.out_by.items():
        if account in env.merchants or account not in ctx.in_by:
            continue
        for t in outgoing:
            if t.i in env.batch or t.receiver in env.merchants:
                continue
            received = [u for u in ctx.incoming(account, t.time - CASHOUT_LOOKBACK, t.time)
                        if u.time < t.time and u.amount >= ctx.p50]
            senders = len({u.sender for u in received})
            if senders < CASHOUT_SENDERS:
                continue
            total = sum(u.amount for u in received)
            smallest = max(ctx.big, CASHOUT_MIN_PART * total)
            parts = [v for v in ctx.outgoing(account, t.time, t.time + CASHOUT_SPLIT)
                     if v.receiver not in env.merchants and v.amount >= smallest]
            moved = sum(v.amount for v in parts)
            if t.amount < smallest or not 0.6 * total <= moved <= 1.1 * total:
                continue
            sources = [u.tid for u in received[-MAX_RELATED:]]
            targets = [v.tid for v in islice(parts, MAX_RELATED)]
            strength = 1.0
            if account in env.regular:
                strength = REGULAR_DAMP
                for v in parts:
                    out.note(v, "счёту много дней платят одни и те же люди: это может быть "
                                "репетитор, кружок или площадка объявлений")
            for v in parts:
                out.add(v, "collector_out", strength,
                        f"получил деньги от {senders} "
                        f"{plural(senders, 'разного человека', 'разных людей', 'разных людей')} "
                        f"и вывел {moved / total:.0%}",
                        sources)
            for u in received:
                out.add(u, "collector_forwarded", strength,
                        f"собранные на счёте {account} деньги затем ушли дальше",
                        targets)


# --- география ----------------------------------------------------------------


def city_data_is_reliable(ctx: Context) -> bool:
    """Если города скачут у большинства счетов, признак перемещения бессмысленен."""
    if not any(t.city for t in ctx.tx):
        return False
    pairs = changed = 0
    for outgoing in ctx.out_by.values():
        for a, b in zip(outgoing, outgoing[1:]):
            if b.time - a.time <= timedelta(hours=24):
                pairs += 1
                changed += a.city != b.city
    return pairs < 20 or changed / pairs <= 0.25


def impossible_travel_rule(env: Env, out: Findings) -> None:
    ctx = env.ctx
    if not city_data_is_reliable(ctx):
        out.warnings.append(
            "Нет надёжных данных о городах (колонка пустая или города меняются слишком часто): "
            "признак «невозможное перемещение» отключён."
        )
        return
    unknown = sorted({t.city for t in ctx.tx if t.city and coordinates(t.city) is None})
    if unknown:
        out.warnings.append(
            "Незнакомые города, перемещение по ним не проверяется: "
            + ", ".join(unknown[:5]) + (" и другие." if len(unknown) > 5 else "."))
    for outgoing in ctx.out_by.values():
        home = Counter(t.city for t in outgoing).most_common(1)[0][0]
        for a, b in zip(outgoing, outgoing[1:]):
            if a.city == b.city or not a.city or not b.city:
                continue
            km = distance_km(a.city, b.city)
            if km is None or km < MIN_DISTANCE_KM:
                continue
            hours = max((b.time - a.time).total_seconds(), 60) / 3600
            if km / hours <= MAX_SPEED_KMH:
                continue
            # Подозрительной считаем операцию не из «родного» города счёта.
            odd, other = (a, b) if b.city == home else (b, a)
            physical = odd.channel in ("card", "atm")
            gap = minutes(b.time - a.time)
            text = (f"операция в городе {odd.city} за {gap} мин "
                    f"{'до' if odd is a else 'после'} операции в городе {other.city} "
                    f"(около {km:.0f} км): физически не доехать")
            if not physical:
                text += " (возможен VPN или неточная геолокация)"
            out.add(odd, "impossible_travel", 1.0 if physical else 0.7, text, [other.tid])


def batch_notes(env: Env, out: Findings) -> None:
    for t in env.ctx.tx:
        if t.i in env.batch:
            n, span = env.batch[t.i]
            out.note(t, f"похоже на массовую выплату (например, зарплата): {n} получателей "
                        f"за {span} мин днём, без крупных поступлений перед этим")


ALL_RULES = [
    amount_rules,
    night_rule,
    burst_rule,
    drain_rule,
    threshold_rule,
    new_receiver_rule,  # после burst_rule: смотрит на его сигналы
    young_account_rule,
    transit_rules,
    chain_rule,
    cycle_rule,
    split_merge_rule,
    collector_rules,
    impossible_travel_rule,
    batch_notes,
]


def run_rules(env: Env) -> Findings:
    out = Findings()
    for rule in ALL_RULES:
        rule(env, out)
    return out

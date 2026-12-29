"""Поиск цепочек посредников («дропов») и круговых переводов.

Связь «перевод u продолжает перевод t»: получатель t вскоре сам отправил
почти всю сумму дальше (одним переводом или несколькими частями).
Время u всегда позже t, поэтому связи не образуют петель по переводам,
и самые длинные цепочки считаются простым динамическим программированием.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import timedelta

from .context import Context, Tx

CHAIN_WINDOW = timedelta(minutes=60)
CYCLE_WINDOW = timedelta(hours=72)
# Паузы дольше суток считаются только для крупных сумм: среди мелких такой «круг»
# в насыщенном файле складывается случайно.
CYCLE_QUICK = timedelta(hours=24)
CYCLE_SLOW_FACTOR = 5  # во сколько раз крупнее медианы файла
# Молодой счёт (дроп) может выждать и оставить себе долю побольше.
YOUNG_WINDOW = timedelta(hours=24)
YOUNG_DAYS = 30
YOUNG_MIN_FORWARD = 0.6
MIN_FORWARD = 0.75  # переслано не меньше 75% суммы
GATHER_WINDOW = timedelta(hours=3)  # за сколько сумму могут прислать частями
GATHER_SENDERS = 3
MAX_FORWARD = 1.02
MAX_CYCLE_HOPS = 6
# Медленная цепочка: паузы до 6 часов, зато сумма почти не меняется и звеньев не меньше трёх.
SLOW_WINDOW = timedelta(hours=6)
SLOW_FORWARD = (0.9, 1.0)


@dataclass
class Chain:
    txs: list[Tx]

    @property
    def accounts(self) -> list[str]:
        return [self.txs[0].sender] + [t.receiver for t in self.txs]

    @property
    def hops(self) -> int:
        return len(self.txs)

    @property
    def duration(self) -> timedelta:
        return self.txs[-1].time - self.txs[0].time

    @property
    def amount(self) -> float:
        return self.txs[0].amount


def chain_floor(ctx: Context) -> float:
    """Мелкие переводы не образуют цепочек: совпадения там случайны."""
    return ctx.big


def successors(
    ctx: Context, t: Tx, merchants: set[str], window: timedelta = CHAIN_WINDOW
) -> list[Tx]:
    if t.amount < chain_floor(ctx) or t.sender == t.receiver:
        return []
    later = [
        u
        for u in ctx.outgoing(t.receiver, t.time, t.time + max(window, YOUNG_WINDOW))
        # Оплата в торговой точке — это покупка, а не пересылка денег.
        if u.time > t.time and u.receiver != u.sender and u.receiver not in merchants
        and (u.time - t.time <= window or 0 <= u.age < YOUNG_DAYS)
    ]
    young = any(0 <= u.age < YOUNG_DAYS for u in later)
    low = YOUNG_MIN_FORWARD if young else MIN_FORWARD
    direct = [u for u in later if low * t.amount <= u.amount <= MAX_FORWARD * t.amount]
    if direct:
        return direct
    # Дробление: деньги ушли несколькими частями.
    parts: list[Tx] = []
    total = 0.0
    for u in later:
        if u.amount < 0.15 * t.amount or total + u.amount > MAX_FORWARD * t.amount:
            continue
        parts.append(u)
        total += u.amount
    return parts if len(parts) > 1 and total >= 0.8 * t.amount else []


@dataclass
class ChainIndex:
    chains: list[Chain]  # самые длинные цепочки из 2+ переводов
    length: dict[int, int]  # перевод -> длина самой длинной цепочки через него
    best: dict[int, Chain]  # перевод -> эта цепочка
    next: dict[int, list[Tx]]
    prev: dict[int, list[Tx]]
    gathered: dict[int, list[Tx]]  # пересылка -> части одного отправителя, из которых она сложена


def build_chains(ctx: Context, merchants: set[str], batch=()) -> ChainIndex:
    """batch — массовые выплаты: зарплата или стипендия не начинает цепочку."""
    nxt = {t.i: [] if t.i in batch else successors(ctx, t, merchants) for t in ctx.tx}
    gathered = _gathered(ctx, merchants, batch, nxt)
    for i, parts in gathered.items():
        for part in parts:
            nxt[part.i] = nxt[part.i] + [ctx.tx[i]]
    index = _index(ctx, nxt)
    index.gathered = gathered
    return index


def _gathered(ctx: Context, merchants: set[str], batch, nxt: dict[int, list[Tx]]
              ) -> dict[int, list[Tx]]:
    """Сумму прислали частями один отправитель или двое-трое, и она ушла одним переводом.

    Четверо и больше — это уже правило «сбор от многих».
    """
    continued = {u.i for onward in nxt.values() for u in onward}
    found = {}
    for u in ctx.tx:
        if (u.i in continued or u.receiver in merchants or u.receiver == u.sender
                or u.amount < chain_floor(ctx)):
            continue
        before = [t for t in ctx.incoming(u.sender, u.time - YOUNG_WINDOW, u.time)
                  if t.time < u.time and t.i not in batch and t.amount >= chain_floor(ctx)
                  and t.sender not in (u.sender, u.receiver)]
        if len(before) < 2:
            continue
        last = before[-1]
        window = YOUNG_WINDOW if 0 <= u.age < YOUNG_DAYS else CHAIN_WINDOW
        if u.time - last.time > window:
            continue
        recent = [t for t in before if last.time - t.time <= GATHER_WINDOW]
        same = [t for t in recent if t.sender == last.sender]
        for parts in (same, recent):
            total = sum(t.amount for t in parts)
            if (len(parts) > 1 and len({t.sender for t in parts}) <= GATHER_SENDERS
                    and MIN_FORWARD * total <= u.amount <= MAX_FORWARD * total):
                found[u.i] = parts
                break
    return found


def find_slow_chains(ctx: Context, merchants: set[str], fast: ChainIndex) -> list[Chain]:
    """Цепочки с паузами дольше часа, которых нет среди быстрых."""
    low, high = SLOW_FORWARD
    nxt = {}
    for t in ctx.tx:
        nxt[t.i] = [] if t.amount < chain_floor(ctx) or t.sender == t.receiver else [
            u for u in ctx.outgoing(t.receiver, t.time, t.time + SLOW_WINDOW)
            if u.time > t.time and u.receiver not in (u.sender, t.sender)
            and u.receiver not in merchants and low * t.amount <= u.amount <= high * t.amount]
    # Замкнутый путь — это уже признак «круговой перевод», второй раз его не считаем.
    return [c for c in _index(ctx, nxt).chains
            if c.hops >= 3 and len(set(c.accounts)) == len(c.accounts)
            and any(fast.length[t.i] < 3 for t in c.txs)]


def _index(ctx: Context, nxt: dict[int, list[Tx]]) -> ChainIndex:
    """Самая длинная цепочка через каждый перевод; nxt — какие переводы его продолжают."""
    prev: dict[int, list[Tx]] = {t.i: [] for t in ctx.tx}
    for t in ctx.tx:
        for u in nxt[t.i]:
            prev[u.i].append(t)

    ahead: dict[int, int] = {}
    ahead_step: dict[int, Tx | None] = {}
    for t in reversed(ctx.tx):
        step = max(nxt[t.i], key=lambda u: (ahead[u.i], u.amount), default=None)
        ahead_step[t.i] = step
        ahead[t.i] = 1 + (ahead[step.i] if step else 0)

    behind: dict[int, int] = {}
    behind_step: dict[int, Tx | None] = {}
    for t in ctx.tx:
        step = max(prev[t.i], key=lambda u: (behind[u.i], u.amount), default=None)
        behind_step[t.i] = step
        behind[t.i] = 1 + (behind[step.i] if step else 0)

    def path_through(t: Tx) -> list[Tx]:
        head: list[Tx] = []
        cur = behind_step[t.i]
        while cur:
            head.append(cur)
            cur = behind_step[cur.i]
        tail: list[Tx] = []
        cur = ahead_step[t.i]
        while cur:
            tail.append(cur)
            cur = ahead_step[cur.i]
        return head[::-1] + [t] + tail

    length = {t.i: behind[t.i] + ahead[t.i] - 1 for t in ctx.tx}
    best: dict[int, Chain] = {}
    unique: dict[tuple[int, ...], Chain] = {}
    for t in sorted(ctx.tx, key=lambda t: -length[t.i]):
        if length[t.i] < 2:
            continue
        txs = path_through(t)
        key = tuple(u.i for u in txs)
        chain = unique.get(key) or Chain(txs)
        unique[key] = chain
        best[t.i] = chain

    # В список для аналитика не берём цепочки, целиком лежащие внутри более длинных.
    chains: list[Chain] = []
    covered: set[int] = set()
    for chain in sorted(unique.values(), key=lambda c: (-c.hops, -c.amount, c.txs[0].i)):
        ids = {t.i for t in chain.txs}
        if not ids <= covered:
            chains.append(chain)
            covered |= ids
    return ChainIndex(chains=chains, length=length, best=best, next=nxt, prev=prev, gathered={})


def find_cycles(ctx: Context, merchants: set[str]) -> list[Chain]:
    """Деньги вернулись отправителю минимум через двух посредников (A→B→C→A)."""
    large = CYCLE_SLOW_FACTOR * ctx.p50
    follow = {
        t.i: [u for u in successors(ctx, t, merchants, CYCLE_WINDOW)
              if u.time - t.time <= CYCLE_QUICK or min(t.amount, u.amount) >= large]
        for t in ctx.tx
    }
    used: set[int] = set()
    cycles: list[Chain] = []
    for start in ctx.tx:
        if start.i in used:
            continue
        budget = 2000
        stack: list[list[Tx]] = [[start]]
        while stack and budget:
            budget -= 1
            path = stack.pop()
            last = path[-1]
            if last.receiver == start.sender and len(path) >= 3:
                cycles.append(Chain(path))
                used.update(t.i for t in path)
                break
            if len(path) >= MAX_CYCLE_HOPS:
                continue
            visited = {t.receiver for t in path}
            for u in follow[last.i]:
                if u.receiver not in visited:
                    stack.append(path + [u])
    return cycles

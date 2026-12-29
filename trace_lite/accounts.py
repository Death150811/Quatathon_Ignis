"""Оценка счетов и их роли в движении денег.

Оценка счёта — не копия максимальной оценки его операций. Она складывается из
четырёх частей той же формулой «вероятностное ИЛИ»:

1. сильнейшая собственная операция (не больше 75 из 100 сама по себе);
2. повторяемость: сколько операций высокого риска;
3. сценарий или положение в сети (посредник, сборщик, круг и т. д.);
4. надбавка, если найдено несколько разных сценариев.

Роли — это аналитические гипотезы о движении денег, а не выводы о людях.
"""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass, field

import pandas as pd

from .context import Tx, plural
from .rules import Env, Findings
from .scoring import HIGH, NO_SIGNALS, level, noisy_or, round_score

SOURCE = "Источник"
MIDDLE = "Посредник"
COLLECTOR = "Сборщик"
RECEIVER = "Получатель"
UNKNOWN = "Не определена"
ROLE_PRIORITY = [COLLECTOR, MIDDLE, SOURCE, RECEIVER]

TAG_VICTIM = "возможный пострадавший"
TAG_CYCLE = "участник круга"
TAG_MERCHANT = "торговый счёт"
TAG_PAYER = "массовые выплаты"

TOP_OPERATION_WEIGHT = 0.75
REPEAT_WEIGHT = 0.35
MANY_SCENARIOS_WEIGHT = 0.15
INCOMING_WEIGHT = 0.6
INCOMING = "входящие переводы"
VICTIM_CAP = 60
RECEIVER_CAP = 60
MERCHANT_CAP = 39

SCENARIOS = {  # вес, объяснение
    "collector": (0.55, "собирает деньги от многих людей и почти всё выводит дальше"),
    "middle": (0.50, "получает деньги и пересылает почти всё дальше"),
    "cycle": (0.45, "участвует в круговом движении денег"),
    "end": (0.45, "сюда приходят деньги в конце цепочки пересылок"),
    "cloned_card": (0.45, "операции в далёких городах с разницей в минуты: "
                          "проверьте, не скопирована ли карта"),
    "source": (0.30, "с этого счёта начинается цепочка: проверьте, "
                     "сам ли клиент отправил деньги"),
    "structuring": (0.30, "повторяющиеся суммы чуть ниже порога"),
    "night_series": (0.30, "серия переводов ночью: проверьте, не получил ли доступ посторонний"),
}

# Правила, которые характеризуют не только отправителя, но и получателя.
RECEIVER_RULES = {
    "transit_in", "chain", "cycle", "split_merge", "collector_in", "collector_out",
    "below_threshold",
}
# Тексты этих правил рассказывают об отправителе перевода.
SENDER_RULES = {
    "collector_out", "transit", "impossible_travel", "drain", "burst", "amount_spike",
    "new_receiver",
}
REASON_ORDER = [
    "cycle", "split_merge", "collector_out", "collector_forwarded", "collector_in", "chain",
    "impossible_travel", "transit", "transit_in", "below_threshold", "drain", "burst",
    "amount_spike",
    "night", "new_receiver", "young_account",
]


@dataclass
class Structure:
    roles: dict[str, set[str]] = field(default_factory=dict)
    scenarios: dict[str, set[str]] = field(default_factory=dict)
    tags: dict[str, list[str]] = field(default_factory=dict)

    def primary_role(self, account: str) -> str:
        return next((r for r in ROLE_PRIORITY if r in self.roles[account]), UNKNOWN)


def find_structure(env: Env, out: Findings) -> Structure:
    accounts = env.ctx.accounts
    s = Structure({a: set() for a in accounts}, {a: set() for a in accounts},
                  {a: [] for a in accounts})

    def add(account: str, role: str | None = None, scenario: str | None = None,
            tag: str | None = None) -> None:
        if role:
            s.roles[account].add(role)
        if scenario:
            s.scenarios[account].add(scenario)
        if tag and tag not in s.tags[account]:
            s.tags[account].append(tag)

    for chain in env.chains.chains:
        # Короткая пересылка считается схемой, только если замешан новый счёт.
        young = any("young_account" in out.signals.get(t.i, {}) for t in chain.txs)
        if chain.hops < 3 and not young:
            continue
        add(chain.accounts[0], SOURCE, "source")
        for account in chain.accounts[1:-1]:
            add(account, MIDDLE, "middle")
        add(chain.accounts[-1], RECEIVER, "end")
    for cycle in env.cycles:
        for account in cycle.accounts[:-1]:
            add(account, MIDDLE, "cycle", TAG_CYCLE)

    for t in env.ctx.tx:
        signals = out.signals.get(t.i, {})
        if "collector_out" in signals:
            add(t.sender, COLLECTOR, "collector")
            add(t.receiver, RECEIVER, "end")
        if "collector_forwarded" in signals:
            add(t.receiver, COLLECTOR, "collector")
        if "impossible_travel" in signals:
            add(t.sender, scenario="cloned_card")
        if "burst" in signals and "night" in signals:
            add(t.sender, SOURCE, "night_series")

    for account, role in _repeats_below_threshold(env, out):
        add(account, role, "structuring")

    for account in env.merchants:
        add(account, tag=TAG_MERCHANT)
    for i in env.batch:
        add(env.ctx.tx[i].sender, tag=TAG_PAYER)
    return s


def _repeats_below_threshold(env: Env, out: Findings) -> list[tuple[str, str]]:
    """У кого суммы чуть ниже порога повторяются: у самого счёта, а не только у другой стороны."""
    sent: Counter = Counter()
    got: Counter = Counter()
    for t in env.ctx.tx:
        below = out.signals.get(t.i, {}).get("below_threshold")
        if below and below.strength >= 1:
            sent[t.sender] += 1
            got[t.receiver] += 1
    return ([(account, SOURCE) for account, n in sent.items() if n > 1]
            + [(account, RECEIVER) for account, n in got.items() if n > 1])


def _operation_reasons(account: str, operations: list[Tx], out: Findings) -> list[str]:
    """Сначала схемы (круг, цепочка, сбор), потом суммы и время; по одной на правило.

    Действия отправителя не приписываются получателю: в причине назван тот, кто их совершил.
    """
    own: dict[str, str] = {}
    others: dict[str, str] = {}
    for t in operations:
        for rule, signal in out.signals.get(t.i, {}).items():
            if rule not in REASON_ORDER:
                continue
            if rule in SENDER_RULES and t.sender != account:
                others.setdefault(rule, f"отправитель {t.sender}: {signal.text}")
            else:
                own.setdefault(rule, signal.text)
    found = others | own
    return [found[r] for r in sorted(found, key=REASON_ORDER.index)]


@dataclass
class AccountView:
    """Операции одного счёта, разложенные для оценки. Списки идут от самых рискованных."""

    account: str
    sent: list[Tx]
    received: list[Tx]
    own: list[Tx]  # операции, которые характеризуют сам счёт
    incoming: list[Tx]  # просто пришедшие деньги: за них отвечает отправитель
    high: list[Tx]
    high_in: list[Tx]
    scenarios: set[str]
    tags: list[str]

    @property
    def only_cloned_card(self) -> bool:
        return self.scenarios == {"cloned_card"}


def _look_at(account: str, env: Env, out: Findings, scores: dict[int, int],
             structure: Structure) -> AccountView:
    sent = env.ctx.out_by.get(account, [])
    received = env.ctx.in_by.get(account, [])
    ranked = sorted(sent + received, key=lambda t: (-scores[t.i], -t.amount, t.i))
    own = [t for t in ranked
           if t.sender == account or RECEIVER_RULES & set(out.signals.get(t.i, {}))]
    own_ids = {t.i for t in own}
    incoming = [t for t in ranked if t.i not in own_ids]
    return AccountView(
        account, sent, received, own, incoming,
        high=[t for t in own if scores[t.i] >= HIGH],
        high_in=[t for t in incoming if scores[t.i] >= HIGH],
        scenarios=structure.scenarios[account], tags=list(structure.tags[account]),
    )


def _score_parts(view: AccountView, scores: dict[int, int]) -> dict[str, float]:
    """Из чего складывается оценка счёта: название части -> вклад от 0 до 1."""
    parts: dict[str, float] = {}
    if view.own and scores[view.own[0].i]:
        parts["сильнейшая операция"] = TOP_OPERATION_WEIGHT * scores[view.own[0].i] / 100
    if len(view.high) > 1:
        parts["повторяемость"] = REPEAT_WEIGHT * min(len(view.high) - 1, 4) / 4
    if view.scenarios:
        parts["роль в схеме"] = max(SCENARIOS[x][0] for x in view.scenarios)
    if len(view.scenarios) > 1:
        parts["несколько схем"] = MANY_SCENARIOS_WEIGHT
    if view.incoming and scores[view.incoming[0].i]:
        parts[INCOMING] = INCOMING_WEIGHT * scores[view.incoming[0].i] / 100
    return parts


def _paid_a_collector(view: AccountView, out: Findings) -> bool:
    """Клиент лишь переводил деньги сборщику: похоже, пострадал он сам.

    Один случайный подозрительный входящий перевод этого не отменяет.
    """
    return bool(
        view.high and not view.scenarios
        and len({t.sender for t in view.high_in}) < 2
        and all(t.sender == view.account
                and {"collector_in", "collector_forwarded"} <= set(out.signals.get(t.i, {}))
                for t in view.high)
    )


def _judge(view: AccountView, out: Findings) -> tuple[int, list[str], list[str]]:
    """Смягчающие обстоятельства: предел оценки, причины и дополнительные метки."""
    if TAG_MERCHANT in view.tags:
        why = ["торговый счёт: среди платежей ему есть подозрительные, проверьте плательщиков"]
        return MERCHANT_CAP, why if view.high or view.high_in else [], []

    cap, why, tags = 100, [], []
    if view.only_cloned_card:  # владелец карты скорее пострадавший
        tags.append(TAG_VICTIM)
        # Одна только смена города не делает высоким и риск счёта.
        if not (view.high or view.high_in):
            cap = HIGH - 1
    if _paid_a_collector(view, out):
        cap = VICTIM_CAP
        tags.append(TAG_VICTIM)
        why.append("переводил деньги на подозрительный счёт: стоит связаться с клиентом")

    # При равном весе порядок задаёт таблица SCENARIOS: у множества он менялся бы от запуска.
    why += [text for name, (_, text) in sorted(SCENARIOS.items(), key=lambda x: -x[1][0])
            if name in view.scenarios]
    if view.high_in and not view.scenarios and not view.high:
        if len({t.sender for t in view.high_in}) == 1:
            cap = RECEIVER_CAP
        why.append(_incoming_reason(view))
    return cap, why, tags


def _incoming_reason(view: AccountView) -> str:
    """Подозрительные деньги пришли сами: отвечает за них отправитель."""
    senders = sorted({t.sender for t in view.high_in})
    if len(senders) == 1:
        return f"получил подозрительный перевод от {senders[0]}: сначала проверьте отправителя"
    many = plural(len(senders), "разного счёта", "разных счетов", "разных счетов")
    return f"получил подозрительные переводы от {len(senders)} {many}"


def calculate_account_risk(account: str, env: Env, out: Findings, scores: dict[int, int],
                           structure: Structure) -> dict:
    """Оценка одного счёта с разложением на части и причинами."""
    view = _look_at(account, env, out, scores, structure)
    parts = _score_parts(view, scores)
    cap, why, extra_tags = _judge(view, out)
    score = min(round_score(noisy_or(parts.values())), cap)
    if score > 0 and TAG_MERCHANT not in view.tags:
        why += _operation_reasons(account, view.high or view.own[:1] or view.incoming[:1], out)
        if view.high_in and (view.high or view.scenarios):
            text = "ещё " + _incoming_reason(view)
            without = min(round_score(noisy_or(
                v for name, v in parts.items() if name != INCOMING)), cap)
            # Если уровень держится на входящих, причина должна попасть в первые три.
            decides = level(without) != level(score) or TAG_VICTIM in extra_tags
            why.insert(min(len(why), 2) if decides else len(why), text)

    ages = [t.age for t in view.sent if t.age >= 0]
    partners = {t.receiver for t in view.sent} | {t.sender for t in view.received}
    return {
        "account": account,
        "risk_score": score,
        "level": level(score),
        "role": structure.primary_role(account),
        "tags": view.tags + extra_tags,
        "reasons": why[:3] or [NO_SIGNALS],
        "tx_count": len(view.sent) + len(view.received),
        "sent_count": len(view.sent),
        "received_count": len(view.received),
        "sent_sum": sum(t.amount for t in view.sent),
        "received_sum": sum(t.amount for t in view.received),
        "counterparties": len(partners - {account}),
        "high_risk_count": len(view.high) + len(view.high_in),
        "age_days": min(ages) if ages else None,
        "components": {k: round(v, 3) for k, v in parts.items()},
    }


def score_accounts(env: Env, out: Findings, scores: dict[int, int]) -> pd.DataFrame:
    structure = find_structure(env, out)
    table = pd.DataFrame(
        [calculate_account_risk(a, env, out, scores, structure) for a in env.ctx.accounts]
    )
    return table.sort_values(
        ["risk_score", "high_risk_count", "account"], ascending=[False, False, True]
    ).reset_index(drop=True)

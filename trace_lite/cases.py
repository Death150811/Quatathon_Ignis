"""Дела для аналитика: операции высокого риска, связанные в одну историю.

Операции с оценкой 70+ объединяются, если правило связало их друг с другом (звенья
цепочки, взносы и вывод сбора, серия переводов и т. д.). Одно дело — одна схема,
которую человек проверяет целиком, а не по одной строке.
"""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass

import pandas as pd

from .accounts import REASON_ORDER
from .context import money, plural
from .engine import Analysis
from .rules import INNOCENT, RULES
from .scoring import HIGH

# Вид дела определяется самым «структурным» из сработавших правил.
KINDS = [  # ключ, название, правила
    ("split_merge", "Раздробили и собрали", {"split_merge"}),
    ("cycle", "Деньги вернулись по кругу", {"cycle"}),
    ("collector", "Сбор от многих и вывод", {"collector_out", "collector_forwarded"}),
    ("chain", "Цепочка посредников", {"chain", "transit"}),
    ("series", "Быстрая раздача получателям", {"burst", "drain"}),
    ("gathering", "Много отправителей на один счёт", {"collector_in"}),
    ("threshold", "Суммы чуть ниже порога", {"below_threshold"}),
    ("travel", "Две далёкие точки", {"impossible_travel"}),
    ("single", "Необычный одиночный перевод", set()),
]
TITLES = {key: title for key, title, _ in KINDS}
SCHEME_RULE = {  # чьё обычное объяснение подходит схеме
    "split_merge": ("split_merge",),
    "cycle": ("cycle",),
    "collector": ("collector_out", "collector_forwarded"),
    "chain": ("chain", "transit"),
    "series": ("drain", "burst"),
    "gathering": ("collector_in",),
    "threshold": ("below_threshold",),
    "travel": ("impossible_travel",),
}

CHECKS = {
    "split_merge": "Выяснить, зачем сумму делили между несколькими счетами и кто получил итог.",
    "cycle": "Выяснить, был ли настоящий товар, услуга или долг между участниками круга.",
    "collector": "Связаться с отправителями (за что платили) и проверить получателя вывода.",
    "chain": "Проследить каждую пересылку: основание, связь участников, где деньги сейчас.",
    "series": "Подтвердить у клиента, что переводы сделал он сам и знает получателей.",
    "gathering": "Связаться с отправителями: за что платили. Посмотреть, куда уходят деньги.",
    "threshold": "Проверить, не обходят ли порог дополнительного контроля.",
    "travel": "Связаться с клиентом: у него ли карта и делал ли он обе операции.",
    "single": "Уточнить у клиента назначение перевода и знаком ли ему получатель.",
}


@dataclass(frozen=True)
class Case:
    number: int
    kind: str
    title: str
    summary: str  # одна фраза с цифрами
    tids: tuple[str, ...]  # по времени
    accounts: tuple[str, ...]  # в порядке появления
    amount: float  # сумма схемы, без двойного счёта пересылок
    score: int
    start: pd.Timestamp
    end: pd.Timestamp
    why: tuple[str, ...]
    check: str
    innocent: str
    start_account: str  # с кого начать разбор

    @property
    def route(self) -> str:
        """Путь денег одной строкой, если он линейный."""
        if self.kind not in ("chain", "cycle"):
            return ""
        path = self.accounts + (self.accounts[:1] if self.kind == "cycle" else ())
        return " → ".join(path) if len(path) <= 7 else ""

    @property
    def label(self) -> str:
        return f"{self.number}. {self.title} · {money(self.amount)} · {self.start:%d.%m}"


def duration(minutes: float) -> str:
    minutes = max(1, int(minutes))  # целые минуты вниз — так же считают и сами правила
    if minutes < 90:
        return f"{minutes} мин"
    hours, rest = divmod(minutes, 60)
    if hours < 48:
        return f"{hours} ч {rest:02d} мин" if rest else f"{hours} ч"
    days = round(minutes / 1440)
    return f"{days} {plural(days, 'день', 'дня', 'дней')}"


def _count(n: int, one: str, few: str, many: str) -> str:
    return f"{n} {plural(n, one, few, many)}"


def _collector(ops: pd.DataFrame) -> str:
    """Счёт, на который собирали деньги."""
    outs = ops[ops["rules"].map(lambda r: "collector_out" in r)]
    return (outs["sender_account"] if len(outs) else ops["receiver_account"]).mode().iloc[0]


def _whole_scheme(analysis: Analysis, kind: str, tids: list[str]) -> list[str]:
    """Сбор и раздача состоят и из операций с оценкой ниже 70: без них «перевели 0 человек»."""
    wanted = {"collector": ("collector_out",), "series": ("burst", "drain"),
              "gathering": ("collector_in",)}.get(kind, ())
    if kind == "chain" and len(tids) == 1:  # одна операция — ещё не цепочка
        wanted = ("chain", "transit", "transit_in")
    related = [other for tid in tids for signal in analysis.signals[tid]
               if signal.rule in wanted for other in signal.related]
    return list(dict.fromkeys(tids + related))


def _sent_after(analysis: Analysis, account: str, since: pd.Timestamp) -> float:
    table = analysis.transactions
    return float(table.loc[(table["sender_account"] == account) & (table["timestamp"] >= since),
                           "amount"].sum())


def _describe(analysis: Analysis, kind: str, ops: pd.DataFrame, amount: float,
              accounts: tuple[str, ...]) -> tuple[str, str]:
    """Фраза о деле и счёт, с которого начать."""
    first, last = ops.iloc[0], ops.iloc[-1]
    span = duration((last["timestamp"] - first["timestamp"]).total_seconds() / 60)
    if kind == "chain":
        return (f"{money(amount)} за {span} прошли через "
                f"{_count(len(accounts), 'счёт', 'счёта', 'счетов')}", first["sender_account"])
    if kind == "cycle":
        return (f"{money(amount)} вернулись отправителю за {span} через "
                f"{_count(len(accounts) - 1, 'посредника', 'посредников', 'посредников')}",
                first["sender_account"])
    if kind == "split_merge":
        sink = ops["receiver_account"].mode().iloc[0]
        return (f"{money(amount)} раздробили по счетам и за {span} снова собрали на {sink}",
                sink)
    if kind in ("collector", "gathering"):
        hub = _collector(ops)
        payers = ops[ops["receiver_account"] == hub]["sender_account"].nunique()
        paid = (f"{_count(payers, 'человек', 'человека', 'человек')} "
                f"{plural(payers, 'перевёл', 'перевели', 'перевели')} {money(amount)} на {hub}")
        if kind == "collector":
            return f"{paid}, и деньги ушли дальше", hub
        left = _sent_after(analysis, hub, first["timestamp"])
        return (f"{paid} за {span}, "
                + (f"дальше с него ушло {money(left)}" if left else "дальше деньги пока не ушли"),
                hub)
    if kind == "series":
        sender = ops["sender_account"].mode().iloc[0]
        receivers = ops["receiver_account"].nunique()
        return (f"{sender} за {span} разослал {money(amount)} "
                f"{_count(receivers, 'получателю', 'получателям', 'получателям')}", sender)
    if kind == "threshold" and len(ops) == 1:
        return (f"{first['sender_account']} перевёл {money(amount)} — чуть ниже круглой суммы",
                first["sender_account"])
    if kind == "threshold":
        return (f"{_count(len(ops), 'перевод', 'перевода', 'переводов')} чуть ниже круглой "
                f"суммы, всего {money(amount)}", first["sender_account"])
    if kind == "travel":
        return (f"{first['sender_account']}: платёж {money(amount)} в городе {first['city']}, "
                "куда за это время не добраться", first["sender_account"])
    return (f"{first['sender_account']} → {first['receiver_account']}: {money(amount)}",
            first["sender_account"])


def _case_reasons(analysis: Analysis, ops: pd.DataFrame) -> tuple[str, ...]:
    """Три главные причины дела: сначала сама схема, потом суммы и время."""
    found: dict[str, str] = {}
    for tid in ops.sort_values(["risk_score", "amount"], ascending=False)["transaction_id"]:
        for signal in analysis.signals[tid]:
            if signal.rule in REASON_ORDER:
                found.setdefault(signal.rule, signal.text)
    return tuple(found[rule] for rule in sorted(found, key=REASON_ORDER.index))[:3]


def build_cases(analysis: Analysis) -> list[Case]:
    if "cases" not in analysis.cache:
        analysis.cache["cases"] = _build_cases(analysis)
    return analysis.cache["cases"]


def _build_cases(analysis: Analysis) -> list[Case]:
    table = analysis.transactions.set_index("transaction_id", drop=False).rename_axis("tid")
    flagged = set(table.index[table["risk_score"] >= HIGH])
    parent = {tid: tid for tid in flagged}

    def root(tid: str) -> str:
        while parent[tid] != tid:
            parent[tid] = parent[parent[tid]]
            tid = parent[tid]
        return tid

    for tid in flagged:
        for signal in analysis.signals[tid]:
            if signal.rule == "ml_anomaly":
                continue
            for other in signal.related:
                if other in flagged:
                    parent[root(tid)] = root(other)

    groups: dict[str, list[str]] = {}
    for tid in flagged:
        groups.setdefault(root(tid), []).append(tid)

    drafts = []
    for tids in groups.values():
        ops = table.loc[tids].sort_values(["timestamp", "transaction_id"])
        rules = Counter(r for rs in ops["rules"] for r in rs if r != "ml_anomaly")
        kind = next(key for key, _, wanted in KINDS if not wanted or wanted & set(rules))
        why = _case_reasons(analysis, ops)
        ops = table.loc[_whole_scheme(analysis, kind, tids)].sort_values(
            ["timestamp", "transaction_id"])
        accounts = tuple(dict.fromkeys(
            a for pair in zip(ops["sender_account"], ops["receiver_account"]) for a in pair))
        if kind in ("chain", "cycle", "split_merge"):
            amount = float(ops["amount"].max())
        elif kind in ("collector", "gathering"):
            incoming = ops[ops["receiver_account"] == _collector(ops)]
            amount = float((incoming if len(incoming) else ops)["amount"].sum())
        else:
            amount = float(ops["amount"].sum())
        summary, start_account = _describe(analysis, kind, ops, amount, accounts)
        # Объяснение — от самой схемы; у одиночных операций — от самого весомого признака.
        by_weight = sorted(rules, key=lambda r: -RULES[r].weight)
        innocent = next((INNOCENT[r] for r in (*SCHEME_RULE.get(kind, ()), *by_weight)
                         if r in rules and r in INNOCENT),
                        "обычный платёж, причину которого знает только клиент")
        drafts.append(dict(
            kind=kind, title=TITLES[kind], summary=summary,
            tids=tuple(ops["transaction_id"]), accounts=accounts, amount=amount,
            score=int(ops["risk_score"].max()), start=ops["timestamp"].iloc[0],
            end=ops["timestamp"].iloc[-1], why=why, check=CHECKS[kind], innocent=innocent,
            start_account=start_account,
        ))

    # Сначала схемы из многих операций с высокой оценкой и большими деньгами.
    drafts.sort(key=lambda d: (d["kind"] == "single", -d["score"], -d["amount"], d["tids"][0]))
    return [Case(number=i, **draft) for i, draft in enumerate(drafts, 1)]

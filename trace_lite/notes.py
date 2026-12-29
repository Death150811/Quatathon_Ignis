"""Общие тексты и выборки по счёту: ими пользуются приложение, сайт и отчёты."""

from __future__ import annotations

import pandas as pd

from .accounts import TAG_VICTIM
from .context import money, plural
from .engine import Analysis
from .rules import INNOCENT, RULES
from .scoring import MEDIUM

ETHICS = (
    "TRACE Lite - вспомогательная аналитическая система. Высокий риск-скор означает, что "
    "операция заслуживает дополнительной проверки, но не доказывает мошенничество или "
    "виновность владельца счёта. Окончательное решение принимает человек."
)
DRAFT_LABEL = ("Черновик для аналитика. Сформирован автоматически из рассчитанных признаков "
               "(без языковой модели).")
CHECKS = {
    "chain": "Проследить всю цепочку и выяснить основание каждой пересылки.",
    "transit": "Узнать, откуда пришли деньги и почему сразу ушли дальше.",
    "transit_in": "Узнать, откуда пришли деньги и почему сразу ушли дальше.",
    "collector_in": "Связаться с отправителями: за что они платили.",
    "collector_out": "Проверить получателя крупного перевода и основание платежа.",
    "collector_forwarded": "Связаться с отправителями: за что они платили.",
    "cycle": "Выяснить, был ли реальный товар, услуга или долг между участниками круга.",
    "split_merge": "Выяснить, зачем сумму делили между несколькими счетами.",
    "impossible_travel": "Связаться с клиентом: у него ли карта и делал ли он обе операции.",
    "burst": "Подтвердить у клиента, что серию переводов сделал он сам.",
    "drain": "Срочно подтвердить у клиента, что переводы новым получателям сделал он сам.",
    "night": "Подтвердить у клиента, что операцию сделал он сам.",
    "below_threshold": "Проверить, не обходят ли порог дополнительного контроля.",
    "amount_spike": "Уточнить у клиента назначение крупного перевода.",
    "young_account": "Проверить документы и историю открытия счёта.",
    "new_receiver": "Уточнить у клиента, кто этот получатель и за что перевод.",
}

# Кто совершает действие, о котором говорит правило. Остальные правила касаются обеих сторон.
ACTOR = {
    **dict.fromkeys(("transit", "collector_out", "impossible_travel", "burst", "drain", "night",
                     "amount_spike", "new_receiver"), "sender_account"),
    **dict.fromkeys(("transit_in", "collector_in", "collector_forwarded"), "receiver_account"),
}
# Что проверить, если действие совершил не этот счёт, а тот, кто с ним связан.
OTHER_CHECKS = {
    "transit": "Выяснить, за что {who} переслал сюда только что полученные деньги.",
    "collector_out": "Выяснить, за что {who} перевёл сюда собранные деньги.",
    "impossible_travel": "Связаться с отправителем {who}: у него ли карта и делал ли он платёж.",
    "burst": "Спросить отправителя {who}: он ли сделал серию переводов.",
    "drain": "Спросить отправителя {who}: он ли сделал серию переводов.",
    "night": "Спросить отправителя {who}: он ли сделал ночной перевод.",
    "amount_spike": "Уточнить у отправителя {who} назначение крупного перевода.",
    "new_receiver": "Уточнить у отправителя {who}, знаком ли ему этот счёт.",
    "transit_in": "Спросить клиента, за что он платил {who}: получатель сразу отправил деньги "
                  "дальше.",
    "collector_in": "Спросить клиента, за что он платил {who}: туда же переводят многие.",
    "collector_forwarded": "Спросить клиента, за что он платил {who}: собранные там деньги ушли "
                           "дальше.",
}

VICTIM_NOTE = ("Возможно, клиент сам пострадал. Оценка показывает срочность: сначала свяжитесь "
               "с ним.")


def account_operations(analysis: Analysis, account: str) -> pd.DataFrame:
    table = analysis.transactions
    mine = table[(table["sender_account"] == account) | (table["receiver_account"] == account)]
    return mine.sort_values(["timestamp", "transaction_id"])


def account_patterns(analysis: Analysis, account: str) -> list[str]:
    """Правила, сработавшие на операциях счёта со средним и высоким риском."""
    operations = account_operations(analysis, account)
    found = {
        rule
        for row in operations[operations["risk_score"] >= MEDIUM].itertuples()
        for rule in row.rules
        if rule != "ml_anomaly"
    }
    return sorted(found, key=lambda r: (-RULES[r].weight, r))


def _whose(analysis: Analysis, account: str) -> dict[str, str]:
    """Правило -> чей это поступок: "" если самого счёта, иначе номер другой стороны."""
    operations = account_operations(analysis, account)
    risky = operations[operations["risk_score"] >= MEDIUM].sort_values(
        ["risk_score", "amount"], ascending=False)
    whose: dict[str, str] = {}
    for _, row in risky.iterrows():
        for rule in row["rules"]:
            actor = row[ACTOR[rule]] if rule in ACTOR else account
            if actor == account:
                whose[rule] = ""
            else:
                whose.setdefault(rule, actor)
    return whose


def account_checks(analysis: Analysis, account: str) -> list[str]:
    """Что проверить по счёту. Чужие действия не приписываются клиенту."""
    whose = _whose(analysis, account)
    rules = [r for r in account_patterns(analysis, account) if r in CHECKS]
    # Сначала то, что сделал сам счёт, потом вопросы к другой стороне.
    rules.sort(key=lambda r: bool(whose[r]))
    return list(dict.fromkeys(
        OTHER_CHECKS[r].format(who=whose[r]) if whose[r] else CHECKS[r] for r in rules))[:4]


def account_excuses(analysis: Analysis, account: str) -> list[str]:
    """Невиновные объяснения; если действие чужое, сказано чьё."""
    whose = _whose(analysis, account)
    rules = [r for r in account_patterns(analysis, account) if r in INNOCENT]
    rules.sort(key=lambda r: bool(whose[r]))
    found = {}  # одно объяснение не повторяем для двух правил
    for r in rules:
        found.setdefault(INNOCENT[r], f"счёт {whose[r]}: {INNOCENT[r]}" if whose[r]
                         else INNOCENT[r])
    return list(found.values())[:4]


def account_chains(analysis: Analysis, account: str) -> list:
    return [c for c in analysis.chains + analysis.cycles if account in c.accounts]


def _operations(n: int) -> str:
    return f"{n} {plural(n, 'операция', 'операции', 'операций')}"


def account_note(analysis: Analysis, account: str) -> dict[str, list[str]]:
    """Структурированная справка: раздел -> пункты. Только факты из анализа."""
    row = analysis.accounts.set_index("account").loc[account]
    operations = account_operations(analysis, account)

    summary = [
        f"Счёт {account}: оценка {row['risk_score']} из 100, уровень {row['level']}.",
        f"Роль в движении денег: {row['role'].lower()}"
        + (f" ({', '.join(row['tags'])})" if row["tags"] else "") + ".",
        f"Отправлено {money(row['sent_sum'])} ({_operations(row['sent_count'])}), получено "
        f"{money(row['received_sum'])} ({_operations(row['received_count'])}), "
        f"контрагентов: {row['counterparties']}.",
    ]
    key = operations.sort_values(["risk_score", "amount"], ascending=False).head(6)
    key = key[key["risk_score"] >= MEDIUM].sort_values("timestamp")
    facts = [
        f"{r.transaction_id}, {r.timestamp:%d.%m %H:%M}: {r.sender_account} > "
        f"{r.receiver_account}, {money(r.amount)}, риск {r.risk_score}: {r.reasons[0]}."
        for r in key.itertuples()
    ]
    links = []
    for chain in account_chains(analysis, account)[:4]:
        links.append(" > ".join(chain.accounts) + f" ({money(chain.amount)}, "
                     f"{chain.txs[0].time:%d.%m %H:%M} - {chain.txs[-1].time:%d.%m %H:%M}; "
                     + ", ".join(t.tid for t in chain.txs) + ")")
    if TAG_VICTIM in row["tags"]:
        summary.insert(1, VICTIM_NOTE)
    checks = account_checks(analysis, account)
    innocent = account_excuses(analysis, account)

    note = {
        "Кратко": summary,
        "Почему обратить внимание": list(row["reasons"]),
        "Ключевые операции": facts or ["Операций среднего и высокого риска нет."],
        "Связи и цепочки": links or ["В цепочках пересылок счёт не найден."],
        "Что проверить": checks or ["Дополнительная проверка по признакам не требуется."],
        "Возможные обычные объяснения":
            innocent or ["Признаков, требующих объяснения, не найдено."],
    }
    return note

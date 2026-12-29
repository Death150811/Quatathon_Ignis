"""«Объясни этот счёт»: ответы на частые вопросы по посчитанным признакам.

Работает без сети и без ключей: каждый ответ собран из результатов анализа и
ссылается на номера операций. Ответ внешней модели в llm.py, он необязателен.
"""

from __future__ import annotations

from .accounts import TAG_VICTIM
from .cases import build_cases
from .context import money, plural
from .engine import Analysis
from .notes import VICTIM_NOTE, account_checks, account_excuses, account_operations
from .rules import RULES
from .scoring import MEDIUM, score_signals
from .tracing import trace_money

QUESTIONS = {
    "why": "Почему такая оценка?",
    "money": "Откуда пришли и куда ушли деньги?",
    "check": "Что проверить в первую очередь?",
    "innocent": "Есть ли этому обычное объяснение?",
    "weight": "Какие признаки решают?",
}


def _key_operations(analysis: Analysis, account: str, limit: int):
    operations = account_operations(analysis, account)
    ranked = operations.sort_values(["risk_score", "amount"], ascending=False)
    return ranked[ranked["risk_score"] >= MEDIUM].head(limit)


def _line(row) -> str:
    return (f"[{row.transaction_id}] {row.timestamp:%d.%m %H:%M}, {row.sender_account} > "
            f"{row.receiver_account}, {money(row.amount)}, оценка {row.risk_score}")


def _why(analysis: Analysis, account: str) -> list[str]:
    row = analysis.accounts.set_index("account").loc[account]
    lines = [f"Оценка счёта {row['risk_score']} из 100, уровень {row['level']}. Оценка "
             "говорит, что проверить раньше. О вине она не говорит."]
    if TAG_VICTIM in row["tags"]:
        lines.append(VICTIM_NOTE)
    lines += list(row["reasons"])
    for op in _key_operations(analysis, account, 3).itertuples():
        lines.append(f"{_line(op)}: {'; '.join(op.reasons)}")
    return lines


def _operations(table) -> str:
    return f"{len(table)} {plural(len(table), 'операция', 'операции', 'операций')}"


def _money(analysis: Analysis, account: str) -> list[str]:
    operations = account_operations(analysis, account)
    received = operations[operations["receiver_account"] == account]
    sent = operations[operations["sender_account"] == account]
    lines = [f"Всего получено {money(received['amount'].sum())} ({_operations(received)}), "
             f"отправлено {money(sent['amount'].sum())} ({_operations(sent)})."]
    for title, table, other in (("Крупное поступление", received, "sender_account"),
                                ("Крупный перевод", sent, "receiver_account")):
        for op in table.nlargest(3, "amount").itertuples():
            direction = "от" if other == "sender_account" else "на"
            lines.append(f"{title}: {money(op.amount)} {direction} {getattr(op, other)} "
                         f"[{op.transaction_id}], {op.timestamp:%d.%m %H:%M}")
    suspicious = list(received[received["risk_score"] >= 70]["transaction_id"])
    if suspicious:
        trace = trace_money(analysis, suspicious)
        where = ", ".join(f"{holder} ({money(amount)})"
                          for holder, amount in list(trace.holders.items())[:4])
        rest = len(trace.holders) - 4
        if rest > 0:
            where += f" и ещё {rest} {plural(rest, 'счёт', 'счёта', 'счетов')}"
        lines.append(f"Из {money(trace.start)}, пришедших подозрительными операциями, по оценке "
                     f"к {trace.until:%d.%m %H:%M} деньги находятся здесь: {where}. Остатков в "
                     "файле нет: считаем, что пришедшие деньги тратятся первыми.")
    return lines


def _check(analysis: Analysis, account: str) -> list[str]:
    checks = account_checks(analysis, account)
    if not checks:
        return ["Дополнительная проверка по признакам не требуется."]
    top = _key_operations(analysis, account, 1)
    lines = [f"Начните с операции {_line(next(top.itertuples()))}."] if len(top) else []
    lines += checks
    mine = [case for case in build_cases(analysis) if account in case.accounts]
    if mine:
        names = ", ".join(f"{case.number} «{case.title}»" for case in mine[:4])
        more = f" и ещё {len(mine) - 4}" if len(mine) > 4 else ""
        lines.append(f"Счёт входит в {'дело' if len(mine) == 1 else 'дела'} {names}{more}. "
                     "Разберите схему целиком на странице «Дела».")
    return lines


def _innocent(analysis: Analysis, account: str) -> list[str]:
    found = account_excuses(analysis, account)
    if not found:
        return ["Признаков, требующих объяснения, не найдено."]
    return ["Возможные обычные объяснения:"] + [
        text[0].upper() + text[1:] for text in found
    ] + ["Если клиент подтвердит одно из них, отметьте «проверено: вопросов нет»."]


def _weight(analysis: Analysis, account: str) -> list[str]:
    """Что было бы с оценкой главной операции без каждого из признаков."""
    top = _key_operations(analysis, account, 1)
    if not len(top):
        return ["У счёта нет операций среднего или высокого риска."]
    op = next(top.itertuples())
    signals = analysis.signals[op.transaction_id]
    lines = [f"Главная операция {_line(op)}. Что будет, если убрать по одному признаку:"]
    for signal in signals:
        without = score_signals([s for s in signals if s is not signal])
        lines.append(f"без «{RULES[signal.rule].title}»: {without} вместо {op.risk_score}")
    lines.append("Чем сильнее падает оценка, тем важнее проверить именно этот признак.")
    return lines


ANSWERS = {"why": _why, "money": _money, "check": _check, "innocent": _innocent,
           "weight": _weight}


def answer(analysis: Analysis, account: str, question: str) -> list[str]:
    """Строки ответа на один из вопросов QUESTIONS."""
    return ANSWERS[question](analysis, account)

"""Связка браузера с модулем анализа: CSV на входе, JSON для страницы на выходе.

calculate() разбирает файл и запоминает его. Дорогое (подробности дела, первый сигнал, ответы
о счёте, крипто-файл) считает ask(), только когда страница об этом спросит. Для демо-файла
scripts/build_site.py теми же функциями считает всё заранее.
"""

from __future__ import annotations

import json
from dataclasses import asdict, dataclass

import pandas as pd

from trace_lite import Analysis, DataError, LoadResult, analyze, load_csv
from trace_lite.accounts import MIDDLE, TAG_VICTIM
from trace_lite.assistant import QUESTIONS, answer
from trace_lite.cases import Case, build_cases, duration
from trace_lite.cleared import cleared
from trace_lite.context import money
from trace_lite.crypto import (LOW_CONFIDENCE, CryptoData, Link, find_links, find_peel_chains,
                               load_crypto)
from trace_lite.diagnostics import rule_combinations, rule_statistics
from trace_lite.early import alarm_text, first_alarm
from trace_lite.forecast import arrivals, next_move
from trace_lite.forecast import overview as forecast_overview
from trace_lite.learning import TRAIT_RULES, all_traits
from trace_lite.network import communities, suspicious_groups
from trace_lite.notes import CHECKS, VICTIM_NOTE, account_checks, account_excuses
from trace_lite.quality import evaluate
from trace_lite.rules import INNOCENT, RULES
from trace_lite.scoring import MEDIUM
from trace_lite.summary import (CHANNELS, UNKNOWN, by_age, by_channel, by_city, by_hour,
                                file_facts)
from trace_lite.tape import MAX_DRAWN, tape_data
from trace_lite.tracing import Flow, Trace, trace_money


@dataclass
class Opened:
    """Файл, открытый на странице."""
    loaded: LoadResult
    analysis: Analysis


opened: Opened | None = None


def to_json(value) -> str:
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"), allow_nan=False)


def records(frame: pd.DataFrame) -> list[dict]:
    return json.loads(frame.to_json(orient="records", date_format="iso", double_precision=15))


def calculate(content) -> str:
    """Анализ файла. Непригодный файл не вытесняет открытый: возвращается только ошибка."""
    global opened
    try:
        loaded = load_csv(content)
    except DataError as error:
        return to_json({"error": str(error)})
    opened = Opened(loaded, analyze(loaded.df))
    return to_json(overview(opened))


def ask(kind: str, key) -> str:
    """Ответ на вопрос страницы об открытом файле."""
    return to_json(QUERIES[kind](opened, key))


def overview(file: Opened) -> dict:
    """Всё, что нужно разделам сразу после загрузки."""
    a, loaded = file.analysis, file.loaded
    transactions = records(a.transactions)
    for tx in transactions:
        tx["signals"] = [
            dict(rule=s.rule, text=s.text, contribution=round(s.contribution * 100, 2),
                 related=s.related)
            for s in a.signals[tx["transaction_id"]]
        ]

    def route(chain) -> list[str]:
        return [t.tid for t in chain.txs]

    return dict(
        tx=transactions, accounts=records(a.accounts),
        warnings=loaded.warnings + a.warnings, skipped=records(loaded.skipped),
        rules={k: dict(**asdict(r), innocent=INNOCENT.get(k), check=CHECKS.get(k))
               for k, r in RULES.items()},
        chains=list(map(route, a.chains)), cycles=list(map(route, a.cycles)),
        groups=suspicious_groups(a), communities=communities(a),
        cases=[case_row(a, case) for case in build_cases(a)], trait_rules=TRAIT_RULES,
        middlemen=int((a.accounts["role"] == MIDDLE).sum()),
        cleared=[dict(title=g.title, found=g.found, why=g.why,
                      tids=list(g.operations.sort_values("amount", ascending=False)
                                ["transaction_id"]))
                 for g in cleared(a)],
        facts=facts(a), quality=quality(file), questions=QUESTIONS,
        channels=CHANNELS, unknown=UNKNOWN, victim=dict(tag=TAG_VICTIM, note=VICTIM_NOTE),
    )


def case_row(analysis: Analysis, case: Case) -> dict:
    """Дело в списке: всё, кроме движения денег."""
    span = duration((case.end - case.start).total_seconds() / 60) if case.end > case.start else ""
    return dict(asdict(case), start=case.start.isoformat(), end=case.end.isoformat(), span=span,
                route=case.route, traits=all_traits(analysis)[case.number])


def facts(analysis: Analysis) -> dict:
    """Что лежит в файле: числа и сводки по колонкам."""
    numbers = file_facts(analysis)
    return dict(numbers, start=numbers["start"].isoformat(), end=numbers["end"].isoformat(),
                channel=records(by_channel(analysis)), city=records(by_city(analysis)),
                hour=records(by_hour(analysis)), age=records(by_age(analysis)))


def quality(file: Opened) -> dict | None:
    """Точность и полнота, если в файле есть разметка."""
    labels = file.loaded.labels
    if not labels:
        return None
    main, softer = (evaluate(file.analysis, labels), evaluate(file.analysis, labels, MEDIUM))
    return dict(column=file.loaded.label_column, precision=main.precision, recall=main.recall,
                positives=main.positives, clean=main.clean,
                missed=list(main.missed["transaction_id"]),
                false_alarms=list(main.false_alarms["transaction_id"]),
                softer=dict(precision=softer.precision, recall=softer.recall))


# --- По запросу страницы ---------------------------------------------------------------------

def _flows(analysis: Analysis, case: Case) -> tuple[Trace, list[Flow]]:
    trace, own = trace_money(analysis, case.tids), set(case.tids)
    return trace, [f for f in trace.flows if f.tid in own]


def _tape(analysis: Analysis, case: Case, flows: list[Flow], flag: dict | None = None) -> dict:
    done = ("Все переводы дела показаны. Справа видно, у кого деньги были в этот момент."
            if len(flows) > 1 else "Это единственный перевод в деле.")
    return tape_data(analysis, flows, case.title, done, flag)


def case_page(file: Opened, number: int) -> dict:
    """Движение денег в деле: лента, где деньги сейчас, куда их тратили дальше."""
    analysis, case = file.analysis, build_cases(file.analysis)[number - 1]
    trace, flows = _flows(analysis, case)
    accounts, move = analysis.accounts.set_index("account"), next_move(analysis, case)
    return dict(
        forecast=asdict(move) if move else None,
        tape=_tape(analysis, case, flows),
        cut=f"Показаны {MAX_DRAWN} самых крупных переводов из {len(flows)}."
            if len(flows) > MAX_DRAWN else "",
        moves=len(flows), start=trace.start, until=trace.until.isoformat(),
        holders=[dict(account=account, amount=amount, share=amount / trace.start,
                      risk=int(accounts.loc[account, "risk_score"]),
                      role=", ".join(accounts.loc[account, "tags"])
                           or accounts.loc[account, "role"].lower())
                 for account, amount in trace.holders.items()],
        rest=trace.start - sum(trace.holders.values()),
        later=[dict(tid=f.tid, time=f.time.isoformat(), sender=f.sender, receiver=f.receiver,
                    amount=f.amount) for f in trace.flows if f.tid not in set(case.tids)],
    )


def alarm(file: Opened, number: int) -> dict | None:
    """Первый сигнал: файл проигрывается заново, поэтому считается отдельно от страницы дела."""
    known = file.analysis.cache.setdefault("alarms", {})
    if number not in known:
        known[number] = _alarm(file, number)
    return known[number]


def _alarm(file: Opened, number: int) -> dict | None:
    case = build_cases(file.analysis)[number - 1]
    flows = _flows(file.analysis, case)[1]
    found = first_alarm(file.loaded.df, case.tids) if len(flows) > 1 else None
    if found is None:
        return None
    flag = {"tid": found.tid, "text": f"Первый сигнал: {found.score}"}
    return dict(step=found.step, total=found.total, tid=found.tid, time=found.time.isoformat(),
                score=found.score, text=alarm_text(found, case),
                flag=_tape(file.analysis, case, flows, flag).get("alarm"))


def forecast(file: Opened, _key=None) -> dict:
    """Сколько держатся крупные суммы и насколько верен прогноз следующего перевода."""
    return forecast_overview(file.analysis)


def arrival(file: Opened, number: int) -> list[dict]:
    """Через сколько минут после первого сигнала деньги дошли до последнего счёта дела."""
    case, found = build_cases(file.analysis)[number - 1], alarm(file, number)
    if found is None:
        return []
    return [asdict(a) for a in arrivals(file.analysis, case, pd.Timestamp(found["time"]))]


def answers(file: Opened, account: str) -> dict[str, list[str]]:
    """Ответы на все вопросы о счёте."""
    return {question: answer(file.analysis, account, question) for question in QUESTIONS}


def advice(file: Opened, account: str) -> dict[str, list[str]]:
    """Что проверить по счёту и обычные объяснения. Чужие действия клиенту не приписываются."""
    return dict(checks=account_checks(file.analysis, account),
                excuses=account_excuses(file.analysis, account))


def rules(file: Opened, _key=None) -> dict:
    """Сколько раз сработал каждый признак и что изменилось бы без него."""
    return dict(stats=records(rule_statistics(file.analysis)),
                combinations=records(rule_combinations(file.analysis)))


def crypto(file: Opened, content) -> dict:
    """Второй CSV: связи счетов с кошельками и цепочки остатка."""
    analysis = file.analysis
    try:
        data = load_crypto(content)
    except DataError as error:
        return {"error": str(error)}
    wallets = (set(data.transfers["wallet_from"]) | set(data.transfers["wallet_to"])) - {""}
    risk = dict(zip(analysis.accounts["account"], analysis.accounts["risk_score"]))
    return dict(
        warnings=data.warnings, transfers=len(data.transfers), wallets=len(wallets),
        links=[dict(account=x.account, risk=int(risk.get(x.account, 0)), wallet=x.wallet,
                    side=x.side, matches=len(x.matches), confidence=x.confidence,
                    reliable=x.confidence != LOW_CONFIDENCE,
                    chance="< 0,001" if x.chance < 0.001 else f"{x.chance:.3f}".replace(".", ","),
                    lines=_match_lines(analysis, data, x))
               for x in find_links(analysis, data)],
        peels=[dict(wallets=c.wallets, start=c.start, end=c.end, peeled=c.peeled, ids=c.ids)
               for c in find_peel_chains(data)[:5]],
    )


def _match_lines(analysis: Analysis, data: CryptoData, link: Link) -> list[str]:
    bank = analysis.transactions.set_index("transaction_id")
    transfers = data.transfers.set_index("id")
    lines = []
    for match in link.matches:
        operation, transfer = bank.loc[match.tid], transfers.loc[match.crypto_id]
        later, order = ("через", "") if match.minutes >= 0 else ("за", " до этого")
        lines.append(
            f"[{match.tid}] {operation['timestamp']:%d.%m %H:%M} {operation['sender_account']} > "
            f"{operation['receiver_account']}, {money(match.bank_amount)}; {later} "
            f"{abs(match.minutes):.0f} мин{order} крипта на {money(match.crypto_amount)}: "
            f"{transfer['wallet_from'] or 'не указан'} > {transfer['wallet_to']} "
            f"({match.crypto_id})")
    return lines


QUERIES = {"case": case_page, "alarm": alarm, "answers": answers, "advice": advice,
           "rules": rules, "crypto": crypto, "forecast": forecast, "arrival": arrival}

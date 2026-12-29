"""Главная функция анализа: таблица транзакций -> оценки, причины, схемы."""

from __future__ import annotations

from dataclasses import dataclass, field

import pandas as pd

from .accounts import score_accounts
from .chains import Chain, build_chains, find_cycles, find_slow_chains
from .context import Context
from .model import anomaly_rule
from .profiles import find_batch_payments, find_merchants, find_regular_payees
from .rules import Env, Signal, run_rules
from .scoring import HIGH, calculate_transaction_risk

FEW_OPERATIONS = 20  # если меньше, обычное поведение счетов не видно, анализ об этом предупреждает


@dataclass
class Analysis:
    transactions: pd.DataFrame  # в порядке исходного файла
    accounts: pd.DataFrame  # по убыванию риска
    signals: dict[str, list[Signal]]  # transaction_id -> сигналы
    chains: list[Chain]  # цепочки с хотя бы одним посредником
    cycles: list[Chain]
    merchants: set[str]
    warnings: list[str]
    cache: dict = field(default_factory=dict, repr=False)  # дела и сообщества: считаем раз

    def results(self) -> pd.DataFrame:
        """Ровно тот файл, который сдаётся как results.csv."""
        return self.transactions[["transaction_id", "risk_score"]].copy()

    def by_risk(self) -> pd.DataFrame:
        return self.transactions.sort_values(
            ["risk_score", "amount", "transaction_id"], ascending=[False, False, True]
        )


def analyze(df: pd.DataFrame, use_model: bool = True) -> Analysis:
    ctx = Context(df)
    merchants = find_merchants(ctx)
    batch = find_batch_payments(ctx)
    chain_index = build_chains(ctx, merchants, batch)
    slow_chains = find_slow_chains(ctx, merchants, chain_index)
    chain_index.chains.extend(slow_chains)
    env = Env(
        ctx=ctx,
        merchants=merchants,
        batch=batch,
        regular=find_regular_payees(ctx),
        chains=chain_index,
        slow_chains=slow_chains,
        cycles=find_cycles(ctx, merchants),
    )
    found = run_rules(env)
    if len(df) < FEW_OPERATIONS:
        found.warnings.append(
            f"В файле мало операций ({len(df)}): сравнивать суммы почти не с чем, часть схем может "
            "не найтись, а оценки могут быть занижены.")
    if use_model:
        anomaly_rule(env, found)

    signals = {t.i: list(found.signals.get(t.i, {}).values()) for t in ctx.tx}
    risk = {i: calculate_transaction_risk(s) for i, s in signals.items()}
    scores = {i: r["risk_score"] for i, r in risk.items()}

    by_id = {t.tid: t.i for t in ctx.tx}
    order = [by_id[str(tid)] for tid in df["transaction_id"]]
    table = df.copy().reset_index(drop=True)
    table["risk_score"] = [scores[i] for i in order]
    table["level"] = [risk[i]["risk_level"] for i in order]
    table["reasons"] = [risk[i]["risk_reasons"] for i in order]
    table["notes"] = [found.notes.get(i, []) for i in order]
    table["rules"] = [risk[i]["detected_patterns"] for i in order]

    return Analysis(
        transactions=table,
        accounts=score_accounts(env, found, scores),
        signals={
            t.tid: sorted(signals[t.i], key=lambda s: -s.contribution) for t in ctx.tx
        },
        chains=sorted(
            chain_index.chains,
            key=lambda c: (-min(scores[t.i] for t in c.txs) // HIGH, -c.hops, -c.amount),
        ),
        cycles=env.cycles,
        merchants=merchants,
        warnings=found.warnings,
    )

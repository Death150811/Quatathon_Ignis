"""Качество правил на размеченном файле: что найдено, что пропущено, где ложная тревога."""

from __future__ import annotations

from dataclasses import dataclass

import pandas as pd

from .engine import Analysis
from .scoring import HIGH


@dataclass(frozen=True)
class Quality:
    found: int  # размеченные подозрительные с оценкой не ниже порога
    missed: pd.DataFrame  # размеченные подозрительные ниже порога
    false_alarms: pd.DataFrame  # размеченные обычные с оценкой не ниже порога
    clean: int  # сколько всего размечено обычных

    @property
    def positives(self) -> int:
        return self.found + len(self.missed)

    @property
    def precision(self) -> float | None:
        flagged = self.found + len(self.false_alarms)
        return self.found / flagged if flagged else None

    @property
    def recall(self) -> float | None:
        return self.found / self.positives if self.positives else None


def evaluate(analysis: Analysis, labels: dict[str, bool], threshold: int = HIGH) -> Quality:
    table = analysis.transactions
    table = table[table["transaction_id"].isin(labels)]
    truth = table["transaction_id"].map(labels).astype(bool)
    flagged = table["risk_score"] >= threshold
    return Quality(
        found=int((truth & flagged).sum()),
        missed=table[truth & ~flagged].sort_values("risk_score", ascending=False),
        false_alarms=table[~truth & flagged].sort_values("risk_score", ascending=False),
        clean=int((~truth).sum()),
    )

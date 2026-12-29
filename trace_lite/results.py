"""Проверка файла results.csv по требованиям организаторов."""

from __future__ import annotations

from pathlib import Path

import pandas as pd

COLUMNS = ["transaction_id", "risk_score"]


def check_results(path: str | Path, expected_ids) -> list[str]:
    """Возвращает список нарушений; пустой список значит, что файл в порядке."""
    path = Path(path)
    if not path.is_file():
        return [f"нет файла {path.name}"]
    header = path.read_text(encoding="utf-8").splitlines()[:1]
    if header != [",".join(COLUMNS)]:
        return [f"заголовок должен быть ровно {','.join(COLUMNS)}"]
    table = pd.read_csv(path, dtype=str, keep_default_na=False, index_col=False)
    problems = []
    ids = table["transaction_id"].str.strip()
    expected = [str(x).strip() for x in expected_ids]
    if len(table) != len(expected):
        problems.append(f"строк {len(table)}, а операций {len(expected)}")
    if ids.duplicated().any():
        problems.append("есть повторяющиеся transaction_id")
    if set(expected) - set(ids):
        problems.append(f"пропущено операций: {len(set(expected) - set(ids))}")
    if set(ids) - set(expected):
        problems.append(f"лишних transaction_id: {len(set(ids) - set(expected))}")
    if not table["risk_score"].str.fullmatch(r"\d{1,3}").all():
        problems.append("risk_score должен быть целым числом")
    elif not table["risk_score"].astype(int).between(0, 100).all():
        problems.append("risk_score вне диапазона 0-100")
    return problems

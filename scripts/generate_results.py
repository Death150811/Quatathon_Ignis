"""Считает оценки основным движком и сохраняет results.csv в корне проекта.

Запуск:  python scripts/generate_results.py [путь_к_transactions.csv] [-o results.csv]
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from trace_lite import DataError, analyze, load_csv  # noqa: E402
from trace_lite.results import check_results  # noqa: E402
from trace_lite.scoring import HIGH, MEDIUM  # noqa: E402


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("input", nargs="?", type=Path, default=ROOT / "data" / "transactions.csv")
    parser.add_argument("-o", "--output", type=Path, default=ROOT / "results.csv")
    args = parser.parse_args()
    try:
        loaded = load_csv(args.input)
    except DataError as exc:
        print(f"Ошибка: {exc}", file=sys.stderr)
        return 1
    analysis = analyze(loaded.df)
    analysis.results().to_csv(args.output, index=False, lineterminator="\n")

    for warning in loaded.warnings + analysis.warnings:
        print("Внимание:", warning)

    # Читаем записанный файл заново и сверяем с номерами операций, прочитанных загрузчиком.
    problems = check_results(args.output, loaded.df["transaction_id"])
    if problems:
        print("Файл результатов не прошёл проверку:", *problems, sep="\n  ", file=sys.stderr)
        return 1

    if len(loaded.skipped):
        print(f"ВНИМАНИЕ: строк с ошибками {len(loaded.skipped)}, их нет в файле результатов:")
        for row in loaded.skipped.head(10).itertuples():
            print(f"  строка {row.строка}: {row.причина}")

    scores = analysis.transactions["risk_score"]
    print(f"Операций: {len(scores)}")
    print(f"  высокий риск (>= {HIGH}): {(scores >= HIGH).sum()}")
    print(f"  средний ({MEDIUM}-{HIGH - 1}): {((scores >= MEDIUM) & (scores < HIGH)).sum()}")
    print(f"  низкий (< {MEDIUM}): {(scores < MEDIUM).sum()}")
    print(f"Проверено и сохранено: {args.output}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

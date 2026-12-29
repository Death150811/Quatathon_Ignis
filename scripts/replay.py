"""Что было бы вживую: проигрывает файл операция за операцией и пишет docs/replay.md.

В обычном режиме система видит весь файл сразу. Здесь на каждом шаге она видит только прошлое,
как это было бы в банке. Скрипт отвечает на три вопроса: сколько операций высокого риска заметны
сразу, сколько позже, и сколько тревог потом пришлось бы снять.

Запуск:  python scripts/replay.py [файл.csv]   (несколько минут на файл из 1000 операций)
"""

from __future__ import annotations

import sys
from concurrent.futures import ProcessPoolExecutor
from datetime import datetime
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from trace_lite import analyze, load_csv  # noqa: E402
from trace_lite.cases import build_cases, duration  # noqa: E402
from trace_lite.scoring import HIGH  # noqa: E402

_RAW: pd.DataFrame | None = None


def _start(raw: pd.DataFrame) -> None:
    global _RAW
    _RAW = raw


def _high_at(moment: datetime) -> tuple[datetime, dict[str, int]]:
    """Операции высокого риска, если смотреть только на прошлое до этого момента."""
    seen = analyze(_RAW[_RAW["timestamp"] <= moment].reset_index(drop=True)).transactions
    seen = seen[seen["risk_score"] >= HIGH]
    return moment, dict(zip(seen["transaction_id"], seen["risk_score"]))


def replay(raw: pd.DataFrame) -> list[tuple[datetime, dict[str, int]]]:
    moments = [t.to_pydatetime() for t in sorted(raw["timestamp"].unique().tolist())]
    with ProcessPoolExecutor(initializer=_start, initargs=(raw,)) as pool:
        return list(pool.map(_high_at, moments, chunksize=8))


def main() -> int:
    path = Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT / "data" / "transactions.csv"
    raw = load_csv(path).df
    final = analyze(raw)
    table = final.transactions.set_index("transaction_id")
    high = set(table.index[table["risk_score"] >= HIGH])

    first: dict[str, datetime] = {}  # когда операция впервые получила 70+
    for moment, seen in replay(raw):
        for tid in seen:
            first.setdefault(tid, moment)
    at_once = {tid for tid in high if first.get(tid) == table.loc[tid, "timestamp"]}
    withdrawn = sorted(set(first) - high)

    lines = [
        "# Если смотреть вживую\n",
        f"Файл `{path.name}` проигран заново: на каждой из {len(raw)} операций система видела "
        "только прошлое. Разметки в файле нет, поэтому здесь видно, насколько сигнал быстрый и "
        "устойчивый, а насколько он верный, проверить нельзя.\n",
        "| что измерено | операций |", "|---|---:|",
        f"| высокий риск по всему файлу | {len(high)} |",
        f"| из них отмечены в тот же момент, когда операция прошла | {len(at_once)} |",
        f"| из них отмечены позже, когда схема стала видна | {len(high - at_once)} |",
        f"| тревога была, но потом снята (в итоге ниже {HIGH}) | {len(withdrawn)} |",
        "\nСняты: " + (", ".join(withdrawn) or "нет") + ".\n",
        "## Дела из нескольких переводов\n",
        "| дело | схема | переводов | первый сигнал на переводе | до последнего перевода |",
        "|---:|---|---:|---:|---:|",
    ]
    early = several = 0
    for case in build_cases(final):
        if len(case.tids) < 2:
            continue
        several += 1
        moment = min(first[tid] for tid in case.tids if tid in first)
        step = sum(table.loc[tid, "timestamp"] <= moment for tid in case.tids)
        early += moment < case.end
        left = duration((case.end - moment).total_seconds() / 60) if moment < case.end else "нет"
        lines.append(f"| {case.number} | {case.title} | {len(case.tids)} | {step} | {left} |")
    lines.append(f"\nСигнал появился раньше последнего перевода в **{early} из {several}** дел.\n")

    target = ROOT / "docs" / "replay.md"
    target.write_text("\n".join(lines), encoding="utf-8", newline="\n")
    print("\n".join(lines))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

"""Помогает ли очередь, которая учится на решениях аналитика.

Скрипт создаёт вымышленные файлы с заранее известными схемами и проходит дела по одному: открывает
верхнее, узнаёт верный ответ, пересчитывает очередь. Так же проходит дела в обычном порядке по
оценке и сравнивает, сколько лишних дел открыто до того, как найдены настоящие схемы. Параметры
выбраны на других файлах, эти в подборе не участвовали.
    python scripts/learning_check.py
"""

from __future__ import annotations

import random
import sys
from concurrent.futures import ProcessPoolExecutor
from math import ceil
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT), str(ROOT / "scripts")]

from benchmark import GROUPS, World  # noqa: E402

from trace_lite import analyze  # noqa: E402
from trace_lite.cases import build_cases  # noqa: E402
from trace_lite.context import plural  # noqa: E402
from trace_lite.learning import queue  # noqa: E402

SEEDS = range(300, 320)
SHARES = (0.8, 0.95, 1.0)
MISTAKES = 0.1  # во втором опыте аналитик ошибается в каждом десятом решении


def make(seed: int) -> tuple[pd.DataFrame, dict]:
    """Один большой файл: обычные переводы, честные похожие случаи и все виды схем."""
    parts = len(GROUPS)
    world = World(seed, people=180 * parts, merchants=14 * parts, days=30, scale=1.0,
                  tx_per_person=4.3)
    world.normal()
    world.payroll(2 * parts)
    for group in GROUPS:
        world.honest_traps()
        world.schemes(group)
    world.everyday_lookalikes()
    world.victim_parts()
    columns = ["transaction_id", "timestamp", "sender_account", "receiver_account", "amount",
               "channel", "city", "sender_account_age_days"]
    return pd.DataFrame(world.rows, columns=columns), world.truth


def is_real(case, truth: dict) -> bool:
    """Дело настоящее, если хотя бы половина его операций из подложенной схемы."""
    planted = [bool(truth[t]) and not truth[t].startswith("H_") for t in case.tids]
    return sum(planted) >= len(planted) / 2


def walk(analysis, real: dict[int, bool], mistakes: float, seed: int) -> dict[int, bool]:
    """Аналитик всегда открывает верхнее дело. Возвращает его решения по порядку."""
    chance, decided = random.Random(seed), {}
    while left := queue(analysis, decided):
        number = left[0][0].number
        decided[number] = real[number] != (chance.random() < mistakes)
    return decided


def wasted(order: list[int], real: dict[int, bool]) -> list[int]:
    """Сколько обычных дел открыто, прежде чем найдены 80, 95 и 100% настоящих."""
    found, honest, need = 0, 0, [ceil(share * sum(real.values())) for share in SHARES]
    result: list[int] = []
    for number in order:
        found += real[number]
        honest += not real[number]
        while len(result) < len(need) and found >= need[len(result)]:
            result.append(honest)
    return result


def one(seed: int) -> dict:
    frame, truth = make(seed)
    analysis = analyze(frame)
    real = {case.number: is_real(case, truth) for case in build_cases(analysis)}
    taught, careless = walk(analysis, real, 0, seed), walk(analysis, real, MISTAKES, seed)
    return dict(cases=len(real), real=sum(real.values()), usual=wasted(list(real), real),
                taught=wasted(list(taught), real), careless=wasted(list(careless), real))


def mean(values) -> float:
    values = list(values)
    return sum(values) / len(values)


def number(value: float) -> str:
    return f"{value:.1f}".replace(".", ",")


def report(files: list[dict]) -> str:
    rows = [("по оценке, как раньше", "usual"), ("с учётом решений", "taught"),
            ("с учётом решений, каждое десятое ошибочно", "careless")]
    better = sum(f["taught"][1] < f["usual"][1] for f in files)
    worse = sum(f["taught"][1] > f["usual"][1] for f in files)
    return "\n".join([
        "# Помогают ли решения аналитика",
        "",
        "Аналитик отмечает в деле, подтвердилось ли подозрение, и порядок остальных дел меняется.",
        "Скрипт `scripts/learning_check.py` проверяет это на файлах со схемами, которые придумали",
        "мы сами. Он открывает дела по одному сверху и узнаёт верный ответ только после открытия.",
        "На данных организаторов так проверить нельзя: в них не отмечено, что подозрительно.",
        "",
        f"Файлов: {len(files)}. Дел в файле в среднем {mean(f['cases'] for f in files):.0f}, из "
        f"них настоящих схем {mean(f['real'] for f in files):.0f}. Настройки выбраны на других "
        "файлах.",
        "",
        "Сколько обычных дел приходится открыть, прежде чем найдена нужная доля схем (в среднем):",
        "",
        "| порядок дел | 80% схем | 95% схем | все схемы |",
        "|---|---|---|---|",
        *(f"| {name} | " + " | ".join(number(mean(f[key][i] for f in files))
                                      for i in range(3)) + " |" for name, key in rows),
        "",
        f"* Для 95% схем лишних дел стало меньше в {better} "
        f"{plural(better, 'файле', 'файлах', 'файлах')} из {len(files)}, больше в {worse}.",
        "* Оценки операций при этом не меняются, меняется только порядок дел.",
        "",
    ])


def main() -> None:
    with ProcessPoolExecutor(4) as pool:
        files = list(pool.map(one, SEEDS))
    path = ROOT / "docs" / "learning.md"
    path.write_text(report(files), encoding="utf-8", newline="\n")
    print(path.read_text(encoding="utf-8"))


if __name__ == "__main__":
    main()

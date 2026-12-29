"""Собирает данные браузерной версии: модуль анализа, готовый демо-анализ, анимации и тексты.

Запускать после любого изменения правил, текстов методологии или анимаций, чтобы сайт показывал
то же, что приложение и results.csv:
    python scripts/build_site.py
"""

from __future__ import annotations

import ast
import re
import sys
import zipfile
from html import escape
from importlib.metadata import files as package_files
from pathlib import Path

import networkx

ROOT = Path(__file__).resolve().parent.parent
SITE = ROOT / "site"
sys.path[:0] = [str(ROOT), str(SITE / "python")]

import bridge  # noqa: E402

DATA = ROOT / "data"
SAMPLES = ("transactions.csv", "crypto_demo_synthetic.csv", "labelled_demo_synthetic.csv")
# Модули, которым нужны библиотеки приложения: в браузере их нет.
APP_ONLY = {"figures.py", "reporting.py", "llm.py"}
STAMP = (2026, 1, 1, 0, 0, 0)  # одинаковый архив при одинаковых исходниках
# Рисунок дела, которого пока нет в приложении: многие платят на один счёт, дальше деньги не идут.
GATHERING = ([(8, 6), (8, 19), (8, 33), (8, 46), (66, 26)], [(0, 4), (1, 4), (2, 4), (3, 4)])

# Из методологии приложения берутся разделы, верные и для сайта.
METHOD_SECTIONS = {
    "chains": "Как ищем цепочки посредников",
    "travel": "Собственный признак: невозможное перемещение",
    "learning": "Как очередь подстраивается под ваши решения",
}


def engine_files():
    """Пары: путь на диске и путь в архиве."""
    for path in sorted((ROOT / "trace_lite").glob("*.py")):
        if path.name not in APP_ONLY:
            yield path, f"trace_lite/{path.name}"
    for path in sorted((SITE / "python").glob("*.py")):
        yield path, path.name
    package = Path(networkx.__file__).parent
    for path in sorted(package.rglob("*.py")):
        inside = path.relative_to(package.parent)
        if "tests" not in inside.parts:
            yield path, inside.as_posix()
    # Лицензия BSD требует распространять её текст вместе с кодом.
    yield next(Path(f.locate()) for f in package_files("networkx")
               if f.name == "LICENSE.txt"), "networkx/LICENSE.txt"


def shared_files() -> dict[str, Path]:
    """Анимации, палитра и шрифт: на сайте те же файлы, что в приложении."""
    names = ("tape.js", "tape.css", "story.js", "story.css")
    return {"palette.css": ROOT / "ui" / "palette.css",
            "SourceSans3.woff2": ROOT / "static" / "SourceSans3.woff2",
            **{f"motion/{name}": ROOT / "ui" / "motion" / name for name in names}}


def html(markdown: str) -> str:
    """Простая разметка текстов методологии: абзацы, списки, **жирный**, `код`."""
    def inline(text: str) -> str:
        text = escape(" ".join(text.split()), quote=False)
        text = re.sub(r"\*\*(.+?)\*\*", r"<b>\1</b>", text)
        return re.sub(r"`(.+?)`", r"<code>\1</code>", text)

    blocks = []
    for block in re.split(r"\n\s*\n", markdown.strip()):
        items = re.split(r"^- ", block.strip(), flags=re.M)
        if items[0].strip():
            blocks.append(f"<p>{inline(items[0])}</p>")
        if items[1:]:
            blocks.append("<ul>" + "".join(f"<li>{inline(i)}</li>" for i in items[1:]) + "</ul>")
    return "".join(blocks)


def method_texts() -> dict[str, str]:
    """Тексты со страницы «Методология» приложения, чтобы не держать вторую копию."""
    source = (ROOT / "ui" / "methodology.py").read_text(encoding="utf-8")
    found: dict[str, str] = {}
    title = ""
    calls = [n for n in ast.walk(ast.parse(source)) if isinstance(n, ast.Call)
             and isinstance(n.func, ast.Attribute) and n.args
             and isinstance(n.args[0], ast.Constant)]
    for call in sorted(calls, key=lambda n: n.lineno):
        if call.func.attr == "subheader":
            title = call.args[0].value
        elif call.func.attr == "markdown":
            found.setdefault(title, call.args[0].value)
    return {key: html(found[name]) for key, name in METHOD_SECTIONS.items()}


def markdown_tables(text: str) -> list[list[list[str]]]:
    """Все таблицы отчёта без заголовков."""
    blocks = re.findall(r"(?:^\|.*\n?)+", text, flags=re.M)
    return [[[cell.strip() for cell in row.strip("|\n").split("|")]
             for row in block.strip().splitlines()[2:]] for block in blocks]


def checks() -> dict:
    """Цифры проверок берутся из отчётов."""
    benchmark = (ROOT / "docs" / "benchmark.md").read_text(encoding="utf-8")
    replay = (ROOT / "docs" / "replay.md").read_text(encoding="utf-8")
    recall, false_alarms, precision = re.findall(r"\*\*([\d.]+)%\*\*", benchmark)[:3]
    files, operations = re.search(r"Наборов: (\d+), операций: (\d+)", benchmark).groups()
    schemes, honest = markdown_tables(benchmark)[:2]
    timing, cases = markdown_tables(replay)[:2]
    early, total = re.search(r"\*\*(\d+) из (\d+)\*\* дел", replay).groups()
    return dict(recall=recall, false_alarms=false_alarms, precision=precision, files=int(files),
                operations=int(operations), schemes=schemes, honest=honest,
                timing=timing, cases=cases, early=int(early), total=int(total),
                dropped=re.findall(r"T\d+", re.search(r"^Сняты: (.+)$", replay, re.M)[1]))


def content() -> dict:
    """Постоянная часть сайта: рисунки схем, заставка, методология, цифры проверок."""
    from trace_lite.cases import KINDS
    from trace_lite.command import EXAMPLES, WORDS
    from trace_lite.notes import ETHICS
    from ui.methodology import LIMITATIONS
    from ui.motion import STORY
    from ui.widgets import SHAPES, scheme_svg

    SHAPES.setdefault("gathering", GATHERING)
    return dict(schemes={kind: scheme_svg(kind) for kind, _, _ in KINDS},
                kinds={kind: title for kind, title, _ in KINDS}, story=STORY,
                method=dict(method_texts(), limits=html(LIMITATIONS)), checks=checks(),
                ethics=ETHICS, words=WORDS, examples=EXAMPLES)


def demo_files() -> dict[str, str]:
    """Готовый анализ демо-файла: страница открывается сразу и не ждёт запуска Python."""
    from trace_lite.cases import build_cases

    files = {"demo.json": bridge.calculate((DATA / SAMPLES[0]).read_bytes())}
    analysis = bridge.opened.analysis
    numbers = [case.number for case in build_cases(analysis)]
    accounts = list(analysis.accounts["account"])
    details = {
        "case": {n: bridge.case_page(bridge.opened, n) for n in numbers},
        "alarm": {n: bridge.alarm(bridge.opened, n) for n in numbers},
        "answers": {a: bridge.answers(bridge.opened, a) for a in accounts},
        "advice": {a: bridge.advice(bridge.opened, a) for a in accounts},
        "rules": {"": bridge.rules(bridge.opened)},
        "forecast": {"": bridge.forecast(bridge.opened)},
        "arrival": {n: bridge.arrival(bridge.opened, n) for n in numbers},
        "crypto": {"sample": bridge.crypto(bridge.opened, (DATA / SAMPLES[1]).read_bytes())},
    }
    for kind, answers in details.items():
        files[f"demo/{kind}.json"] = bridge.to_json(answers)
    return files


def main() -> None:
    with zipfile.ZipFile(SITE / "engine.zip", "w", zipfile.ZIP_DEFLATED) as archive:
        for path, name in engine_files():
            archive.writestr(zipfile.ZipInfo(name, STAMP), path.read_bytes(),
                             zipfile.ZIP_DEFLATED)
    texts = {**demo_files(), "content.json": bridge.to_json(content())}
    for name, text in texts.items():
        (SITE / name).parent.mkdir(exist_ok=True)
        (SITE / name).write_bytes(text.encode())
    copies = {**shared_files(), **{name: DATA / name for name in SAMPLES}}
    for name, source in copies.items():
        (SITE / name).parent.mkdir(exist_ok=True)
        (SITE / name).write_bytes(source.read_bytes())
    print("site/ готов: engine.zip,", ", ".join([*texts, *copies]))


if __name__ == "__main__":
    main()

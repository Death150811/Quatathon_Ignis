"""Собирает docs/report.pdf (не длиннее 5 страниц).

Все числа считаются тем же кодом, что и в программе, или берутся из docs/benchmark.md и
docs/replay.md, которые тоже созданы скриптами. Состав команды лежит в docs/team.json.

Запуск:  python scripts/build_report.py
"""

from __future__ import annotations

import io
import json
import re
import sys
from dataclasses import dataclass
from itertools import zip_longest
from pathlib import Path
from xml.sax.saxutils import escape

import pandas as pd
from PIL import Image as Picture
from reportlab.graphics.shapes import Drawing, Line, PolyLine, String
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import mm
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import Image, KeepTogether, Paragraph, SimpleDocTemplate, Spacer, Table

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from trace_lite import Analysis, analyze, load_csv  # noqa: E402
from trace_lite.cases import KINDS, Case, build_cases  # noqa: E402
from trace_lite.cleared import cleared  # noqa: E402
from trace_lite.context import money, plural  # noqa: E402
from trace_lite.early import alarm_text, first_alarm  # noqa: E402
from trace_lite.forecast import Arrival, not_arrived, overview, still_there  # noqa: E402
from trace_lite.notes import ETHICS  # noqa: E402
from trace_lite.rules import MAX_SPEED_KMH, MIN_DISTANCE_KM, RULES  # noqa: E402
from trace_lite.scoring import HIGH, MEDIUM, noisy_or, round_score  # noqa: E402
from trace_lite.summary import file_facts  # noqa: E402
from trace_lite.tracing import trace_money  # noqa: E402

REPORTS = ROOT / "docs"
TARGET = REPORTS / "report.pdf"
TEAM = REPORTS / "team.json"
ARRIVALS = ROOT / "site" / "demo" / "arrival.json"  # считает scripts/build_site.py
MAX_PAGES = 5
LEFT, RIGHT, EDGE = 25 * mm, 15 * mm, 18 * mm
WIDTH = A4[0] - LEFT - RIGHT

# --- оформление: обычный отчёт, как по ГОСТ 7.32, только плотнее -----------------------

for name in ("Regular", "Bold", "Italic"):
    pdfmetrics.registerFont(TTFont(f"Serif-{name}", ROOT / "scripts" / "fonts"
                                   / f"LiberationSerif-{name}.ttf"))
pdfmetrics.registerFontFamily("Serif-Regular", normal="Serif-Regular", bold="Serif-Bold",
                              italic="Serif-Italic", boldItalic="Serif-Bold")

BODY = ParagraphStyle("body", fontName="Serif-Regular", fontSize=11, leading=13,
                      alignment=4, firstLineIndent=10 * mm, spaceAfter=2)
HEAD = ParagraphStyle("head", parent=BODY, fontName="Serif-Bold", fontSize=11.5, leading=14,
                      alignment=0, spaceBefore=8, spaceAfter=3, keepWithNext=1)
CENTER = ParagraphStyle("center", parent=BODY, alignment=1, firstLineIndent=0)
LEAD = ParagraphStyle("lead", parent=BODY, keepWithNext=1)
TITLE = ParagraphStyle("title", parent=CENTER, fontName="Serif-Bold", fontSize=15, leading=20)
FORMULA = ParagraphStyle("formula", parent=CENTER, fontName="Serif-Italic", spaceBefore=3,
                         spaceAfter=5)
CAPTION = ParagraphStyle("caption", parent=BODY, fontSize=10.5, firstLineIndent=0, alignment=0,
                         spaceBefore=5, spaceAfter=3, keepWithNext=1)
UNDER = ParagraphStyle("under", parent=CENTER, fontSize=10.5, spaceBefore=3, spaceAfter=6)
CELL = ParagraphStyle("cell", parent=BODY, fontSize=9.3, leading=10.4, firstLineIndent=0,
                      alignment=0, spaceAfter=0)
CELL_CENTER = ParagraphStyle("cell_center", parent=CELL, alignment=1)
CODE = ParagraphStyle("code", parent=CELL, fontName="Courier", leftIndent=10 * mm,
                      spaceBefore=1, spaceAfter=4, leading=12)
GLYPHS = set(pdfmetrics.getFont("Serif-Regular").face.charToGlyph)


def typeset(text: str) -> str:
    """Неразрывные пробелы в числах и после коротких слов. Знака тенге в шрифте нет, поэтому
    пишем словом. Других знаков, которых нет в шрифте, быть не должно."""
    text = text.replace("₸", "тенге")
    text = re.sub(r"(?<=\d) (?=\d{3}(?!\d)|тенге|мин|тыс|млн|км|ч\b)", "\u00a0", text)
    text = re.sub(r"(рисун\w+|таблиц\w|дел:|от|до|в) (?=\d)", "\\1\u00a0", text)
    text = re.sub(r"(?<![\w-])([А-Яа-яЁё]{1,2}) (?=[А-Яа-яЁё])", "\\1\u00a0", text)
    text = text.replace("(A > B > C > A)", "(A > B > C > A)".replace(" ", "\u00a0"))
    if missing := {c for c in text if ord(c) not in GLYPHS and c != "\n"}:
        raise ValueError(f"В шрифте нет знаков {missing}: {text[:60]}")
    return text


def p(text: str, style: ParagraphStyle = BODY) -> Paragraph:
    return Paragraph(text if style is CODE else typeset(text), style)


def items(rows: list[str]) -> list[Paragraph]:
    """Перечисление: 1) 2) 3)."""
    return [p(f"{n}) {row}") for n, row in enumerate(rows, 1)]


def table(title: str, head: list[str], rows: list[list], widths: list[float],
          center: tuple = ()) -> list:
    """Название сверху, рамки у всех ячеек."""
    data = [[p(name, CELL_CENTER) for name in head]]
    data += [[p(str(value), CELL_CENTER if c in center else CELL) for c, value in enumerate(row)]
             for row in rows]
    grid = Table(data, colWidths=[w * WIDTH / sum(widths) for w in widths], repeatRows=1, style=[
        ("GRID", (0, 0), (-1, -1), 0.5, colors.black), ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ("TOPPADDING", (0, 0), (-1, -1), 1), ("BOTTOMPADDING", (0, 0), (-1, -1), 2.4),
        ("LEFTPADDING", (0, 0), (-1, -1), 4), ("RIGHTPADDING", (0, 0), (-1, -1), 4)])
    return [p(title, CAPTION), grid, Spacer(1, 6)]


def shot(name: str, width: float) -> Image:
    """Снимок экрана; для печати хватает 1600 точек по ширине."""
    with Picture.open(REPORTS / "img" / name) as source:
        picture = source.convert("RGB")
    picture.thumbnail((1600, 1600))
    data = io.BytesIO()
    picture.save(data, "PNG", optimize=True)
    data.seek(0)
    return Image(data, width, width * picture.height / picture.width)


def survival_curve(risky: list, other: list, width: float, height: float) -> Drawing:
    """Доля крупных сумм, которые ещё лежат на счёте, в первые три часа после прихода."""
    drawing, limit = Drawing(width, height), 180
    left, right, low, high = 34, width - 8, 28, height - 6

    def place(minute: float, share: float) -> tuple[float, float]:
        return left + (right - left) * min(minute, limit) / limit, low + (high - low) * share

    def label(x: float, y: float, text: str, anchor: str = "middle") -> None:
        drawing.add(String(x, y, text, fontName="Serif-Regular", fontSize=9, textAnchor=anchor))

    drawing.add(PolyLine([left, high, left, low, right, low], strokeWidth=0.7))
    for share in (0, 0.5, 1):
        y = place(0, share)[1]
        drawing.add(Line(left - 3, y, left, y, strokeWidth=0.7))
        label(left - 5, y - 3, f"{share:.0%}", "end")
    for minute in range(0, limit + 1, 30):
        x = place(minute, 0)[0]
        drawing.add(Line(x, low - 3, x, low, strokeWidth=0.7))
        label(x, low - 13, str(minute))
    label((left + right) / 2, 3, "минут после поступления")
    for curve, dash in ((other, [4, 2]), (risky, None)):
        points, before = [], 1.0
        for minute, now in [s for s in curve if s[0] <= limit] + [(limit, None)]:
            points += [*place(minute, before), *place(minute, before if now is None else now)]
            before = before if now is None else now
        drawing.add(PolyLine(points, strokeWidth=1, strokeDashArray=dash))
    label(place(110, 0)[0], place(0, 0.9)[1] - 6, "обычные")
    label(place(110, 0)[0], place(0, 0.28)[1], "подозрительные")
    drawing.hAlign = "CENTER"
    return drawing


# --- данные -------------------------------------------------------------------------


@dataclass
class Facts:
    """Всё, что посчитано для отчёта."""

    raw: pd.DataFrame
    analysis: Analysis
    cases: list[Case]
    bench: dict[str, str]
    shares: dict[str, float]  # вид операций из benchmark.md -> доля 70+
    honest: list[str]  # какие из этих видов честные
    replay: dict[str, str]

    @property
    def table(self) -> pd.DataFrame:
        return self.analysis.transactions.set_index("transaction_id", drop=False)

    @property
    def high(self) -> int:
        return int((self.table["risk_score"] >= HIGH).sum())

    def fired(self, rule: str) -> list[str]:
        return [tid for tid, signals in self.analysis.signals.items()
                if any(s.rule == rule for s in signals)]


def comma(value: str) -> str:
    return value.replace(".", ",")


def read_benchmark() -> tuple[dict[str, str], dict[str, float], list[str]]:
    text = (REPORTS / "benchmark.md").read_text(encoding="utf-8")
    recall, alarms, precision = re.findall(r"\*\*([\d.]+%)\*\*", text)
    bench = {"sets": re.search(r"Наборов: (\d+)", text)[1],
             "operations": f"{int(re.search(r'операций: ([0-9]+)', text)[1]):,}".replace(",", " "),
             "recall": comma(recall), "alarms": comma(alarms), "precision": comma(precision)}
    schemes, honest = text.split("## Где система ошибается")
    rows = {part: {name: float(share) / 100 for name, share in
                   re.findall(r"^\| ([^|]+?) \| ([\d.]+)% \| \d+ \|$", part, re.M)}
            for part in (schemes, honest)}
    return bench, rows[schemes] | rows[honest], list(rows[honest])


def read_replay() -> dict[str, str]:
    text = (REPORTS / "replay.md").read_text(encoding="utf-8")
    total, at_once, later, withdrawn = re.findall(r"^\| [^|]+ \| (\d+) \|$", text, re.M)[:4]
    early, several = re.search(r"\*\*(\d+) из (\d+)\*\*", text).groups()
    return {"total": total, "at_once": at_once, "later": later, "withdrawn": withdrawn,
            "early": early, "several": several}


def read_learning() -> list[list[str]]:
    """Лишние дела до 80, 95 и 100% схем: по оценке, с решениями, с ошибочными решениями."""
    text = (REPORTS / "learning.md").read_text(encoding="utf-8")
    return re.findall(r"^\| [^|]+ \| (\d+,\d) \| (\d+,\d) \| (\d+,\d) \|$", text, re.M)


def collect() -> Facts:
    raw = load_csv(ROOT / "data" / "transactions.csv").df
    analysis = analyze(raw)
    bench, shares, honest = read_benchmark()
    return Facts(raw, analysis, build_cases(analysis), bench, shares, honest, read_replay())


def read_team() -> dict:
    return json.loads(TEAM.read_text(encoding="utf-8"))


# --- разделы ------------------------------------------------------------------------


def opening(f: Facts) -> list:
    facts, own = file_facts(f.analysis), sum(r.own for r in RULES.values())
    team = read_team()
    millions = f"{facts['total'] / 1e6:.1f}".replace(".", ",")
    return [
        p("TRACE Lite: поиск подозрительных транзакций", TITLE),
        p("Отчёт по кейсу 2, QUATATHON 2026", CENTER),
        p(f"Команда {team['name']}: " + ", ".join(m["name"] for m in team["members"]), CENTER),
        p("1 Задача", HEAD),
        p("Деньги с украденной карты проходят через цепочку подставных счетов. Каждый перевод "
          "отдельно выглядит обычным, подозрительной его делает картина целиком: время, суммы, "
          "новые получатели, связи между счетами. Аналитику банка нужно увидеть эту картину и "
          "понять, с чего начать."),
        p("2 Решение", HEAD),
        p("Программа читает CSV с переводами, ставит каждой операции и каждому счёту оценку риска "
          "от 0 до 100, объясняет её словами и собирает связанные операции в дела. По делу видно, "
          "кто кому переслал деньги, сколько и как быстро, что проверить и чем это может "
          "объясняться честно (рисунок 1). Решение принимает человек."),
        p(f"В файле организаторов {facts['operations']} операций между {facts['accounts']} счетами "
          f"на {millions} млн ₸. Высокую оценку получила {f.high} операция, из них собрано "
          f"{len(f.cases)} дел. Разметки в файле нет, поэтому это только статистические "
          "отклонения, которые стоит проверить."),
        Spacer(1, 4), shot("case.png", WIDTH * 0.8),
        p("Рисунок 1. Дело 1 на сайте: граф, лента денег, причины и совет, что проверить", UNDER),
        *table("Таблица 1. Что требовалось и где это сделано",
               ["Требование", "Как сделано", "Файлы"], [
                   ["Загрузка CSV", "проверка колонок, дат и сумм, список строк с ошибками, сводки "
                    "по каналам, городам, часам и возрасту счёта", "loader.py, summary.py"],
                   ["Поиск аномалий", f"{len(RULES)} признаков, из них {own} собственных",
                    "rules.py, chains.py"],
                   ["Оценка с объяснением", "от 0 до 100, уровень и до трёх причин у операций и "
                    "счетов", "scoring.py, accounts.py"],
                   ["Граф связей", "соседи счёта на 1-2 шага, цепочки, круги, группы",
                    "network.py"],
                   ["results.csv", "оценки всех операций, такие же, как на экране",
                    "generate_results.py"],
                   ["Дополнительно", "прогноз времени на звонок, помощник без интернета, "
                    "крипто-кошельки, отчёт по счёту в PDF и CSV, точность по разметке",
                    "forecast.py, command.py, crypto.py, quality.py"],
               ], [32, 96, 47]),
    ]


def scoring(f: Facts) -> list:
    rows = []
    travel = sorted(f.fired("impossible_travel"), key=lambda t: f.table.loc[t, "risk_score"])
    for tid in (f.cases[0].tids[0], travel[1], travel[0]):
        signals = sorted(f.analysis.signals[tid], key=lambda s: -s.contribution)
        parts = [f"{RULES[s.rule].title.lower()} {comma(f'{s.contribution:.2f}')}" for s in signals]
        more = f" и ещё {len(parts) - 3}" if len(parts) > 3 else ""
        rows.append([tid, "; ".join(parts[:3]) + more, f.table.loc[tid, "risk_score"]])
    return [
        p("3 Как считается оценка", HEAD),
        p("Каждый сработавший признак даёт вклад: вес, умноженный на силу от 0 до 1. Вклад "
          "закрывает часть пути, оставшегося до 100, поэтому два признака по 0,5 дают 75:", LEAD),
        p("оценка = 100 * (1 - (1 - вклад 1) * (1 - вклад 2) * ...)", FORMULA),
        p(f"До {MEDIUM - 1} риск низкий, от {MEDIUM} до {HIGH - 1} средний, от {HIGH} высокий. "
          "Случайности в расчёте нет. Город и возраст счёта сами по себе высокий риск не дают: у "
          f"{rows[2][0]} сработал только город, и оценка остановлена на {HIGH - 1}."),
        *table("Таблица 2. Примеры расчёта", ["Операция", "Вклады признаков", "Оценка"], rows,
               [20, 135, 20], center=(0, 2)),
        *table("Таблица 3. Признаки", ["Признак", "Что ищет", "Вес", f"Всего / {HIGH}+"], [
            [r.title + ("\u00a0*" if r.own else ""), r.description.rstrip("."),
             comma(f"{r.weight:.2f}"),
             f"{len(hits)} / {sum(f.table.loc[t, 'risk_score'] >= HIGH for t in hits)}"]
            for r in RULES.values() for hits in [f.fired(r.id)]],
            [47, 94, 11, 23], center=(2, 3)),
        p(f"Звёздочкой отмечены признаки, которые придумала команда. Последний столбец: на "
          f"скольких операциях признак сработал и сколько из них получили {HIGH} и больше. Веса "
          "подобраны вручную по смыслу, точные пороги записаны в docs/methodology.md."),
    ]


def own_rules(f: Facts) -> list:
    rows, amounts = [], f.table.loc[f.fired("impossible_travel"), "amount"]
    for tid in f.fired("impossible_travel"):
        row, signals = f.table.loc[tid], f.analysis.signals[tid]
        signal = next(s for s in signals if s.rule == "impossible_travel")
        without = round_score(noisy_or(s.contribution for s in signals if s is not signal))
        text = escape(signal.text.split(":")[0].removeprefix("операция в городе "))
        rows.append([tid, money(row["amount"]), text, without, row["risk_score"]])
    return [
        p("4 Собственный признак: невозможное перемещение", HEAD),
        p(f"Два платежа с одного счёта сделаны в городах не ближе {MIN_DISTANCE_KM} км, и чтобы "
          f"успеть, нужно двигаться быстрее {MAX_SPEED_KMH} км/ч. Один человек так не может, "
          "поэтому стоит проверить, не скопирована ли карта. Правила о суммах такое пропускают: "
          f"платежи здесь небольшие, от {money(amounts.min())} до {money(amounts.max())}."),
        *table("Таблица 4. Операции, которые нашёл признак",
               ["Операция", "Сумма", "Что заметила программа", "Без него", "Оценка"], rows,
               [18, 24, 103, 15, 15], center=(0, 1, 3, 4)),
        p("Ещё два своих признака. Круговой перевод: деньги прошли через других людей и вернулись "
          "отправителю. Раздробили и собрали: сумму разделили между счетами, а они переслали её на "
          "один. Оба учитывают порядок переводов, паузы и суммы."),
    ]


def forecast(f: Facts) -> list:
    data = overview(f.analysis)
    risky, other = data["curves"]["high"], data["curves"]["other"]
    found = [Arrival(**a) for rows in json.loads(ARRIVALS.read_text(encoding="utf-8")).values()
             for a in rows]
    total, share = sum(a.amount for a in found), 1 - still_there(risky["steps"], 30)
    before, after = (row[1] for row in read_learning()[:2])
    return [
        p("5 Прогноз и очередь дел", HEAD),
        p(f"За 30 минут со счёта уходит {share:.0%} крупных подозрительных сумм, а обычные "
          "остаются (рисунок 2). Если позвонить через 30 минут после первого сигнала, до "
          f"последнего счёта ещё не дошли бы {money(not_arrived(found, 30)[0])} из {money(total)}. "
          "Срок следующего перевода предсказан для каждого дела так, будто его в файле нет: попали "
          f"{data['hits']} из {data['stops']}, по расчёту должно быть 8 из 10. Случаев мало, "
          "остатков на счетах в файле нет, поэтому прогноз только помогает выбрать, кому звонить "
          "раньше."),
        KeepTogether([
            survival_curve(risky["steps"], other["steps"], WIDTH * 0.62, 104),
            p("Рисунок 2. Доля крупных сумм, которые ещё лежат на счёте", UNDER)]),
        p("Очередь дел подстраивается под решения аналитика. Он отмечает в деле «Подтвердилось» "
          "или «Обычный перевод», и похожие дела поднимаются или опускаются. Рядом написано, "
          "на какое дело они похожи и чем. Город, канал и возраст счёта в сравнение не входят, "
          "оценки не меняются. На 20 синтетических файлах, чтобы найти 95% схем, "
          f"в среднем открывали {after} лишнего дела вместо {before}. Всё считается на "
          "компьютере аналитика."),
    ]


WHY = {
    "split_merge": "так могут скрывать, откуда пришли деньги",
    "cycle": "так могут изображать оборот; бывает и взаимный долг",
    "collector": "много людей платят одному, деньги сразу выводят",
    "chain": "почти вся сумма тут же уходит дальше",
    "series": "возможно, в счёт вошёл посторонний",
    "gathering": "много людей платят одному за сутки",
    "threshold": "повторы похожи на обход контроля",
    "travel": "возможно, скопирована карта",
    "single": "слабый сигнал: бывает и честная покупка",
}


def ranges(numbers: list[int]) -> str:
    """[1, 2, 3, 7] -> «1-3, 7»."""
    groups: list[list[int]] = []
    for number in sorted(numbers):
        if groups and number == groups[-1][-1] + 1:
            groups[-1].append(number)
        else:
            groups.append([number])
    return ", ".join(f"{g[0]}-{g[-1]}" if len(g) > 2 else ", ".join(map(str, g)) for g in groups)


def findings(f: Facts) -> list:
    case, rows = f.cases[0], []
    for kind, title, _ in KINDS:
        found = [c for c in f.cases if c.kind == kind]
        if found:
            rows.append([title, ranges([c.number for c in found]),
                         sum(len(c.tids) for c in found), money(sum(c.amount for c in found)),
                         WHY[kind]])
    alarm, trace = first_alarm(f.raw, case.tids), trace_money(f.analysis, case.tids)
    holder, amount = next(iter(trace.holders.items()))
    return [
        p("6 Что нашли в файле организаторов", HEAD),
        p(f"Оценку {HIGH} и выше {plural(f.high, 'получила', 'получили', 'получили')} {f.high} "
          f"{plural(f.high, 'операция', 'операции', 'операций')}. Связанные между собой собраны в "
          f"дела, всего дел: {len(f.cases)}. Это повод проверить, нарушения оценка не доказывает."),
        *table("Таблица 5. Дела по видам схем",
               ["Схема", "Номера дел", "Операций", "Сумма", "Почему стоит проверить"], rows,
               [43, 24, 18, 28, 62], center=(1, 2, 3)),
        p(f"Дело 1. {case.summary}. Причины: " + "; ".join(escape(w) for w in case.why) + ". "
          + alarm_text(alarm, case) + f" К {trace.until:%d.%m %H:%M} больше всего, по оценке, на "
          f"счёте {holder}: {money(amount)} ({amount / trace.start:.0%}). Возможное обычное "
          f"объяснение: {case.innocent}."),
        *chain_example(f),
    ]


def chain_example(f: Facts) -> list:
    """Полная цепочка посредников: самая длинная из найденных."""
    chain = max((c for c in f.analysis.chains if c.hops >= 3), key=lambda c: (c.hops, c.amount))
    rows, before = [], None
    for t in chain.txs:
        wait = f"{int((t.time - before.time).total_seconds() // 60)} мин" if before else ""
        share = f"{t.amount / before.amount:.0%}" if before else ""
        rows.append([t.tid, f"{t.time:%d.%m %H:%M}", t.sender, t.receiver, money(t.amount), wait,
                     share, f.table.loc[t.tid, "risk_score"]])
        before = t
    minutes, count = int(chain.duration.total_seconds() // 60), len(chain.accounts)
    return table(
        f"Таблица 6. Цепочка посредников: {money(chain.amount)} через {count} "
        f"{plural(count, 'счёт', 'счёта', 'счетов')} за {minutes} мин",
        ["Операция", "Время", "Отправитель", "Получатель", "Сумма", "Деньги ждали", "Переслано",
         "Оценка"], rows, [20, 24, 23, 23, 27, 21, 20, 17], center=tuple(range(8)))


def checks(f: Facts) -> list:
    schemes = {k: v for k, v in f.shares.items() if k not in f.honest}
    weak = sorted(((k, v) for k, v in schemes.items() if v < 0.8), key=lambda x: x[1])
    alarms = sorted(((k, f.shares[k]) for k in f.honest), key=lambda x: -x[1])[:len(weak)]
    good, b, r = sum(v >= 0.9 for v in schemes.values()), f.bench, f.replay
    early = f"Во всех {r['several']} делах" if r["early"] == r["several"] else \
        f"В {r['early']} из {r['several']} дел"
    rows = [[a[0], f"{a[1]:.0%}", *((h[0], comma(f"{h[1]:.1%}")) if h else ("", ""))]
            for a, h in zip_longest(weak, alarms)]
    calm = "; ".join(f"{c.title.lower()} ({c.found})" for c in cleared(f.analysis))
    return [
        p("7 Как мы это проверяли", HEAD),
        p("Точность на файле организаторов неизвестна: разметки в нём нет. Поэтому скрипт создал "
          f"{b['sets']} синтетических файлов ({b['operations']} операций) с обычной жизнью и "
          f"подложенными схемами. Программа нашла {b['recall']} операций из схем, ложную тревогу "
          f"получили {b['alarms']} честных операций, а среди всех отмеченных схемами были "
          f"{b['precision']}. Схемы придумали мы сами, поэтому на настоящих данных результат будет "
          f"хуже. {good} из {len(schemes)} видов схем найдены на 90% и больше, слабые места "
          "показаны в таблице 7."),
        *table("Таблица 7. Слабые места на синтетических файлах",
               ["Что находит плохо", "Найдено", "Честные операции", "Ложных тревог"], rows,
               [62, 17, 72, 24], center=(1, 3)),
        p("Файл организаторов мы ещё и проиграли заново: на каждом шаге программа видела только "
          f"прошлое. Из {r['total']} операций высокого риска {r['at_once']} отмечены сразу, "
          f"{r['later']} позже, когда схема стала видна, ещё {r['withdrawn']} тревог потом "
          f"снялись. {early} с несколькими переводами сигнал появился раньше последнего перевода."),
        p(f"Обычные ситуации программа узнаёт и не отмечает: {calm}. Автоматические тесты сверяют "
          "results.csv, приложение, сайт и числа в документах."),
    ]


def limits(f: Facts) -> list:
    single = [c.tids[0] for c in f.cases if c.kind == "single"]
    return [
        p("8 Где система может ошибаться", HEAD),
        *items([
            "Крупная честная покупка. Машина у частного лица или возврат долга похожи на "
            f"подозрительный всплеск. Такими могут быть {', '.join(single)}.",
            "Расчёты между близкими. Соседи поровну скинулись на аренду, родственник сразу "
            "переслал деньги. Оценка в таких случаях часто завышена.",
            "Пропуски. Сбор всего от трёх человек, очень медленные цепочки, мелкие случайные "
            "суммы.",
            "Данные. Виден только загруженный файл: назначения платежа, родственных связей, "
            "остатков и прошлой истории в нём нет, город бывает указан неточно.",
        ]),
        p("9 Этика", HEAD),
        p(ETHICS),
        p("Кнопок «заблокировать» и «виновен» нет, есть «отметить для проверки». У каждой оценки "
          "есть причины, у каждого дела возможное обычное объяснение. Если клиент похож на "
          "пострадавшего, программа советует сначала связаться с ним. Все данные вымышленные, файл "
          "остаётся на компьютере пользователя."),
        p("10 Две версии и запуск", HEAD),
        p("Сайт и приложение считают одним кодом, оценки совпадают с results.csv. Нужен Python "
          "3.10 или новее. Подробно для Windows, macOS и Linux написано в README.md."),
        p("Сайт открыт по адресу https://death150811.github.io/Quatathon_Ignis/, код лежит в "
          "https://github.com/Death150811/Quatathon_Ignis. Чтобы запустить сайт у себя, библиотеки "
          "не нужны, после команды откройте http://localhost:8765:"),
        p("python -m http.server 8765 --directory site", CODE),
        p("Приложение:"),
        p("python -m pip install -r requirements.txt<br/>python -m streamlit run app.py", CODE),
    ]


def components() -> list:
    model = comma(f"{RULES['ml_anomaly'].weight:.2f}")
    team = read_team()
    return [
        p("11 Внешние компоненты и ИИ", HEAD),
        p("ИИ-ассистент при разработке: Claude Code (Anthropic), с его помощью сделаны код, "
          "тесты, тексты (и этот отчёт), слайды и запись экрана для видео. ИИ в самой "
          "программе: Isolation Forest с весом "
          f"{model} и очередь дел, которая учится на решениях аналитика, код написан в проекте. "
          "Черновик справки от Claude API можно включить в "
          "приложении. По кнопке уходят посчитанные признаки и номера операций, без сумм, номеров "
          "счетов и городов."),
        p("Библиотеки: pandas, NumPy, SciPy, NetworkX, ReportLab (BSD), Streamlit (Apache-2.0), "
          "Plotly (MIT), Anthropic SDK (Apache-2.0, по желанию). На сайте: Pyodide (MPL-2.0), "
          "python-dateutil (BSD, Apache-2.0), pytz, six, jsPDF (MIT). Тесты: pytest (MIT), pypdf "
          "(BSD). Шрифты: Source Sans 3 и Liberation Serif (OFL 1.1), DejaVu Sans (Bitstream "
          "Vera). Цвета Salt Design System (J.P. Morgan) и значки Adobe Spectrum (Apache-2.0), "
          "с этими компаниями проект не связан."),
        p("12 Команда и роли", HEAD),
        *table(f"Таблица 8. Команда {team['name']}", ["Участник", "Роль"],
               [[escape(m["name"]), escape(m["role"])] for m in team["members"]], [50, 125]),
    ]


def page_number(canvas, document) -> None:
    canvas.setFont("Serif-Regular", 11)
    canvas.drawCentredString(LEFT + WIDTH / 2, 9 * mm, str(document.page))


def main() -> int:
    facts = collect()
    document = SimpleDocTemplate(
        str(TARGET), pagesize=A4, leftMargin=LEFT - 6, rightMargin=RIGHT - 6, topMargin=EDGE - 6,
        bottomMargin=EDGE - 6, title="TRACE Lite: отчёт по кейсу 2", author="Команда Ignis",
        lang="ru")
    document.build([*opening(facts), *scoring(facts), *own_rules(facts), *forecast(facts),
                    *findings(facts), *checks(facts), *limits(facts), *components()],
                   onFirstPage=page_number, onLaterPages=page_number)
    print(f"Сохранено: {TARGET}, страниц: {document.page}")
    if document.page > MAX_PAGES:
        print(f"ОШИБКА: страниц больше {MAX_PAGES}.")
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

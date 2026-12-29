"""Собирает reports/QUATATHON_REPORT.pdf (не длиннее 5 страниц).

Все числа считаются тем же движком, что и в интерфейсе, или берутся из reports/benchmark.md и
reports/replay.md, которые тоже созданы скриптами. Имена и роли команды лежат в reports/team.json:
    [{"name": "Имя Фамилия", "role": "что сделал(а) в проекте"}]

Запуск:  python scripts/build_report.py
"""

from __future__ import annotations

import io
import json
import re
import sys
from dataclasses import dataclass
from pathlib import Path
from xml.sax.saxutils import escape

import pandas as pd
from PIL import Image as Picture
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import mm
from reportlab.pdfbase import pdfmetrics
from reportlab.platypus import (Flowable, Image, KeepTogether, PageBreak, Paragraph,
                                SimpleDocTemplate, Spacer, Table, TableStyle)

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT), str(ROOT / "scripts")]

from report_figures import (BLUE, INK, LINE, MUTED, RISK, SHADE, logo, money_tape,  # noqa: E402
                            score_bars, share_bars, steps, survival_curve)
from trace_lite import Analysis, analyze, load_csv  # noqa: E402
from trace_lite.cases import KINDS, Case, build_cases  # noqa: E402
from trace_lite.cleared import cleared  # noqa: E402
from trace_lite.context import money, plural  # noqa: E402
from trace_lite.early import Alarm, alarm_text, first_alarm  # noqa: E402
from trace_lite.forecast import Arrival, not_arrived, overview, still_there  # noqa: E402
from trace_lite.notes import ETHICS  # noqa: E402
from trace_lite.reporting import register_fonts  # noqa: E402
from trace_lite.rules import MAX_SPEED_KMH, MIN_DISTANCE_KM, RULES  # noqa: E402
from trace_lite.scoring import HIGH, MEDIUM, noisy_or, round_score  # noqa: E402
from trace_lite.summary import file_facts  # noqa: E402
from trace_lite.tape import tape_data  # noqa: E402
from trace_lite.tracing import trace_money  # noqa: E402

REPORTS = ROOT / "reports"
TARGET = REPORTS / "QUATATHON_REPORT.pdf"
TEAM = REPORTS / "team.json"
ARRIVALS = ROOT / "site" / "demo" / "arrival.json"  # считает scripts/build_site.py
NO_TEAM = "Состав и роли команды: заполнить перед сдачей"
MARGIN = 16 * mm
WIDTH = A4[0] - 2 * MARGIN
MAX_PAGES = 5

# --- оформление ---------------------------------------------------------------------

register_fonts()
BODY = ParagraphStyle("body", fontName="SourceSans", fontSize=9.2, leading=12.8, spaceAfter=4,
                      textColor=INK)
LEAD = ParagraphStyle("lead", parent=BODY, fontSize=11.5, leading=15.5, spaceAfter=0)
SMALL = ParagraphStyle("small", parent=BODY, fontSize=7.9, leading=10.4, textColor=MUTED,
                       spaceBefore=3)
CELL = ParagraphStyle("cell", parent=BODY, fontSize=8, leading=10.2, spaceAfter=0)
TIGHT = ParagraphStyle("tight", parent=CELL, fontSize=7.6, leading=9.8)
TITLE = ParagraphStyle("title", parent=BODY, fontName="SourceSans-Bold", fontSize=23, leading=27,
                       spaceAfter=0)
H1 = ParagraphStyle("h1", parent=BODY, fontName="SourceSans-Bold", fontSize=15, leading=19,
                    textColor=BLUE, spaceAfter=5)
H2 = ParagraphStyle("h2", parent=BODY, fontName="SourceSans-Bold", fontSize=10.6, leading=14,
                    spaceBefore=7, spaceAfter=3)
BULLET = ParagraphStyle("bullet", parent=BODY, leftIndent=10, spaceAfter=2.2)
CODE = ParagraphStyle("code", parent=CELL, fontName="Courier", fontSize=7.7, leading=10.4)
BIG = ParagraphStyle("big", parent=BODY, fontName="SourceSans-Bold", fontSize=17, leading=21,
                     spaceAfter=0)
GLYPHS = set(pdfmetrics.getFont("SourceSans").face.charToGlyph)


def typeset(text: str) -> str:
    """Неразрывные пробелы в числах и после коротких слов; знаков, которых нет в шрифте, быть
    не должно: вместо них в PDF вышли бы пустые квадраты."""
    text = re.sub(r"(?<=\d) (?=\d{3}(?!\d)|[₸%]|мин|тыс|млн|км|ч\b)|(?<=млн) (?=₸)", "\u00a0", text)
    text = re.sub(r"(?<![\w-])([А-Яа-яЁё]{1,2}) (?=\S)", "\\1\u00a0", text)
    text = text.replace(" — ", "\u00a0— ")
    if missing := {c for c in text if ord(c) not in GLYPHS and c != "\n"}:
        raise ValueError(f"В шрифте нет знаков {missing}: {text[:60]}")
    return text


def p(text: str, style: ParagraphStyle = BODY) -> Paragraph:
    return Paragraph(text if style is CODE else typeset(text), style)


def operations(count: int) -> str:
    return plural(count, "операция", "операции", "операций")


def bullets(items: list[str]) -> list[Paragraph]:
    return [Paragraph(typeset(item), BULLET, bulletText="•") for item in items]


def grid(head: list[str], rows: list[list], widths: list[float], numbers: tuple = (),
         pad: float = 2, style: ParagraphStyle = CELL) -> Table:
    """Таблица без вертикальных линий; numbers — столбцы, выровненные вправо."""
    right = ParagraphStyle("right", parent=style, alignment=2)

    def cell(value, column: int, bold: bool) -> Paragraph:
        if isinstance(value, Flowable):
            return value
        value = f"<b>{value}</b>" if bold else str(value)
        return p(value, right if column in numbers else style)

    data = [[cell(v, c, True) for c, v in enumerate(head)]] if head else []
    data += [[cell(v, c, False) for c, v in enumerate(row)] for row in rows]
    table = Table(data, colWidths=[w * WIDTH / sum(widths) for w in widths],
                  repeatRows=1 if head else 0)
    look = [("LINEBELOW", (0, 0), (-1, -1), 0.5, LINE), ("VALIGN", (0, 0), (-1, -1), "TOP"),
             ("TOPPADDING", (0, 0), (-1, -1), pad), ("BOTTOMPADDING", (0, 0), (-1, -1), pad + 1),
             ("LEFTPADDING", (0, 0), (-1, -1), 4), ("RIGHTPADDING", (0, 0), (-1, -1), 4)]
    if head:
        look += [("BACKGROUND", (0, 0), (-1, 0), SHADE), ("LINEBELOW", (0, 0), (-1, 0), 0.8, BLUE)]
    table.setStyle(TableStyle(look))
    return table


def tiles(items: list[tuple[str, str]], shares: tuple = ()) -> Table:
    """Главные цифры в ряд: крупное число и подпись."""
    table = Table([[[p(value, BIG), p(name, SMALL)] for value, name in items]],
                  colWidths=[WIDTH * share / sum(shares or [1] * len(items))
                             for share in shares or [1] * len(items)])
    table.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, -1), SHADE), ("LINEABOVE", (0, 0), (-1, 0), 1.6, BLUE),
        ("INNERGRID", (0, 0), (-1, -1), 4, colors.white),
        ("LEFTPADDING", (0, 0), (-1, -1), 9), ("RIGHTPADDING", (0, 0), (-1, -1), 6),
        ("TOPPADDING", (0, 0), (-1, -1), 5), ("BOTTOMPADDING", (0, 0), (-1, -1), 2),
        ("VALIGN", (0, 0), (-1, -1), "TOP")]))
    return table


def boxed(content: list, color, width: float = WIDTH) -> Table:
    table = Table([[content]], colWidths=[width])
    table.setStyle(TableStyle([
        ("BOX", (0, 0), (-1, -1), 1, color), ("LEFTPADDING", (0, 0), (-1, -1), 9),
        ("RIGHTPADDING", (0, 0), (-1, -1), 9), ("TOPPADDING", (0, 0), (-1, -1), 6),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 4)]))
    return table


def side_by_side(left: list, right: list, share: float = 0.5, gap: float = 12) -> Table:
    first = (WIDTH - gap) * share
    table = Table([[left, "", right]], colWidths=[first, gap, WIDTH - gap - first])
    table.setStyle(TableStyle([("VALIGN", (0, 0), (-1, -1), "TOP"),
                               *((f"{side}PADDING", (0, 0), (-1, -1), 0)
                                 for side in ("LEFT", "RIGHT", "TOP", "BOTTOM"))]))
    return table


def shot(name: str, width: float) -> Table:
    """Снимок экрана в тонкой рамке; для печати хватает 1400 точек по ширине."""
    with Picture.open(REPORTS / "screenshots" / name) as source:
        picture = source.convert("RGB")
    picture.thumbnail((1400, 1400))
    data = io.BytesIO()
    picture.save(data, "PNG", optimize=True)
    data.seek(0)
    frame = Table([[Image(data, width, width * picture.height / picture.width)]],
                  colWidths=[width])
    frame.setStyle(TableStyle([("BOX", (0, 0), (-1, -1), 0.8, LINE),
                               *((f"{side}PADDING", (0, 0), (-1, -1), 0)
                                 for side in ("LEFT", "RIGHT", "TOP", "BOTTOM"))]))
    return frame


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


def collect() -> Facts:
    raw = load_csv(ROOT / "data" / "transactions.csv").df
    analysis = analyze(raw)
    bench, shares, honest = read_benchmark()
    return Facts(raw, analysis, build_cases(analysis), bench, shares, honest, read_replay())


def read_team() -> list[dict]:
    if not TEAM.is_file():
        return []
    return [m for m in json.loads(TEAM.read_text(encoding="utf-8")) if m.get("name")]


# --- страницы -----------------------------------------------------------------------


def page_summary(f: Facts) -> list:
    facts, own = file_facts(f.analysis), sum(r.own for r in RULES.values())
    head = Table([[logo(34), p("TRACE Lite", TITLE),
                   p("QUATATHON 2026, кейс 2", ParagraphStyle("r", parent=SMALL, alignment=2))]],
                 colWidths=[42, WIDTH - 42 - 150, 150])
    head.setStyle(TableStyle([("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
                              ("LEFTPADDING", (0, 0), (-1, -1), 0),
                              ("RIGHTPADDING", (0, 0), (-1, -1), 0)]))
    half = (WIDTH - 12) / 2
    return [
        head,
        p("Помощник банковского аналитика: какие переводы проверить первыми и почему.", LEAD),
        p("Задача", H2),
        p("Деньги с украденной карты проходят через цепочку подставных счетов. Каждый перевод "
          "отдельно выглядит обычным, подозрительной его делает картина целиком: время, суммы, "
          "новые получатели, связи между счетами. Аналитику нужно увидеть эту картину и понять, с "
          "чего начать."),
        p("Решение", H2),
        p("Программа читает CSV с переводами, ставит каждой операции и каждому счёту оценку риска "
          "от 0 до 100, объясняет её словами и собирает связанные операции в дела. Аналитик видит "
          "схему целиком: кто, сколько, за какое время, что проверить и чем это может "
          "объясняться честно. Решение принимает человек."),
        Spacer(1, 3),
        steps([("CSV", "файл переводов"), ("Проверка", "колонки и строки"),
               (f"{len(RULES)} признаков", f"из них {own} своих"), ("Оценка", "0–100 и причины"),
               ("Дела и граф", "схема целиком"), ("Решение", "за человеком")], WIDTH),
        p("Что получилось на файле организаторов", H2),
        tiles([(f"{facts['operations']}", "операций"), (f"{facts['accounts']}", "счетов"),
               (f"{facts['total'] / 1e6:.1f} млн ₸".replace(".", ","), "сумма переводов"),
               (f"{f.high}", operations(f.high) + f" с оценкой {HIGH} и выше"),
               (f"{len(f.cases)}", "дел для проверки")], (1, 1, 1.5, 1.35, 1)),
        Spacer(1, 5),
        p("Это очередь на проверку, а не число нарушителей: разметки в файле нет, и найденное — "
          "статистические отклонения.", SMALL),
        grid(["что требовалось", "как сделано", "где в коде"], [
            ["Загрузка CSV", "проверка колонок, дат и сумм; строки с ошибками перечислены с "
             "причиной; сводки по каналам, городам, часам и возрасту счёта",
             "loader.py, summary.py"],
            ["Поиск аномалий", f"{len(RULES)} признаков, {own} собственных, список по убыванию "
             "риска", "rules.py, chains.py"],
            ["Оценка с объяснением", "0–100, уровень и до трёх причин у каждой операции и каждого "
             "счёта", "scoring.py, accounts.py"],
            ["Граф связей", "соседи счёта на 1–2 шага, цепочки и круги по шагам, группы",
             "network.py"],
            ["Своё сверх задания", "прогноз, сколько времени осталось на звонок; помощник, который "
             "отвечает на вопросы обычными словами без интернета", "forecast.py, command.py"],
            ["results.csv", "оценки всех операций, те же, что на экране", "generate_results.py"],
            ["Бонусы", "ответы на вопросы о счёте и черновик от Claude, связи с крипто-кошельками, "
             "сообщества, отчёт по счёту в PDF и CSV, проверка точности по разметке",
             "assistant.py, crypto.py, quality.py"],
        ], [31, 105, 42], pad=3.4),
        p("Работа аналитика", H2),
        p("Загрузить CSV и открыть первое дело. Прочитать причины, посмотреть ленту денег: кто "
          "переслал, сколько и как быстро. Отметить счёт для проверки, скачать справку с номерами "
          "операций. Рядом написано, чем это может объясняться честно."),
        Spacer(1, 5),
        side_by_side([shot("site_case.png", half), Spacer(1, 2),
                      p("Сайт: рабочий стол дела с лентой денег.", SMALL)],
                     [shot("site_forecast.png", half), Spacer(1, 2),
                      p("Прогноз: что успеет звонок после первого сигнала.", SMALL)]),
        PageBreak(),
    ]


def in_reason_order(signals: list, reasons: list[str]) -> list[tuple[str, float]]:
    """Порядок как на экране: сначала признаки, названные в причинах."""
    place = {text: i for i, text in enumerate(reasons)}
    ordered = sorted(signals, key=lambda s: (place.get(s.text, len(place)), -s.contribution))
    return [(RULES[s.rule].title, s.contribution) for s in ordered]


def example_bars(f: Facts) -> list[tuple[str, int, list[tuple[str, float]]]]:
    """Три примера сложения: целая схема, свой признак с подтверждением и он же без него."""
    travel = sorted(f.fired("impossible_travel"), key=lambda t: f.table.loc[t, "risk_score"])
    return [(tid, int(f.table.loc[tid, "risk_score"]),
             in_reason_order(f.analysis.signals[tid], f.table.loc[tid, "reasons"]))
            for tid in (f.cases[0].tids[0], travel[1], travel[0])]


def travel_table(f: Facts) -> Table:
    rows = []
    for tid in f.fired("impossible_travel"):
        row, signals = f.table.loc[tid], f.analysis.signals[tid]
        signal = next(s for s in signals if s.rule == "impossible_travel")
        without = round_score(noisy_or(s.contribution for s in signals if s is not signal))
        text = escape(signal.text.split(":")[0].removeprefix("операция в городе "))
        rows.append([tid, money(row["amount"]), text, without,
                     row["risk_score"]])
    return grid(["операция", "сумма", "что заметила система", "без него", "оценка"], rows,
                [18, 19, 109, 17, 15], numbers=(3, 4), pad=1.1)


def forecast_block(f: Facts) -> list:
    """Сколько времени у аналитика: кривая и проверка прогноза."""
    data = overview(f.analysis)
    risky, other = data["curves"]["high"], data["curves"]["other"]
    found = [Arrival(**a) for rows in json.loads(ARRIVALS.read_text(encoding="utf-8")).values()
             for a in rows]
    total, share = sum(a.amount for a in found), 1 - still_there(risky["steps"], 30)
    return [
        p("Прогноз: сколько времени на звонок", H2),
        side_by_side([
            survival_curve(risky["steps"], other["steps"], WIDTH * 0.36, 68),
        ], [
            p(f"За 30 минут со счёта уходит <b>{share:.0%}</b> крупных подозрительных сумм, а "
              "обычные остаются. Если позвонить через 30 минут после первого сигнала, до "
              f"последнего счёта ещё не дошли бы {money(not_arrived(found, 30)[0])} из "
              f"{money(total)}."),
            p("Срок следующего перевода предсказан для каждого дела так, будто его в файле нет: "
              f"попали <b>{data['hits']} из {data['stops']}</b>, по расчёту должно 8 из 10. "
              "Случаев мало, остатков в файле нет."),
        ], 0.38),
    ]


def page_method(f: Facts) -> list:
    examples = example_bars(f)
    amounts = f.table.loc[f.fired("impossible_travel"), "amount"]
    return [
        p("Как считается оценка", H1),
        p("Каждый сработавший признак даёт вклад «вес × сила». Он закрывает часть пути, "
          "оставшегося до 100: два признака по 50 дают 75, а не 100. Уровни: "
          f"0–{MEDIUM - 1} низкий, {MEDIUM}–{HIGH - 1} средний, {HIGH}–100 высокий. Случайности "
          "нет: один и тот же файл всегда даёт одни и те же оценки."),
        p("<b>оценка = 100 · (1 − (1 − первый вклад) · (1 − второй вклад) · …)</b>"),
        score_bars(examples, WIDTH),
        p(f"Сколько добавил каждый признак. У {examples[0][0]} их {len(examples[0][2])}, подписаны "
          f"самые весомые. У {examples[2][0]} сработал только признак города, поэтому оценка "
          f"остановлена на {HIGH - 1}: город не может быть единственным основанием высокого риска.",
          SMALL),
        grid(["признак", "что ловит", "вес", f"всего / {HIGH}+"], [
            [f"<b>{r.title}</b>" if r.own else r.title, r.description.rstrip("."),
             comma(f"{r.weight:.2f}"),
             f"{len(hits)} / {sum(f.table.loc[t, 'risk_score'] >= HIGH for t in hits)}"]
            for r in RULES.values() for hits in [f.fired(r.id)]],
             [48, 104, 9, 18], numbers=(2, 3), pad=1.1, style=TIGHT),
        p(f"Последний столбец: на скольких операциях признак сработал и сколько из них получили "
          f"{HIGH} и больше. Жирным выделены собственные признаки команды, их нет в примерах "
          "задания. Точные пороги — в reports/methodology.md. Веса подобраны вручную по смыслу.",
          SMALL),
        p("Собственный признак: невозможное перемещение", H2),
        p(f"Два платежа с одного счёта сделаны в городах не ближе {MIN_DISTANCE_KM} км, и чтобы "
          f"успеть, нужно двигаться быстрее {MAX_SPEED_KMH} км/ч. Один человек так не может: стоит "
          "проверить, не скопирована ли карта. Правила о суммах такое пропускают, потому что "
          f"платежи небольшие: от {money(amounts.min())} до {money(amounts.max())}."),
        travel_table(f),
        Spacer(1, 5),
        p("<b>Круговой перевод:</b> деньги прошли через других людей и вернулись отправителю. "
          "<b>Раздробили и собрали:</b> сумму разделили между счетами, а они переслали её на один. "
          "Оба признака учитывают порядок переводов, паузы и суммы."),
        *forecast_block(f),
        PageBreak(),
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
    """[1, 2, 3, 7] -> «1–3, 7»."""
    groups: list[list[int]] = []
    for number in sorted(numbers):
        if groups and number == groups[-1][-1] + 1:
            groups[-1].append(number)
        else:
            groups.append([number])
    return ", ".join(f"{g[0]}–{g[-1]}" if len(g) > 2 else ", ".join(map(str, g)) for g in groups)


def scheme_table(f: Facts) -> Table:
    rows = []
    for kind, title, _ in KINDS:
        found = [c for c in f.cases if c.kind == kind]
        if found:
            rows.append([title, len(found), sum(len(c.tids) for c in found),
                         money(sum(c.amount for c in found)), WHY[kind],
                         ranges([c.number for c in found])])
    return grid(["схема", "дел", "операций", "сумма", "почему стоит проверить", "номера дел"],
                rows, [45, 9, 17, 21, 65, 24], numbers=(1, 2, 3), pad=1.1)


def main_case(f: Facts) -> list:
    """Самое серьёзное дело: лента денег, первый сигнал, где деньги сейчас."""
    case = f.cases[0]
    alarm: Alarm | None = first_alarm(f.raw, case.tids)
    trace = trace_money(f.analysis, case.tids)
    flows = [x for x in trace.flows if x.tid in case.tids]
    flag = {"tid": alarm.tid, "text": f"Первый сигнал: {alarm.score}"} if alarm else None
    holder, amount = next(iter(trace.holders.items()))
    return [
        p(f"Дело {case.number}. {case.summary}", H2),
        money_tape(tape_data(f.analysis, flows, case.title, case.summary, flag), WIDTH),
        p("Лента денег: слева направо идёт время, ширина — сумма, бледный участок — деньги лежат "
          "на счёте. Долгие паузы сжаты.", SMALL),
        side_by_side([
            p("<b>Почему обратить внимание</b>"), *bullets([escape(w) for w in case.why]),
        ], [
            p("<b>Первый сигнал.</b> " + (alarm_text(alarm, case) if alarm else "Не найден.")),
            p(f"<b>Где деньги.</b> К {trace.until:%d.%m %H:%M} больше всего, по оценке, на счёте "
              f"{holder}: {money(amount)} ({amount / trace.start:.0%})."),
            p(f"<b>Обычное объяснение:</b> {case.innocent}."),
        ]),
    ]


def chain_example(f: Facts) -> list:
    """Полная цепочка посредников: самая длинная из найденных."""
    chain = max((c for c in f.analysis.chains if c.hops >= 3), key=lambda c: (c.hops, c.amount))
    rows, before = [], None
    for t in chain.txs:
        wait = f"{int((t.time - before.time).total_seconds() // 60)} мин" if before else "—"
        share = f"{t.amount / before.amount:.0%}" if before else "—"
        rows.append([t.tid, f"{t.time:%d.%m %H:%M}", f"{t.sender} → {t.receiver}", money(t.amount),
                     wait, share, f.table.loc[t.tid, "risk_score"]])
        before = t
    minutes = int(chain.duration.total_seconds() // 60)
    count = len(chain.accounts)
    return [
        p(f"Полная цепочка посредников: {money(chain.amount)} через {count} "
          f"{plural(count, 'счёт', 'счёта', 'счетов')} за {minutes} мин", H2),
        grid(["операция", "время", "откуда → куда", "сумма", "деньги ждали", "ушло дальше",
              "оценка"], rows, [21, 25, 43, 25, 25, 23, 16], numbers=(3, 4, 5, 6)),
        p(f"Причины у {chain.txs[1].tid}: "
          + "; ".join(escape(r) for r in f.table.loc[chain.txs[1].tid, "reasons"]) + ".", SMALL),
    ]


def page_findings(f: Facts) -> list:
    chains = [c for c in f.analysis.chains if c.hops >= 3]
    first = f.cases[0]
    inside = sum(set(t.tid for t in c.txs) <= set(first.tids) for c in chains)
    singles = [c for c in f.cases if c.kind == "single"]
    return [
        p("Что нашли в файле организаторов", H1),
        p(f"Оценку {HIGH} и выше {plural(f.high, 'получила', 'получили', 'получили')} {f.high} "
          f"{operations(f.high)}. Те, что связаны между собой, собраны в дела, всего дел: "
          f"{len(f.cases)}. Это повод проверить, а не доказательство нарушения."),
        scheme_table(f),
        p(f"Цепочек из трёх и более переводов: {len(chains)}, из них {inside} внутри дела "
          f"{first.number}. Дела "
          f"№ {singles[0].number}–{singles[-1].number} — отдельные крупные переводы, система "
          "ставит их в конец очереди.", SMALL) if singles else Spacer(1, 1),
        *main_case(f),
        KeepTogether(chain_example(f)),
        PageBreak(),
    ]


def page_checks(f: Facts) -> list:
    schemes = {k: v for k, v in f.shares.items() if k not in f.honest}
    weak = sorted(((k, v) for k, v in schemes.items() if v < 0.9), key=lambda x: -x[1])
    alarms = sorted(((k, f.shares[k]) for k in f.honest if f.shares[k] >= 0.01),
                    key=lambda x: -x[1])
    b, r = f.bench, f.replay
    return [
        p("Как мы это проверяли", H1),
        tiles([(b["recall"], f"операций из схем найдено на {b['sets']} синтетических файлах"),
               (b["alarms"], "честных операций там же получили ложную тревогу"),
               (f"{r['early']} из {r['several']}", "дел из нескольких переводов дали сигнал "
                "раньше последнего из них"),
               ("неизвестна", "точность на файле организаторов: разметки в нём нет")]),
        p("1. Синтетические файлы с известными схемами", H2),
        p(f"Скрипт создаёт {b['sets']} файлов ({b['operations']} операций): обычная жизнь, честные "
          "ситуации, похожие на схемы, и сами схемы. Среди операций, которые система поставила в "
          f"высокий риск, схемами были {b['precision']}. Эти цифры оптимистичны: схемы придумали "
          "мы сами, поэтому за точность на настоящих данных их выдавать нельзя."),
        p(f"<b>Что находит хуже всего.</b> {len(schemes) - len(weak)} из {len(schemes)} видов схем "
          "найдены на 90% и больше. Остальные:", CELL), Spacer(1, 3),
        share_bars([(k, v, f"{v:.0%}") for k, v in weak], WIDTH, 215),
        p("Последняя строка — 0%, потому что единственный признак там — город: оценка намеренно "
          f"остановлена на {HIGH - 1}, аналитик видит такую операцию в среднем риске.", SMALL),
        Spacer(1, 4),
        p(f"<b>Где тревога ложная.</b> Доля честных операций этого вида с оценкой {HIGH} и больше, "
          "показаны виды от 1%:", CELL), Spacer(1, 3),
        share_bars([(k, v, f"{v:.0%}") for k, v in alarms], WIDTH, 215, RISK),
        p("2. Файл организаторов, проигранный заново", H2),
        p("В обычном режиме система видит весь файл сразу. Мы проиграли его операция за операцией: "
          f"на каждом шаге видно только прошлое. Операций высокого риска {r['total']}: "
          f"{r['at_once']} отмечены в тот же момент, {r['later']} — позже, когда схема стала "
          f"видна. Тревог, которые потом снялись: {r['withdrawn']}. На первом переводе дела "
          "система обычно видит только необычно крупную сумму новому получателю, а саму схему "
          "узнаёт позже. Это проверка скорости."),
        p("3. Похоже на тревогу, но не отмечено", H2),
        p("Обычные ситуации система узнаёт и показывает отдельно. В файле организаторов это:"),
        grid(["ситуация", "сколько", "почему не отмечено"],
             [[c.title, c.found, c.why] for c in cleared(f.analysis)], [44, 45, 109], pad=1.1),
        p("4. Код", H2),
        p("Автоматические тесты сверяют results.csv, приложение, сайт и цифры в документах, "
          "проверяют правила и испорченные файлы. Отдельный тест следит за этическим пределом."),
        PageBreak(),
    ]


def team_block() -> list:
    team = read_team()
    if team:
        return [p("Команда и роли", H2),
                grid(["участник", "роль"], [[escape(m["name"]), escape(m.get("role", "") or "—")]
                                            for m in team], [60, 118])]
    return [p("Команда и роли", H2),
            boxed([p(f'<font color="#ba1729"><b>{NO_TEAM}</b></font>')], RISK)]


def page_limits(f: Facts) -> list:
    single = [c.tids[0] for c in f.cases if c.kind == "single"]
    model = comma(f"{RULES['ml_anomaly'].weight:.2f}")
    return [
        p("Ограничения, этика, запуск", H1),
        p("Где система может ошибаться", H2),
        *bullets([
            "<b>Крупная честная покупка.</b> Машина у частного лица или возврат долга выглядят как "
            f"подозрительный всплеск. Такими могут быть {', '.join(single)}.",
            "<b>Расчёты между близкими.</b> Соседи поровну скинулись на аренду, родственник сразу "
            "переслал деньги — оценка часто завышена.",
            "<b>Пропуски.</b> Сбор всего от трёх человек, очень медленные цепочки, мелкие "
            "случайные суммы.",
            "<b>Данные.</b> Виден только загруженный файл: нет назначения платежа, родственных "
            "связей, остатков и прошлой истории. Город бывает указан неточно.",
        ]),
        p("Этика", H2),
        boxed([p(f"<b>{ETHICS}</b>")], BLUE),
        Spacer(1, 4),
        *bullets([
            "Кнопок «заблокировать» и «виновен» нет, есть «отметить для проверки». У каждой оценки "
            "есть причины, у каждого дела — возможное обычное объяснение.",
            "Город и возраст счёта сами по себе не дают высокого риска. Канал сам риска не "
            "добавляет, он только меняет силу «невозможного перемещения».",
            "Если клиент похож на пострадавшего, система советует сначала связаться с ним.",
            "Данные только вымышленные: файл организаторов и синтетические файлы команды. Анализ "
            "идёт на компьютере пользователя.",
        ]),
        p("Две версии и запуск", H2),
        p("Анализ в обеих общий, оценки одинаковые и совпадают с results.csv. Нужен Python "
          "3.10 или новее."),
        side_by_side([
            p("<b>Сайт.</b> Библиотеки ставить не надо:", CELL),
            p("python -m http.server 8765 --directory site", CODE),
            p("Откройте http://localhost:8765, демоданные уже загружены.", CELL),
        ], [
            p("<b>Приложение на Streamlit:</b>", CELL),
            p("python -m pip install -r requirements.txt<br/>python -m streamlit run app.py", CODE),
        ]),
        p("Если Windows не знает команду python, пишите py. Подробно для Windows, macOS и Linux "
          "— в README.md.", SMALL),
        p("Внешние компоненты и ИИ", H2),
        grid([], [
            ["<b>ИИ-ассистент при разработке</b>",
             "Claude Code (Anthropic): с его помощью написаны код, "
             "тесты и тексты, в том числе этот отчёт"],
            ["<b>ИИ в программе</b>", "Isolation Forest ищет редкие операции, код написан в "
             f"проекте, вес {model}. Черновик справки от Claude API — по желанию, только в "
             "приложении: по кнопке уходят посчитанные признаки (оценка, причины) и номера "
             "операций, без сумм, номеров счетов и городов"],
            ["<b>Приложение</b>", "pandas, NumPy, SciPy — таблицы и расчёты, NetworkX — граф, "
             "ReportLab — PDF (все BSD); Streamlit — интерфейс (Apache-2.0); Plotly — графики "
             "(MIT)"],
            ["<b>Сайт</b>", "Pyodide — Python в браузере (MPL-2.0), внутри те же pandas, NumPy и "
             "NetworkX, а также python-dateutil (BSD, Apache-2.0), pytz и six (MIT); jsPDF — PDF "
             "(MIT)"],
            ["<b>По желанию</b>", "Anthropic SDK — запрос к Claude API (Apache-2.0)"],
            ["<b>Тесты</b>", "pytest (MIT), pypdf (BSD)"],
            ["<b>Шрифты</b>", "Source Sans 3 (OFL 1.1), DejaVu Sans (Bitstream Vera)"],
            ["<b>Оформление</b>", "цвета Salt Design System (J.P. Morgan), значки Adobe Spectrum "
             "(обе Apache-2.0); проект не связан с этими компаниями"],
        ], [36, 142]),
        p("Правила, оценка, поиск цепочек, дела, лента денег, прогноз и помощник — код "
          "проекта, а не готовые сервисы.", SMALL),
        *team_block(),
    ]


def footer(canvas, document) -> None:
    canvas.saveState()
    canvas.setFont("SourceSans", 7.4)
    canvas.setFillColor(MUTED)
    canvas.drawString(MARGIN, 8 * mm,
                      "TRACE Lite · QUATATHON 2026, кейс 2 · все данные вымышленные")
    canvas.drawRightString(A4[0] - MARGIN, 8 * mm, f"{document.page} из {MAX_PAGES}")
    canvas.restoreState()


def main() -> int:
    facts = collect()
    document = SimpleDocTemplate(
        str(TARGET), pagesize=A4, leftMargin=MARGIN - 6, rightMargin=MARGIN - 6,
        topMargin=12 * mm, bottomMargin=12 * mm, title="TRACE Lite: отчёт по кейсу 2",
        author="TRACE Lite", lang="ru")
    document.build([*page_summary(facts), *page_method(facts), *page_findings(facts),
                    *page_checks(facts), *page_limits(facts)],
                   onFirstPage=footer, onLaterPages=footer)
    print(f"Сохранено: {TARGET}, страниц: {document.page}")
    if not read_team():
        line = "!" * 72
        print(f"{line}\n!!  {NO_TEAM.upper()}\n!!  Создайте {TEAM}\n"
              '!!  [{"name": "Имя Фамилия", "role": "что сделал(а)"}] и соберите PDF ещё раз.\n'
              f"{line}")
    if document.page > MAX_PAGES:
        print(f"ОШИБКА: страниц больше {MAX_PAGES}.")
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

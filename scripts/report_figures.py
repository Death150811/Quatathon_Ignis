"""Векторные рисунки для PDF: схема работы, сложение оценки, полосы и «лента денег».

Числа в рисунки приходят из анализа; здесь только их расположение.
"""

from __future__ import annotations

from math import hypot, log1p

from reportlab.graphics.shapes import Circle, Drawing, Line, PolyLine, Polygon, Rect, String
from reportlab.lib import colors
from reportlab.pdfbase.pdfmetrics import stringWidth

INK = colors.HexColor("#292e33")
MUTED = colors.HexColor("#5f646a")
BLUE = colors.HexColor("#005ea6")
RISK = colors.HexColor("#ba1729")
LINE = colors.HexColor("#d3d5d8")
SHADE = colors.HexColor("#f5f7f8")
HELD = colors.HexColor("#c7deff")  # деньги лежат на счёте
PLAIN = colors.HexColor("#72777d")  # обычные суммы
MOVED = colors.HexColor("#005ea6")  # деньги переходят
LEVELS = {"низкий": colors.HexColor("#91959a"), "средний": colors.HexColor("#c75300"),
          "высокий": colors.HexColor("#ba1729")}


def text(drawing: Drawing, x: float, y: float, value: str, size: float = 8, bold: bool = False,
         color=INK, anchor: str = "start") -> None:
    drawing.add(String(x, y, value, fontSize=size, fillColor=color,
                       fontName="SourceSans-Bold" if bold else "SourceSans", textAnchor=anchor))


def logo(size: float = 30) -> Drawing:
    """Знак приложения (static/icon.svg)."""
    drawing, k = Drawing(size, size), size / 40
    drawing.add(Rect(0, 0, size, size, rx=2 * k, ry=2 * k, strokeColor=None,
                     fillColor=colors.HexColor("#0078cf")))
    pale = colors.HexColor("#9ecced")  # белый поверх синего с прозрачностью 62%
    for points, fill in (([1, 7, 6, 1, 39, 1, 34, 9, 21, 9, 6, 35, 0, 35, 15, 9, 1, 9],
                          colors.white), ([23, 13, 32, 13, 17, 39, 8, 39], pale),
                         ([34, 17, 39, 25, 31, 39, 22, 39], colors.white)):
        spots = [(7 + x * .65, 40 - 7.6 - y * .65) for x, y in zip(points[::2], points[1::2])]
        drawing.add(Polygon([c * k for spot in spots for c in spot], fillColor=fill,
                            strokeColor=None))
    return drawing


def steps(names: list[tuple[str, str]], width: float) -> Drawing:
    """Путь данных: прямоугольники со стрелками, последний шаг выделен."""
    gap, height = 13, 34
    box = (width - gap * (len(names) - 1)) / len(names)
    drawing = Drawing(width, height)
    for i, (title, note) in enumerate(names):
        x, last = i * (box + gap), i == len(names) - 1
        drawing.add(Rect(x, 0, box, height, rx=1, ry=1, fillColor=BLUE if last else SHADE,
                         strokeColor=BLUE if last else LINE, strokeWidth=0.7))
        color = colors.white if last else INK
        text(drawing, x + box / 2, 20, title, 8.4, True, color, "middle")
        text(drawing, x + box / 2, 8.5, note, 7.2, False, color if last else MUTED, "middle")
        if not last:
            left, y = x + box + 2, height / 2
            drawing.add(Line(left, y, left + 6, y, strokeColor=BLUE, strokeWidth=1.1))
            drawing.add(Polygon([left + 9.5, y, left + 5, y + 2.8, left + 5, y - 2.8],
                                fillColor=BLUE, strokeColor=None))
    return drawing


def score_bars(rows: list[tuple[str, int, list[tuple[str, float]]]], width: float) -> Drawing:
    """Как оценка складывается из признаков: каждый закрывает часть пути до 100.

    rows — (операция, оценка, [(признак, вклад от 0 до 1)]).
    """
    left, right, step, top = 66, 40, 27, 14
    height = top + step * len(rows) + 4
    drawing, span = Drawing(width, height), width - left - right
    tints = [BLUE, colors.HexColor("#669ce8"), colors.HexColor("#9abdf5"),
             colors.HexColor("#c7deff")]
    for value in (0, 40, 100):
        x = left + span * value / 100
        drawing.add(Line(x, 0, x, height - top + 2, strokeColor=LINE, strokeWidth=0.8))
        text(drawing, x, height - 8, str(value), 7.2, False, MUTED, "middle")
    for i, (name, score, parts) in enumerate(rows):
        y = height - top - step * (i + 1) + 8
        text(drawing, 0, y + 4, name, 8.4, True)
        x, rest = left, 1.0
        for k, (title, share) in enumerate(parts):
            piece = span * rest * share
            drawing.add(Rect(x, y, max(piece - 0.8, 0.4), 14, fillColor=tints[min(k, 3)],
                             strokeColor=None))
            added = f"+{100 * rest * share:.0f}"
            for label in (f"{title.lower()} {added}", added):
                if stringWidth(label, "SourceSans", 7.2) < piece - 6:
                    color = colors.white if k == 0 else INK
                    text(drawing, x + 4, y + 4.4, label, 7.2, False, color)
                    break
            x, rest = x + piece, rest * (1 - share)
        text(drawing, width, y + 3, str(score), 11, True, RISK if score >= 70 else INK, "end")
    x = left + span * 0.7  # граница высокого риска поверх полос
    drawing.add(Line(x, 0, x, height - top + 2, strokeColor=RISK, strokeWidth=1,
                     strokeDashArray=[2, 2]))
    text(drawing, x, height - 8, "70", 7.2, True, RISK, "middle")
    return drawing


def share_bars(rows: list[tuple[str, float, str]], width: float, label_width: float,
               color=BLUE) -> Drawing:
    """Горизонтальные полосы: подпись, доля от 0 до 1, текст справа."""
    step = 11.6
    drawing, span = Drawing(width, step * len(rows)), width - label_width - 30
    for i, (name, share, value) in enumerate(rows):
        y = step * (len(rows) - 1 - i) + 2.5
        text(drawing, 0, y + 1.2, name, 7.8)
        drawing.add(Rect(label_width, y, span, 7, fillColor=SHADE, strokeColor=None))
        drawing.add(Rect(label_width, y, max(span * share, 0.6), 7, fillColor=color,
                         strokeColor=None))
        text(drawing, width, y + 1.2, value, 7.8, True, INK, "end")
    return drawing


def survival_curve(risky: list, other: list, width: float, height: float = 82,
                   limit: int = 180) -> Drawing:
    """Доля крупных сумм, которые ещё на счёте, в первые три часа после прихода."""
    drawing, left, low, high = Drawing(width, height), 26, 14, height - 8
    span = width - left - 6

    def place(minute: float, share: float) -> tuple[float, float]:
        return left + span * min(minute, limit) / limit, low + (high - low) * share

    for share in (0, 0.5, 1):
        _, y = place(0, share)
        drawing.add(Line(left, y, left + span, y, strokeColor=LINE, strokeWidth=0.5))
        text(drawing, left - 4, y - 2.5, f"{share:.0%}", 7, color=MUTED, anchor="end")
    for minute in (0, 60, 120, 180):
        text(drawing, place(minute, 0)[0], 3, f"{minute} мин", 7, color=MUTED,
             anchor="end" if minute == limit else "middle" if minute else "start")
    for curve, color, name, share in ((other, PLAIN, "обычные", 0.76),
                                       (risky, RISK, "подозрительные", 0.22)):
        points, before = [], 1.0
        for minute, now in [s for s in curve if s[0] <= limit] + [(limit, None)]:
            points += [*place(minute, before), *place(minute, before if now is None else now)]
            before = before if now is None else now
        drawing.add(PolyLine(points, strokeColor=color, strokeWidth=1.6))
        text(drawing, place(100, 0)[0], place(0, share)[1], name, 7.8, True, color)
    return drawing


# --- лента денег --------------------------------------------------------------------

LABELS, REST = 78, 78  # место слева под счета и справа под остаток


def _short(value: float) -> str:
    if value >= 1e6:
        return f"{value / 1e6:.1f} млн".replace(".", ",")
    if value >= 1e5:
        return f"{value / 1000:.0f} тыс"
    return f"{value / 1000:.1f} тыс".replace(".", ",") if value >= 1e4 else f"{value:.0f}"


def _lanes(flows: list[dict]) -> list[str]:
    """Порядок дорожек: источник сверху, посредники по времени, получатели снизу."""
    first: dict[str, int] = {}
    for i, flow in enumerate(flows):
        first.setdefault(flow["from"], i)
        first.setdefault(flow["to"], i)
    gives, takes = {f["from"] for f in flows}, {f["to"] for f in flows}

    def key(account: str) -> tuple[int, int]:
        if account == flows[0]["from"]:
            return -1, 0
        if account not in takes:
            return 0, -first[account]
        return (1, first[account]) if account in gives else (2, -first[account])

    return sorted(first, key=key)


class Lane:
    """Полоса одного счёта: её верх и низ меняются при каждом приходе и уходе денег."""

    def __init__(self, own: float):
        self.top, self.bottom = -own / 2, own / 2
        self.steps: list[tuple[float, float, float]] = []  # x, верх, низ (вниз — плюс)
        self.centre = 0.0

    def mark(self, x: float) -> None:
        self.steps.append((x, self.top, self.bottom))

    def give(self, w: float, down: bool, x: float) -> float:
        if down:
            y, self.bottom = self.bottom - w / 2, self.bottom - w
        else:
            y, self.top = self.top + w / 2, self.top + w
        if self.bottom - self.top < 1:
            self.top = self.bottom = (self.top + self.bottom) / 2
        self.mark(x)
        return y

    def take(self, w: float, down: bool, x: float) -> float:
        if not self.steps:
            self.top, self.bottom, y = -w / 2, w / 2, 0.0
        elif down:
            self.top -= w
            y = self.top + w / 2
        else:
            self.bottom += w
            y = self.bottom - w / 2
        self.mark(x)
        return y


def _columns(flows: list[dict], width: float) -> tuple[list[float], float]:
    """Где по горизонтали стоит каждый перевод: долгие паузы сжаты логарифмом."""
    gaps = [0.0] + [max(0.0, b["minute"] - a["minute"]) for a, b in zip(flows, flows[1:])]
    longest = log1p(max(*gaps, 1))
    weights = [0.8] + [1 + 0.9 * log1p(g) / longest for g in gaps[1:]]
    unit = (width - LABELS - REST) / (sum(weights) + 0.8)
    xs, x = [], float(LABELS)
    for weight in weights:
        x += weight * unit
        xs.append(x)
    return xs, min(32.0, max(5.0, unit * 0.42))


def money_tape(data: dict, width: float) -> Drawing:
    """«Лента денег» из приложения (ui/motion/tape.js), последний кадр."""
    flows, names = data["flows"], _lanes(data["flows"])
    own, balance = dict.fromkeys(names, 0.0), dict.fromkeys(names, 0.0)
    for f in flows:
        balance[f["from"]] -= f["amount"]
        own[f["from"]] = max(own[f["from"]], -balance[f["from"]])
        balance[f["to"]] += f["amount"]
    scale = 24 / max(f["amount"] for f in flows)
    xs, half = _columns(flows, width)

    lanes = {a: Lane(own[a] * scale) for a in names}
    for account in names:
        if own[account]:
            start = next(x for x, f in zip(xs, flows) if account in (f["from"], f["to"]))
            lanes[account].mark(max(LABELS, start - half - 18))
    ribbons = []
    for f, x in zip(flows, xs):
        w, down = f["amount"] * scale, names.index(f["to"]) > names.index(f["from"])
        y0 = lanes[f["from"]].give(w, down, x - half)
        y1 = lanes[f["to"]].take(w, down, x + half)
        ribbons.append((f, w, x - half, x + half, y0, y1))

    y = 16.0
    for account in names:
        lane = lanes[account]
        up = max(8.0, *(-s[1] for s in lane.steps))
        low = max(8.0, *(s[2] for s in lane.steps))
        lane.centre = y + up + 3
        y += up + low + 8
    drawing = Drawing(width, y + 20)
    _draw_lanes(drawing, data, names, lanes, y + 20, width)
    _draw_ribbons(drawing, data, lanes, ribbons, xs, y)
    _draw_rests(drawing, lanes, {a: balance[a] + own[a] for a in names}, width)
    return drawing


def _draw_lanes(drawing: Drawing, data: dict, names: list[str], lanes: dict[str, Lane],
                height: float, width: float) -> None:
    end = width - REST
    for account in names:
        lane, info = lanes[account], data["accounts"][account]
        y = height - lane.centre
        drawing.add(Line(LABELS, y, end, y, strokeColor=LINE, strokeWidth=0.6))
        drawing.add(Circle(4, y, 3, fillColor=LEVELS[info["level"]], strokeColor=None))
        text(drawing, 12, y + (1 if info["role"] else -3), account, 8, True)
        if info["role"]:
            text(drawing, 12, y - 8, info["role"], 7, False, MUTED)
        for i, (x, top, bottom) in enumerate(lane.steps):
            until = lane.steps[i + 1][0] if i + 1 < len(lane.steps) else end
            if bottom - top > 0.5:
                drawing.add(Rect(x, y - bottom, until - x, bottom - top, fillColor=HELD,
                                 strokeColor=None))


def _ribbon(x0: float, y0: float, x1: float, y1: float, w: float) -> list[float]:
    """Контур ленты с плавным изгибом и ровными торцами.

    Узкая лента держит толщину поперёк изгиба; широкой так не хватило бы места, и её края просто
    сдвинуты по вертикали.
    """
    upper, lower, parts = [], [], 32
    for i in range(parts + 1):
        t = i / parts
        x = x0 + (x1 - x0) * (1.5 * t * (1 - t) + t ** 3)
        y = y0 + (y1 - y0) * (3 * t ** 2 - 2 * t ** 3)
        dx = (x1 - x0) * (1.5 - 3 * t + 3 * t ** 2)
        dy = (y1 - y0) * 6 * t * (1 - t)
        side = (-dy / hypot(dx, dy), dx / hypot(dx, dy)) if w < 14 else (0.0, 1.0)
        upper += [x + side[0] * w / 2, y + side[1] * w / 2]
        lower = [x - side[0] * w / 2, y - side[1] * w / 2] + lower
    return upper + lower


def _draw_ribbons(drawing: Drawing, data: dict, lanes: dict[str, Lane], ribbons: list,
                  xs: list[float], bottom: float) -> None:
    height = drawing.height
    for f, w, x0, x1, y0, y1 in ribbons:
        y0, y1 = height - lanes[f["from"]].centre - y0, height - lanes[f["to"]].centre - y1
        drawing.add(Polygon(_ribbon(x0, y0, x1, y1, w), fillColor=MOVED, strokeColor=None))
    if alarm := data.get("alarm"):
        x = xs[alarm["index"]] + ribbons[0][3] - xs[0] + 3
        drawing.add(Line(x, height - bottom, x, height - 12, strokeColor=RISK, strokeWidth=1,
                         strokeDashArray=[3, 2]))
        text(drawing, x + 4, height - 9, alarm["text"], 8, True, RISK)
    last, day = -100.0, ""
    for (f, w, x0, x1, y0, y1), x in zip(ribbons, xs):
        middle = height - (lanes[f["from"]].centre + y0 + lanes[f["to"]].centre + y1) / 2
        # У широкой ленты рядом нет места: подпись ложится на полосу получателя.
        at = (x1 + 8, height - lanes[f["to"]].centre - y1 - 3) if w > 14 else (
            x + w / 2 + 5, middle - 3)
        text(drawing, *at, _short(f["amount"]), 7.6, True)
        if x - last >= 30:
            drawing.add(Line(x, height - bottom - 1, x, height - bottom + 3, strokeColor=MUTED,
                             strokeWidth=0.6))
            text(drawing, x, height - bottom - 9.5, f["clock"], 7.4, False, MUTED, "middle")
            if f["day"] != day:
                day = f["day"]
                text(drawing, x, height - bottom - 18, day, 7, False, MUTED, "middle")
            last = x


def _draw_rests(drawing: Drawing, lanes: dict[str, Lane], left: dict[str, float],
                width: float) -> None:
    """Сколько денег осталось на счетах к концу схемы."""
    for account, amount in left.items():
        _, top, bottom = lanes[account].steps[-1]
        if amount > 0.01 * max(left.values()) and bottom - top > 0.5:
            y = drawing.height - lanes[account].centre - (top + bottom) / 2
            text(drawing, width - REST + 6, y + 1, _short(amount) + " ₸", 8, True)
            text(drawing, width - REST + 6, y - 8, "в конце схемы", 7, False, MUTED)

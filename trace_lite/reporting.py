"""Отчёт по счёту в PDF и CSV. Всё формируется локально из посчитанных признаков.

Никакие данные не отправляются наружу, языковые модели не используются.
"""

from __future__ import annotations

import io
from math import hypot
from pathlib import Path
from xml.sax.saxutils import escape

import pandas as pd
from reportlab.graphics.shapes import Circle, Drawing, Line, Polygon, String
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import mm
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import (KeepTogether, Paragraph, SimpleDocTemplate, Spacer, Table,
                                TableStyle)

from .engine import Analysis
from .network import build_graph, money_flow_layout, neighborhood
from .notes import DRAFT_LABEL, ETHICS, account_note, account_operations
from .scoring import HIGH

FORMULA = ("=", "+", "-", "@", "\t", "\r")   # с этих знаков Excel начинает формулу


def account_csv(analysis: Analysis, account: str) -> bytes:
    operations = account_operations(analysis, account).copy()
    operations["reasons"] = operations["reasons"].map("; ".join)
    columns = ["transaction_id", "timestamp", "sender_account", "receiver_account", "amount",
               "channel", "city", "sender_account_age_days", "risk_score", "level", "reasons"]
    return safe_csv(operations[columns])


def safe_csv(table: pd.DataFrame) -> bytes:
    """CSV для Excel: текст, начинающийся с =, +, -, @, не должен выполниться как формула."""
    table = table.copy()
    for column in table.columns:
        if not pd.api.types.is_numeric_dtype(table[column]):
            table[column] = table[column].map(
                lambda v: f"'{v}" if isinstance(v, str) and v[:1] in FORMULA else v)
    return table.to_csv(index=False).encode("utf-8-sig")


# --- PDF ---------------------------------------------------------------------

# Шрифт лежит в самом проекте, поэтому отчёт выглядит одинаково на любом компьютере.
FONTS = Path(__file__).resolve().parent.parent / "static"
INK, MUTED = colors.HexColor("#292e33"), colors.HexColor("#5f646a")
LEVEL_COLORS = {"низкий": colors.HexColor("#91959a"), "средний": colors.HexColor("#c75300"),
                "высокий": colors.HexColor("#ba1729")}
CALM = colors.HexColor("#b1b5b9")


def register_fonts() -> None:
    """Source Sans 3: есть кириллица и знак ₸."""
    if "SourceSans" in pdfmetrics.getRegisteredFontNames():
        return
    pdfmetrics.registerFont(TTFont("SourceSans", FONTS / "SourceSans3-Regular.ttf"))
    pdfmetrics.registerFont(TTFont("SourceSans-Bold", FONTS / "SourceSans3-Bold.ttf"))
    pdfmetrics.registerFontFamily("SourceSans", normal="SourceSans", bold="SourceSans-Bold",
                                  italic="SourceSans", boldItalic="SourceSans-Bold")


def graph_drawing(analysis: Analysis, account: str, width: float = 178 * mm,
                  height: float = 92 * mm) -> Drawing:
    """Граф соседей для отчёта: векторный рисунок, чёткий при печати."""
    graph = build_graph(analysis.transactions, analysis.accounts)
    sub, _ = neighborhood(graph, account, hops=1, max_nodes=30)
    spots = money_flow_layout(sub, account)
    left, right = min(x for x, _ in spots.values()), max(x for x, _ in spots.values())
    low, high = min(y for _, y in spots.values()), max(y for _, y in spots.values())

    def place(node: str) -> tuple[float, float]:
        x, y = spots[node]
        return (30 + (x - left) / ((right - left) or 1) * (width - 60),
                26 + (y - low) / ((high - low) or 1) * (height - 44))

    drawing = Drawing(width, height)
    for u, v, data in sorted(sub.edges(data=True), key=lambda e: e[2]["score"]):
        if u != v:
            _arrow(drawing, place(u), place(v),
                   LEVEL_COLORS["высокий"] if data["score"] >= HIGH else CALM)
    for node in sub.nodes:
        x, y = place(node)
        focus = node == account
        drawing.add(Circle(x, y, 7 if focus else 5, strokeColor=INK if focus else colors.white,
                           strokeWidth=1.6 if focus else 0.8,
                           fillColor=LEVEL_COLORS[sub.nodes[node].get("level", "низкий")]))
        drawing.add(String(x, y - 15, node, fontName="SourceSans-Bold" if focus else "SourceSans",
                           fontSize=6.5, fillColor=INK, textAnchor="middle"))
    return drawing


def _arrow(drawing: Drawing, start: tuple[float, float], end: tuple[float, float],
           color: colors.Color) -> None:
    (x0, y0), (x1, y1) = start, end
    length = hypot(x1 - x0, y1 - y0) or 1
    dx, dy = (x1 - x0) / length, (y1 - y0) / length
    x0, y0, x1, y1 = x0 + 7 * dx, y0 + 7 * dy, x1 - 8 * dx, y1 - 8 * dy
    drawing.add(Line(x0, y0, x1 - 4 * dx, y1 - 4 * dy, strokeColor=color, strokeWidth=0.9))
    drawing.add(Polygon([x1, y1, x1 - 5.5 * dx - 2.2 * dy, y1 - 5.5 * dy + 2.2 * dx,
                         x1 - 5.5 * dx + 2.2 * dy, y1 - 5.5 * dy - 2.2 * dx],
                        fillColor=color, strokeColor=None))


def _styles() -> dict[str, ParagraphStyle]:
    body = ParagraphStyle("body", fontName="SourceSans", fontSize=9.5, leading=13.5, spaceAfter=2,
                          textColor=INK)
    return {
        "body": body,
        "title": ParagraphStyle("title", parent=body, fontName="SourceSans-Bold", fontSize=15,
                                leading=19, spaceAfter=4),
        "head": ParagraphStyle("head", parent=body, fontName="SourceSans-Bold", fontSize=11,
                               leading=14, spaceBefore=7, spaceAfter=3),
        "small": ParagraphStyle("small", parent=body, fontSize=8, leading=11,
                                textColor=MUTED),
    }


def account_pdf(analysis: Analysis, account: str) -> bytes:
    register_fonts()
    style = _styles()
    note = account_note(analysis, account)
    row = analysis.accounts.set_index("account").loc[account]

    story = [
        Paragraph(f"TRACE Lite: справка по счёту {escape(account)}", style["title"]),
        Paragraph(DRAFT_LABEL, style["small"]),
        Spacer(1, 4),
        Paragraph(f"<b>{ETHICS}</b>", style["small"]),
    ]
    for section, items in note.items():
        story.append(Paragraph(section, style["head"]))
        story += [Paragraph("- " + escape(item), style["body"]) for item in items]
        if section == "Почему обратить внимание" and row["components"]:
            data = [["Из чего складывается оценка счёта", "вклад"]] + [
                [name, f"{value:.0%}"] for name, value in row["components"].items()
            ]
            table = Table(data, colWidths=[90 * mm, 25 * mm], hAlign="LEFT")
            table.setStyle(TableStyle([
                ("FONT", (0, 0), (-1, -1), "SourceSans", 8),
                ("FONT", (0, 0), (-1, 0), "SourceSans-Bold", 8),
                ("TEXTCOLOR", (0, 0), (-1, -1), INK),
                ("LINEBELOW", (0, 0), (-1, 0), 0.5, CALM),
                ("ALIGN", (1, 0), (1, -1), "RIGHT"),
            ]))
            story += [Spacer(1, 3), table]

    story += [
        KeepTogether([
            Paragraph("Граф соседних счетов", style["head"]),
            graph_drawing(analysis, account),
            Paragraph("Слева те, от кого пришли деньги, в центре счёт из отчёта, справа те, кому "
                      "они ушли. Высокий риск красный, средний жёлтый, низкий серый.",
                      style["small"]),
        ]),
        Paragraph("Методология и ограничения", style["head"]),
        Paragraph("Каждый признак закрывает часть пути, оставшегося до 100: два признака по 50 "
                  "дают 75. Уровни: 0-39 низкий, 40-69 средний, 70-100 высокий. Система видит "
                  "только переводы из загруженного файла: она не знает назначения платежа, "
                  "родственных связей и истории клиента до этого периода, поэтому возможны и "
                  "ложные тревоги, и пропуски.",
                  style["body"]),
    ]
    buffer = io.BytesIO()
    SimpleDocTemplate(buffer, pagesize=A4, leftMargin=16 * mm, rightMargin=16 * mm,
                      topMargin=14 * mm, bottomMargin=14 * mm,
                      title=f"TRACE Lite {account}", author="TRACE Lite").build(story)
    return buffer.getvalue()

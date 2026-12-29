"""Свои блоки интерфейса: плашка оценки, рисунок схемы, «как сложилась оценка»."""

from __future__ import annotations

from base64 import b64encode
from html import escape
from math import prod

import pandas as pd
import streamlit as st

from trace_lite.context import money, plural
from trace_lite.rules import RULES
from trace_lite.scoring import HIGH, MEDIUM

TONES = {"высокий": "high", "средний": "mid", "низкий": "low"}


def level_of(score: int) -> str:
    return "высокий" if score >= HIGH else "средний" if score >= MEDIUM else "низкий"


def score_pill(score: int, note: str = "") -> str:
    level = level_of(score)
    text = f"{score}" + (f" {note}" if note else "")
    return f'<span class="tl-score tl-{TONES[level]}">{escape(text)}</span>'


def heading(title: str, score: int) -> None:
    """Заголовок карточки: что это и насколько срочно."""
    st.html(f'<p class="tl-head"><strong>{escape(title)}</strong>'
            f'{score_pill(score, f"{level_of(score)} риск")}</p>')


# Рисунок схемы: точки и линии в поле 84x52. По форме видно, что случилось.
SHAPES = {
    "chain": ([(8, 10), (30, 20), (52, 32), (76, 42)], [(0, 1), (1, 2), (2, 3)]),
    "split_merge": ([(8, 26), (42, 8), (42, 26), (42, 44), (76, 26)],
                    [(0, 1), (0, 2), (0, 3), (1, 4), (2, 4), (3, 4)]),
    "collector": ([(8, 6), (8, 19), (8, 33), (8, 46), (46, 26), (76, 26)],
                  [(0, 4), (1, 4), (2, 4), (3, 4), (4, 5)]),
    "gathering": ([(12, 6), (12, 19), (12, 33), (12, 46), (70, 26)],
                  [(0, 4), (1, 4), (2, 4), (3, 4)]),
    "cycle": ([(42, 8), (68, 42), (16, 42)], [(0, 1), (1, 2), (2, 0)]),
    "series": ([(12, 26), (72, 6), (72, 19), (72, 33), (72, 46)],
               [(0, 1), (0, 2), (0, 3), (0, 4)]),
    "single": ([(12, 26), (72, 26)], [(0, 1)]),
}


def scheme_svg(kind: str, line: str = "currentColor", ink: str = "var(--head)",
               mark: str = "var(--high)") -> str:
    """Рисунок вида схемы. mark: счёт, с которого стоит начать проверку."""
    def dot(x: int, y: int, color: str = ink) -> str:
        return f'<circle cx="{x}" cy="{y}" r="5" fill="{color}"/>'

    if kind == "threshold":  # столбики чуть ниже порога
        inner = "".join(f'<rect x="{x}" y="{y}" width="10" height="{46 - y}" rx="2" '
                        f'fill="{line}"/>' for x, y in ((8, 17), (24, 15), (40, 18), (56, 16)))
        inner += f'<path d="M2 11H80" stroke="{mark}" stroke-width="2" stroke-dasharray="5 4"/>'
    elif kind == "travel":  # две далёкие точки на карте
        inner = (f'<path d="M12 40Q42 -6 72 40" fill="none" stroke="{line}" stroke-width="3" '
                 'stroke-dasharray="6 5"/>' + dot(12, 40) + dot(72, 40, mark))
    else:
        points, lines = SHAPES.get(kind, SHAPES["single"])
        inner = "".join(f'<path d="M{points[a][0]} {points[a][1]}L{points[b][0]} {points[b][1]}" '
                        f'stroke="{line}" stroke-width="{5 if kind == "single" else 3}"/>'
                        for a, b in lines)
        last = {"cycle": 0, "series": 0, "collector": 4}.get(kind, len(points) - 1)
        inner += "".join(dot(x, y, mark if i == last else ink) for i, (x, y) in enumerate(points))
    return f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 84 52">{inner}</svg>'


def scheme(kind: str) -> str:
    """Тот же рисунок картинкой: теги svg Streamlit вырезает из HTML."""
    source = scheme_svg(kind, "#5f646a", "#101820", "#ba1729")
    return ('<img alt="" src="data:image/svg+xml;base64,'
            f'{b64encode(source.encode()).decode()}">')


MAX_PARTS = 5


def score_build(signals: list, score: int, reasons: list[str]) -> None:
    """Каждый признак закрывает часть пути, оставшегося до 100. Порядок как в причинах."""
    place = {text: i for i, text in enumerate(reasons)}
    ordered = sorted(signals, key=lambda s: (place.get(s.text, len(place)), -s.contribution))
    parts = [(RULES[s.rule].title, s.contribution) for s in ordered]
    if len(parts) > MAX_PARTS:  # мелкие признаки одной строкой
        rest = parts[MAX_PARTS - 1:]
        parts = parts[:MAX_PARTS - 1] + [
            (f"Ещё {len(rest)} {plural(len(rest), 'признак', 'признака', 'признаков')}",
             1 - prod(1 - c for _, c in rest))]
    rows, reached = [], 0.0
    for i, (title, contribution) in enumerate(parts):
        step = (100 - reached) * contribution
        rows.append(
            f'<span>{escape(title)}</span>'
            f'<span class="tl-track"><b style="width:{reached:.1f}%"></b>'
            f'<i style="left:{reached:.1f}%;width:{max(step, .6):.1f}%;'
            f'animation-delay:{i * 160}ms"></i><u style="left:{HIGH}%"></u></span>'
            f'<span class="tl-plus">+{step:.0f}</span>')
        reached += step
    st.html(f'<div class="tl-build">{"".join(rows)}</div>')
    st.caption(f"Итог: {score} из 100. Каждый признак закрывает часть пути, оставшегося до 100, "
               f"поэтому следующий добавляет меньше. Красная черта стоит на границе высокого "
               f"риска, это {HIGH}.")
    if round(reached) > score:
        st.caption(f"Без ограничения вышло бы {reached:.0f}, но город, возраст счёта и канал не "
                   f"могут быть единственной причиной высокого риска, поэтому оценка остаётся "
                   f"ниже {HIGH}.")


def fact_list(rows: list[tuple[str, str, str]]) -> None:
    """Список «что это, сколько, почему» без обрезанного текста."""
    st.html('<div class="tl-facts">' + "".join(
        f"<strong>{escape(title)}</strong><span>{escape(count)}</span><p>{escape(why)}</p>"
        for title, count, why in rows) + "</div>")


def text_table(table: pd.DataFrame) -> None:
    """Таблица для чтения: длинный текст переносится, а не обрезается."""
    numeric = {c for c in table.columns if pd.api.types.is_numeric_dtype(table[c])}

    def cell(tag: str, column: str, value) -> str:
        text = f"{value:g}".replace(".", ",") if isinstance(value, float) else str(value)
        style = ' class="num"' if column in numeric else ""
        return f'<{tag}{style} data-name="{escape(column)}">{escape(text)}</{tag}>'

    head = "".join(cell("th", c, c) for c in table.columns)
    body = "".join("<tr>" + "".join(cell("td", c, v) for c, v in zip(table.columns, row)) + "</tr>"
                   for row in table.itertuples(index=False))
    wide = " tl-stack" if len(table.columns) > 2 else ""  # на телефоне карточками
    st.html(f'<table class="tl-table{wide}"><thead><tr>{head}</tr></thead>'
            f'<tbody>{body}</tbody></table>')


def breakdown(title: str, table: pd.DataFrame) -> None:
    """Сводка по одной колонке CSV: операций, сумма и сколько из них высокого риска.

    Полоска повторяет число операций, поэтому цвет у неё один и подписи не нужны."""
    most = max(table["operations"].max(), 1)
    rows = "".join(
        f'<tr><th scope="row">{escape(str(row.name))}</th>'
        f'<td class="bar"><i style="width:{100 * row.operations / most:.1f}%"></i></td>'
        f'<td class="num">{row.operations}</td><td class="num">{money(row.amount)}</td>'
        f'<td class="num">{row.high}</td></tr>' for row in table.itertuples(index=False))
    st.html(f'<table class="tl-table tl-sum"><thead><tr><th>{escape(title)}</th>'
            f'<th class="bar"></th><th class="num">Операций</th><th class="num">Сумма</th>'
            f'<th class="num">70+</th></tr></thead><tbody>{rows}</tbody></table>')


def pairs(rows: list[tuple[str, str]]) -> None:
    """Подпись и значение в две колонки."""
    st.html('<dl class="tl-rows">' + "".join(
        f"<dt>{escape(name)}</dt><dd>{escape(value)}</dd>" for name, value in rows) + "</dl>")


def numbers(**values: str) -> None:
    """Несколько крупных чисел с подписями в узкой карточке."""
    st.html('<dl class="tl-pair">' + "".join(
        f"<div><dt>{escape(name)}</dt><dd>{escape(value)}</dd></div>"
        for name, value in values.items()) + "</dl>")

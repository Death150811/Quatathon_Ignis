"""Объясняющие анимации: заставка «в чём суть» и «Лента денег» для дела.

Свой код на SVG без библиотек и без интернета. Кадр задаётся моментом времени, поэтому
анимацию можно остановить, перемотать и рассмотреть.
"""

from __future__ import annotations

from pathlib import Path

import streamlit as st

HERE = Path(__file__).resolve().parent


def _component(name: str):
    return st.components.v2.component(
        f"trace_{name}", html=f'<div class="{name}"></div>',
        css=(HERE / f"{name}.css").read_text(encoding="utf-8"),
        js=(HERE / f"{name}.js").read_text(encoding="utf-8"))


# Настоящая цепочка из демо-файла: заставка видна до загрузки данных.
# Что цифры совпадают с анализом, проверяет tests/test_motion.py.
STORY = {
    "accounts": ["ACC0054", "ACC0141", "ACC0023", "ACC0150", "ACC0197", "ACC0177"],
    "transfers": [
        {"amount": 683000, "clock": "19:14", "day": "18.11", "pause": None},
        {"amount": 646000, "clock": "19:30", "day": "18.11", "pause": 16},
        {"amount": 628600, "clock": "19:47", "day": "18.11", "pause": 17},
        {"amount": 603400, "clock": "20:09", "day": "18.11", "pause": 21},
        {"amount": 570300, "clock": "20:37", "day": "18.11", "pause": 28},
    ],
    "score": 98,
    "reasons": [
        "часть цепочки из 5 переводов за 83 мин",
        "деньги ушли дальше через 16 мин после поступления (95% суммы)",
        "получатель через 17 мин переслал 97% суммы дальше",
    ],
    "human": "Это повод проверить, а не обвинение. Решение принимает человек.",
    "captions": [
        {"step": "Обычный день",
         "text": "1000 переводов между 205 счетами. На вид ничего необычного."},
        {"step": "Один перевод",
         "text": "Вот один из них: 683 000 ₸. Сам по себе он ни о чём не говорит."},
        {"step": "Куда ушли деньги",
         "text": "Но деньги не остановились: за 83 минуты они прошли через 6 счетов."},
        {"step": "Дело для проверки",
         "text": "TRACE Lite связывает переводы в одно дело и объясняет, почему его стоит "
                 "проверить."},
    ],
}


def story() -> None:
    _component("story")(key="story", data=STORY)


def tape(data: dict, key: str) -> str | None:
    """Рисует ленту; возвращает счёт, на который нажали."""
    return _component("tape")(key=key, data=data, on_account_change=lambda: None).account

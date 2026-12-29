"""Общие элементы интерфейса: кэш анализа, переходы, карточки, отметки."""

from __future__ import annotations

import hashlib
import re
from datetime import datetime

import pandas as pd
import streamlit as st

from trace_lite import Analysis, DataError, LoadResult, analyze, load_csv
from trace_lite.cases import Case
from trace_lite.context import plural

from .widgets import level_of

PAGES = {  # раздел: значок и адрес
    "Обзор": (":material/dashboard:", "overview"),
    "Дела": (":material/folder_open:", "cases"),
    "Граф": (":material/hub:", "graph"),
    "Прогноз": (":material/timelapse:", "forecast"),
    "Помощник": (":material/forum:", "ask"),
    "Риски": (":material/priority_high:", "risks"),
    "Счета": (":material/account_balance_wallet:", "accounts"),
    "Данные": (":material/table_rows:", "data"),
    "Крипто": (":material/link:", "crypto"),
    "Методология": (":material/rule:", "method"),
    "Экспорт": (":material/download:", "export"),
}
GROUPS = {"Работа": ["Обзор", "Дела", "Граф", "Прогноз", "Помощник"],
          "Файл": ["Риски", "Счета", "Данные"],
          "Дополнительно": ["Крипто", "Методология", "Экспорт"]}
CONFIRMED, ORDINARY = "подозрение подтвердилось", "проверено: вопросов нет"
REVIEW_STATUSES = ["на проверке", CONFIRMED, ORDINARY, "нужна дополнительная информация"]


@st.cache_resource(max_entries=4, show_spinner="Анализирую транзакции")
def run_analysis(data: bytes) -> tuple[LoadResult, Analysis]:
    loaded = load_csv(data)
    return loaded, analyze(loaded.df)


def load_source(name: str, content: bytes) -> None:
    """Запоминает выбранный файл и сбрасывает всё, что относилось к прошлому."""
    forget_problem()
    key = hashlib.sha256(content).hexdigest()
    before = st.session_state.get("data_key")
    if before != key:
        # Отметки хранятся по файлам: открыли другой и вернулись, список на месте.
        reviews = st.session_state.setdefault("reviews", {})
        reviews[before] = st.session_state.get("review", {})
        st.session_state["review"] = reviews.get(key, {})
        for stale in ("selected_account", "selected_case", "clicked_account",
                      "llm_answers", "crypto", "crypto_demo", "crypto_link", "alarm_case",
                      "asked", "all_arrivals"):
            st.session_state.pop(stale, None)
        st.session_state.update(data_key=key, data=content, data_name=name)
    st.session_state["_go"] = "Обзор"


def open_sample(name: str, content: bytes) -> None:
    """Файл из поставки. Имя прошлого файла в загрузчике рядом с ним сбивало бы с толку."""
    load_source(name, content)
    empty_uploader("upload")


def uploader_key(name: str) -> str:
    """Опустошить загрузчик можно, только дав ему новый ключ."""
    number = st.session_state.get(f"{name}_number", 0)
    return f"{name}_{number}" if number else name


def empty_uploader(name: str) -> None:
    if st.session_state.get(uploader_key(name)) is not None:
        st.session_state[f"{name}_number"] = st.session_state.get(f"{name}_number", 0) + 1


def forget_problem() -> None:
    st.session_state.pop("upload_error", None)
    st.session_state.pop("upload_error_page", None)


def upload_problem(page: str) -> str | None:
    """Ошибка загрузки. Видна, пока не сменили раздел или файл, а не до первого нажатия."""
    problem = st.session_state.get("upload_error")
    if problem and st.session_state.setdefault("upload_error_page", page) != page:
        forget_problem()
        return None
    return problem


def accept_upload(uploaded) -> None:
    """Открывает загруженный файл один раз.

    После смены раздела Streamlit на каждом клике снова сообщает о том же файле. Без проверки
    меню каждый раз возвращало бы на «Обзор», а демо-файл подменялся бы загруженным."""
    if uploaded is None:
        forget_problem()
        return
    if uploaded.file_id == st.session_state.get("upload_id"):
        return
    forget_problem()
    st.session_state["upload_id"] = uploaded.file_id
    content = uploaded.getvalue()
    try:  # непригодный файл не должен стереть открытый и отметки
        run_analysis(content)
    except DataError as error:
        st.session_state["upload_error"] = f"Файл «{uploaded.name}» не загружен. {error}"
        return
    except Exception as error:  # неожиданный сбой не должен показывать трассировку
        st.session_state["upload_error"] = (
            f"Файл «{uploaded.name}» не удалось проанализировать. Проверьте, что это CSV с "
            f"транзакциями. Техническая информация: {type(error).__name__}: {error}.")
        return
    load_source(uploaded.name, content)


def file_notes(loaded: LoadResult, analysis: Analysis) -> tuple[list[str], list[str]]:
    """Замечания к файлу: чего в анализе нет из-за колонок и всё остальное."""
    absent = [w for w in loaded.warnings if w.startswith("Нет колонок")]
    no_city = any("city" in w for w in absent)  # тогда про города уже сказано
    off = absent + [w for w in analysis.warnings if not (no_city and "городах" in w)]
    return off, [w for w in loaded.warnings if w not in absent]


def account_levels(analysis: Analysis) -> dict[str, str]:
    return dict(zip(analysis.accounts["account"], analysis.accounts["level"]))


def go_to(page: str, **state) -> None:
    """Переход на другую страницу с выбранным счётом или операцией."""
    st.session_state["_go"] = page
    st.session_state.update(state)


def age(days) -> str:
    """Возраст счёта словами; без данных «не указан»."""
    if pd.isna(days) or days < 0:
        return "не указан"
    days = int(days)
    text = f"{days} {plural(days, 'день', 'дня', 'дней')}"
    if days >= 365:
        text += f" ({days // 365} {plural(days // 365, 'год', 'года', 'лет')})"
    return text


def find(table: pd.DataFrame, search: str) -> pd.DataFrame | None:
    """Операции, где номер или счёт содержит любой из введённых кусочков."""
    needles = [n for n in re.split(r"[,;\s]+", search.upper()) if n]
    if not needles:
        return None
    found = pd.Series(False, index=table.index)
    for column in ("transaction_id", "sender_account", "receiver_account"):
        values = table[column].str.upper()
        for needle in needles:
            found |= values.str.contains(needle, regex=False)
    return table[found]


def brief(account: str) -> str:
    """Длинный номер (например, IBAN) в узкой колонке: начало и конец, как на ленте денег."""
    return account if len(account) <= 13 else f"{account[:5]}..{account[-5:]}"


def plain(text: str) -> str:
    """Номер из чужого файла внутри markdown: не курсив, не зачёркивание и не живая ссылка.
    Ссылку Streamlit делает и из экранированного адреса, поэтому его разрывает невидимый знак."""
    text = re.sub(r"([_~])", r"\\\1", text)
    return re.sub(r"(:(?=//)|@|\bwww(?=\.))", "\\1\u200b", text)


# Streamlit переносит текст в ячейке, только если строка выше 64 px: в неё входят три линии.
TALL_ROW = 66


def fit(text: str, limit: int) -> str:
    """Причина для списка: если не влезает, кончается многоточием на границе слова.
    Полный текст всегда есть в карточке, поэтому и длинные номера здесь короткие."""
    text = re.sub(r"\w*\d\w*", lambda number: brief(number[0]), text)
    if len(text) <= limit:
        return text
    return text[:limit].rsplit(" ", 1)[0].rstrip(" ,;:>") + "..."


def picked_row(event) -> int | None:
    """Строка, на которую нажали: подходит любая ячейка."""
    return event.selection.cells[0][0] if event.selection.cells else None


def review_list() -> dict[str, dict]:
    return st.session_state.setdefault("review", {})


def mark_for_review(kind: str, item: str, score: int) -> None:
    review_list().setdefault(item, {
        "тип": kind,
        "объект": item,
        "риск": score,
        "статус": REVIEW_STATUSES[0],
        "комментарий": "",
        "отмечено": f"{datetime.now():%d.%m.%Y %H:%M}",
    })


def case_item(case: Case) -> str:
    return f"Дело {case.number}: {case.title}"


def decisions(cases: list[Case]) -> dict[int, bool]:
    """Решения аналитика по делам: номер -> подтвердилось ли подозрение, в порядке решений.
    Хранятся как статусы списка на проверку, поэтому попадают и в его выгрузку."""
    numbers = {case_item(case): case.number for case in cases}
    return {numbers[item]: row["статус"] == CONFIRMED for item, row in review_list().items()
            if item in numbers and row["статус"] in (CONFIRMED, ORDINARY)}


def decide(case: Case, confirmed: bool) -> None:
    """Повторное нажатие снимает решение."""
    item, status = case_item(case), CONFIRMED if confirmed else ORDINARY
    mark_for_review("дело", item, case.score)
    row = review_list()[item]
    if row["статус"] == status:
        row["статус"] = REVIEW_STATUSES[0]
    else:  # решённое последним стоит в списке последним: по этому порядку считаются совпадения
        row["статус"] = status
        review_list()[item] = review_list().pop(item)
    st.session_state.pop(f"status_{item}", None)
    # порядок в списке сменится, и без этой записи открытым стало бы первое дело
    st.session_state["selected_case"] = case.number


def review_button(kind: str, item: str, score: int, key: str, main: bool = False) -> None:
    if item in review_list():
        st.success("Отмечено. Статус и комментарий можно задать в разделе «Экспорт».")
    else:
        st.button("Отметить для проверки", key=key, icon=":material/flag:", width="stretch",
                  type="primary" if main else "secondary",
                  on_click=mark_for_review, args=(kind, item, score))


RISK_FILLS = {"высокий": ("#ffecea", "#ba1729"), "средний": ("#ffecd9", "#9e4200"),
              "низкий": ("#e6e9eb", "#4c5157")}
MAX_STYLED = 5000  # раскраска длинных таблиц заметно замедляет браузер


def _risk_cell(score) -> str:
    fill, ink = RISK_FILLS[level_of(score)]
    return f"background-color: {fill}; color: {ink}; font-weight: 700"


def show_table(table: pd.DataFrame, **options):
    """Таблица приложения: числа с пробелами, оценки риска на цветном фоне."""
    config = {}
    for name in table.columns:
        if name.endswith("₸"):
            config[name] = st.column_config.NumberColumn(format="localized")
        elif name == "Причины":
            config[name] = st.column_config.TextColumn(width="large")
        elif pd.api.types.is_datetime64_any_dtype(table[name]):
            config[name] = st.column_config.DatetimeColumn(format="DD.MM.YYYY HH:mm")
    config.update(options.pop("column_config", {}))
    scores = [c for c in table.columns if c.lower() in ("риск", "риск счёта", "макс. риск")]
    data = table
    if scores and len(table) <= MAX_STYLED:
        data = table.style.map(_risk_cell, subset=scores)
    return st.dataframe(data, hide_index=True, width="stretch", column_config=config, **options)


def transactions_view(table: pd.DataFrame) -> pd.DataFrame:
    """Операции в виде для показа: русские колонки и причины одной строкой."""
    return pd.DataFrame({
        "Операция": table["transaction_id"],
        "Время": table["timestamp"],
        "Отправитель": table["sender_account"],
        "Получатель": table["receiver_account"],
        "Сумма, ₸": table["amount"].round().astype("int64"),
        "Риск": table["risk_score"],
        "Уровень": table["level"],
        "Причины": table["reasons"].map("; ".join),
    })


def chart(title: str, figure, table: pd.DataFrame, key: str) -> None:
    st.markdown(f"#### {title}")
    st.plotly_chart(figure, width="stretch", config={"displayModeBar": False}, key=key)
    with st.expander("Таблица с цифрами"):
        show_table(table)

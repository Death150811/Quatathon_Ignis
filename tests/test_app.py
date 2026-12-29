"""Все разделы интерфейса открываются без ошибок, отчёты формируются."""

import re
import io
from types import SimpleNamespace

import pandas as pd
import pytest
from pypdf import PdfReader
from streamlit.testing.v1 import AppTest

from conftest import ROOT
from trace_lite.cases import TITLES
from trace_lite.loader import OPTIONAL_COLUMNS, REQUIRED_COLUMNS
from trace_lite.notes import DRAFT_LABEL, account_note
from trace_lite.reporting import account_csv, account_pdf
from trace_lite.summary import by_city, file_facts

from ui import data as data_page
from ui.common import (CONFIRMED, PAGES, accept_upload, age, brief, file_notes, find, fit,
                       load_source, picked_row, plain, run_analysis)
from ui.export import table_csv
from ui.widgets import SHAPES


def open_app():
    app = AppTest.from_file(str(ROOT / "app.py"), default_timeout=60).run()
    app.button(key="demo_main").click().run()
    return app


def open_page(app, page):
    """Переход тем же путём, что и кнопки интерфейса."""
    app.session_state["_go"] = page
    return app.run()


@pytest.mark.parametrize("page", PAGES)
def test_page(page):
    app = open_app()
    open_page(app, page)
    assert not app.exception
    assert not app.error
    assert app.title[0].value == page


def test_same_upload_is_accepted_once(monkeypatch):
    """Браузер сообщает о загруженном файле на каждом клике: повтор не должен уводить на «Обзор»
    и подменять демо-файл."""
    state = {}
    monkeypatch.setattr("ui.common.st", SimpleNamespace(session_state=state))
    content = (ROOT / "site" / "test_transactions.csv").read_bytes()
    own = SimpleNamespace(file_id="1", name="own.csv", getvalue=lambda: content)
    accept_upload(own)
    assert state.pop("_go") == "Обзор" and state["data_name"] == "own.csv"
    accept_upload(own)
    assert "_go" not in state
    load_source("transactions.csv", b"demo")
    state.pop("_go")
    accept_upload(own)
    assert "_go" not in state and state["data_name"] == "transactions.csv"
    accept_upload(SimpleNamespace(file_id="2", name="own.csv", getvalue=lambda: content))
    assert state["data_name"] == "own.csv"


def test_broken_upload_keeps_the_open_file_and_marks(monkeypatch):
    state = {"data": b"good", "data_key": "k", "data_name": "good.csv", "review": {"T1": {}}}
    monkeypatch.setattr("ui.common.st", SimpleNamespace(session_state=state))
    accept_upload(SimpleNamespace(file_id="1", name="bad.csv", getvalue=lambda: b"a,b\n1,2"))
    assert state["data"] == b"good" and state["review"] == {"T1": {}}
    assert "bad.csv" in state["upload_error"] and "_go" not in state


def test_menu_works_after_uploading_own_file():
    app = open_app()
    open_page(app, "Риски")
    content = (ROOT / "site" / "test_transactions.csv").read_bytes()
    app.file_uploader(key="upload").upload("own.csv", content, "text/csv").run()
    assert app.title[0].value == "Обзор" and app.session_state["data_name"] == "own.csv"
    for target in ("Дела", "Риски"):
        open_page(app, target)
        assert app.title[0].value == target and app.session_state["data_name"] == "own.csv"
    app.button(key="demo_side").click().run()
    open_page(app, "Счета")
    assert app.title[0].value == "Счета"
    assert app.session_state["data_name"] == "transactions.csv"


def test_start_page_needs_no_data():
    app = AppTest.from_file(str(ROOT / "app.py"), default_timeout=60).run()
    assert not app.exception and "куда ушли деньги" in app.title[0].value


def test_case_shows_when_the_first_signal_would_appear():
    app = open_app()
    app.session_state["selected_case"] = 4
    open_page(app, "Дела")
    assert not app.exception
    assert any("уже на первом переводе" in s.value for s in app.success)


@pytest.mark.parametrize("view", ["Соседи счёта", "Цепочки и круги", "Группы"])
def test_graph_views(view):
    app = open_app()
    app.session_state["graph_view"] = view
    open_page(app, "Граф")
    assert not app.exception


def test_account_report(real):
    account = real.accounts["account"].iloc[0]
    note = account_note(real, account)
    assert account in note["Кратко"][0] and note["Что проверить"]
    assert account.encode() in account_csv(real, account)
    pdf = account_pdf(real, account)
    text = " ".join(page.extract_text() for page in PdfReader(io.BytesIO(pdf)).pages)
    assert " ".join(DRAFT_LABEL.split()[:3]) in text and account in text


def test_crypto_demo_shows_links():
    app = open_app()
    open_page(app, "Крипто")
    next(b for b in app.button if b.label == "Открыть учебный крипто-файл").click().run()
    open_page(app, "Крипто")  # тестовая среда Streamlit 1.65 после клика забывает раздел
    assert not app.exception and not app.error
    assert any("выдуманы командой" in w.value for w in app.warning)
    assert app.metric[2].value == "6"
    open_page(app, "Дела")
    assert not app.exception
    assert any("крипто-кошельками" in info.value for info in app.info)


def test_labelled_sample_shows_precision_and_recall():
    app = open_app()
    open_page(app, "Методология")
    next(b for b in app.button if b.label.startswith("Открыть размеченный")).click().run()
    assert not app.exception and not app.error
    assert any("precision" in info.value for info in app.info)
    open_page(app, "Методология")
    assert [m.label for m in app.metric[:4]] == [
        "Точность (precision)", "Найдено (recall)", "Пропущено", "Ложных тревог"]
    assert any("придумала команда" in w.value for w in app.warning)


def html_of(app):
    return " ".join(h.proto.body for h in app.get("html"))


def without_columns(*names):
    table = pd.read_csv(ROOT / "data" / "transactions.csv")
    return table.drop(columns=list(names)).to_csv(index=False).encode()


def test_small_helpers():
    assert age(1) == "1 день" and age(1121) == "1121 день (3 года)"
    assert age(float("nan")) == age(-1) == "не указан"
    assert brief("ACC0137") == "ACC0137" and brief("KZ00TEST000000000137") == "KZ00T..00137"
    assert fit("короткая причина", 40) == "короткая причина"
    assert fit("цепочка: KZ00TEST000000000137 > ACC0002", 26) == "цепочка: KZ00T..00137..."
    for cells, row in (([], None), ([(3, "Счёт")], 3)):
        assert picked_row(SimpleNamespace(selection=SimpleNamespace(cells=cells))) == row


def test_search_by_operation_or_account(real):
    table = real.transactions
    assert list(find(table, "t000803")["transaction_id"]) == ["T000803"]
    found = find(table, "ACC0223, ACC0137")
    assert set(found["sender_account"]) | set(found["receiver_account"]) >= {"ACC0223", "ACC0137"}
    assert find(table, "  ") is None and find(table, "нет такого").empty


def test_broken_file_on_the_start_page_explains_itself():
    app = AppTest.from_file(str(ROOT / "app.py"), default_timeout=60).run()
    app.file_uploader(key="upload").upload("bad.csv", b"a,b\n1,2", "text/csv").run()
    assert not app.exception and "куда ушли деньги" in app.title[0].value
    assert "bad.csv" in app.error[0].value and "data" not in app.session_state


def test_upload_error_stays_until_the_page_changes():
    app = open_app()
    open_page(app, "Риски")
    next(b for b in app.button if b.label == "Отметить для проверки").click().run()
    open_page(app, "Риски")  # тестовая среда Streamlit 1.65 после клика забывает раздел
    app.file_uploader(key="upload").upload("bad.csv", b"a,b\n1,2", "text/csv").run()
    assert "отметки на месте" in app.error[0].value
    open_page(app, "Счета")
    assert not app.error and "T000803" in app.session_state["review"]


def test_demo_button_empties_the_uploader():
    """После демо-файла в загрузчике не должно оставаться имя прошлого файла."""
    app = open_app()
    content = (ROOT / "site" / "test_transactions.csv").read_bytes()
    app.file_uploader(key="upload").upload("own.csv", content, "text/csv").run()
    app.button(key="demo_side").click().run()
    assert app.session_state["data_name"] == "transactions.csv"
    assert app.session_state["upload_number"] == 1
    assert app.file_uploader(key="upload_1").value is None


def test_overview_names_the_total_and_missing_columns(real):
    app = open_app()
    total = f"{real.transactions['amount'].sum():,.0f}".replace(",", " ")
    first = app.markdown[0].value.replace("\u00a0", " ").replace("\u202f", " ")
    assert "1000 операций" in first and "205 счетами" in first and total in first

    loaded, analysis = run_analysis(without_columns("city", "channel"))
    off, other = file_notes(loaded, analysis)
    assert len(off) == 1 and "channel" in off[0] and "city" in off[0] and not other


def test_every_csv_column_is_described(real):
    table = data_page.file_columns(real, file_facts(real))
    assert set(table.iloc[:, 0]) == set(REQUIRED_COLUMNS) | set(OPTIONAL_COLUMNS)
    assert len(table) == 8 and not table.iloc[:, 2].eq("нет в файле").any()
    _, analysis = run_analysis(without_columns("city", "sender_account_age_days"))
    absent = data_page.file_columns(analysis, file_facts(analysis)).set_index("Колонка")
    assert list(absent.index[absent.iloc[:, 1] == "нет в файле"]) == [
        "city", "sender_account_age_days"]


def test_summaries_lose_nothing(real):
    facts = file_facts(real)
    for table in (data_page.by_amount(real), data_page.shorten(by_city(real), limit=3)):
        assert table["operations"].sum() == facts["operations"]
        assert table["amount"].sum() == pytest.approx(facts["total"])
        assert table["high"].sum() == facts["high"]
    assert len(data_page.shorten(by_city(real), limit=3)) == 3


def data_page_with(**filters):
    """Фильтры задаём до открытия раздела: так тест одинаков для Streamlit 1.65 и 1.69."""
    app = open_app()
    for key, value in filters.items():
        app.session_state[key] = value
    open_page(app, "Данные")
    shown = next(m.value for m in app.markdown if m.value.startswith("Показано операций"))
    return app, shown


def test_data_page_search_and_filters(real):
    app, shown = data_page_with()
    assert "**1000**" in shown
    assert any("сами по себе высокий риск не дают" in info.value for info in app.info)
    assert "**1**" in data_page_with(data_search="T000803")[1]
    young = real.transactions["sender_account_age_days"].between(0, 29).sum()
    assert f"**{young}**" in data_page_with(data_age=["до 30 дней"])[1]


def test_risk_card_shows_the_sender_account_age(real):
    app = open_app()
    open_page(app, "Риски")
    top = real.by_risk().iloc[0]
    page = html_of(app)
    assert "Возраст счёта отправителя" in page and age(top["sender_account_age_days"]) in page


def test_long_chains_come_first_on_the_graph(real):
    app = open_app()
    app.session_state["graph_view"] = "Цепочки и круги"
    open_page(app, "Граф")
    options = app.selectbox(key="route").options
    longest = max(real.chains, key=lambda c: c.hops)
    assert options[0].startswith("Цепочка") and options[0].count(" > ") == longest.hops


def test_every_kind_of_case_has_a_drawing():
    drawn_by_hand = {"threshold", "travel"}
    assert set(TITLES) <= set(SHAPES) | drawn_by_hand


def test_marks_keep_status_and_comment():
    app = open_app()
    open_page(app, "Риски")
    next(b for b in app.button if b.label == "Отметить для проверки").click().run()
    open_page(app, "Экспорт")
    app.text_input(key="note_T000803").set_value("позвонить клиенту")
    app.selectbox(key="status_T000803").set_value("проверено: вопросов нет")
    open_page(app, "Обзор")  # сразу в другой раздел, не дожидаясь перерисовки
    open_page(app, "Экспорт")
    row = app.session_state["review"]["T000803"]
    assert (row["статус"], row["комментарий"]) == ("проверено: вопросов нет", "позвонить клиенту")
    assert app.text_input(key="note_T000803").value == "позвонить клиенту"
    app.button(key="drop_T000803").click().run()
    assert not app.session_state["review"]


def test_decisions_reorder_cases_and_teach_the_helper():
    app = open_app()
    open_page(app, "Дела")

    def press(key, stays):
        app.session_state["_go"] = "Дела"  # проверка в Streamlit 1.65 сама раздел не помнит
        app.button(key=key).click().run()
        assert app.session_state["selected_case"] == stays and not app.exception

    def status(item):
        return app.session_state["review"][item]["статус"]

    press("decide_1_True", 1)
    assert status("Дело 1: Раздробили и собрали") == CONFIRMED
    press("next_case", 4)
    chain = "Дело 4: Цепочка посредников"
    press("decide_4_False", 4)  # порядок дел меняется, а открытым остаётся то же дело
    press("decide_4_False", 4)  # повторное нажатие снимает решение
    assert status(chain) == "на проверке"
    press("decide_4_True", 4)
    assert status(chain) == status("Дело 1: Раздробили и собрали") == CONFIRMED
    app.session_state["asked"] = "Какое дело открыть дальше?"
    open_page(app, "Помощник")
    assert "Похоже на дело 4, где подозрение подтвердилось" in texts(app)
    open_page(app, "Обзор")
    assert "Похоже на дело 4" in html_of(app)
    open_page(app, "Экспорт")
    assert app.selectbox(key="status_Дело 4: Цепочка посредников").value == CONFIRMED


def test_marks_are_kept_for_every_file(monkeypatch):
    state = {}
    monkeypatch.setattr("ui.common.st", SimpleNamespace(session_state=state))
    load_source("a.csv", b"a")
    state["review"]["T1"] = {"комментарий": "позвонить"}
    load_source("b.csv", b"b")
    assert state["review"] == {}
    load_source("a.csv", b"a")
    assert state["review"] == {"T1": {"комментарий": "позвонить"}}


def test_numbers_from_a_file_do_not_become_markup():
    assert plain("_a_ ~b~") == r"\_a\_ \~b\~"
    assert not re.search(r"://|www\.", plain("http://x.kz и www.x.kz"))
    assert plain("ACC0188 за 18:20") == "ACC0188 за 18:20"


def test_empty_cells_stay_empty_in_downloads():
    text = table_csv(pd.DataFrame({"a": ["", "=1", "x"], "b": [1, 2, 3]})).decode("utf-8-sig")
    assert text.splitlines() == ["a,b", ",1", "'=1,2", "x,3"]


def texts(app):
    return " ".join(m.value for m in app.markdown)


def test_forecast_page_answers_how_much_time_is_left():
    app = open_app()
    open_page(app, "Прогноз")
    assert app.metric[0].value == "5 172 200 ₸"  # звонок через 30 минут
    assert any("21 из 28" in h.value for h in app.header)
    app.slider(key="call_minutes").set_value(120).run()
    assert not app.exception


def test_overview_leads_to_forecast():
    app = open_app()
    assert "35% за 30 минут" in html_of(app)
    app.button(key="hurry_open").click().run()
    assert not app.exception


def test_case_page_shows_forecast_for_the_next_transfer():
    app = open_app()
    open_page(app, "Дела")
    assert "Следующий перевод обычно уходит через" in texts(app)


@pytest.mark.parametrize("question, words", [
    ("Подозрительные переводы ночью больше 100 тысяч", "2 операции"),
    ("Куда ушли деньги с ACC0207?", "ACC0207"),
    ("Почему T000181?", "T000181"),
    ("Цепочки", "цепочка"),
    ("Сколько времени на звонок?", "«Прогноз»"),
    ("покажи котиков", "пока не понимаю"),
])
def test_helper_page(question, words):
    app = open_app()
    app.session_state["asked"] = question
    open_page(app, "Помощник")
    assert not app.exception
    assert words.lower() in (texts(app) + html_of(app)).lower()

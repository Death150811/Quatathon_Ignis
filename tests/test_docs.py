"""Цифры в документах и на экране должны совпадать с расчётами."""

import json
import re
import sys

import pytest
from conftest import ROOT

from trace_lite.cases import build_cases
from trace_lite.context import Context, money
from trace_lite.notes import ETHICS
from trace_lite.rules import RULES
from trace_lite.scoring import HIGH, MEDIUM, noisy_or, round_score

sys.path.insert(0, str(ROOT / "scripts"))

DOCUMENTS = ("README.md", "docs/methodology.md", "docs/data.md",
             "docs/benchmark.md", "docs/replay.md", "docs/learning.md")
SCREENSHOTS = ROOT / "docs" / "img"


def plain(text: str) -> str:
    """Обычные пробелы вместо неразрывных и переносов строк."""
    return re.sub(r"\s+", " ", text)


def read(name: str) -> str:
    return plain((ROOT / name).read_text(encoding="utf-8"))


def benchmark() -> dict[str, float]:
    text = read("docs/benchmark.md")
    recall, alarms, precision = re.findall(r"\*\*([\d.]+)%\*\*", text)[:3]
    operations = int(re.search(r"операций: (\d+)", text)[1])
    return {"recall": recall, "alarms": alarms, "precision": precision, "operations": operations}


def pdf_pages() -> list[str]:
    pypdf = pytest.importorskip("pypdf")
    reader = pypdf.PdfReader(ROOT / "docs" / "report.pdf")
    return [plain(page.extract_text()) for page in reader.pages]


def fired(analysis, rule: str) -> list[str]:
    return [tid for tid, signals in analysis.signals.items()
            if any(s.rule == rule for s in signals)]


# --- README и методология -------------------------------------------------------------


@pytest.mark.parametrize("name", ["README.md", "docs/methodology.md"])
def test_documents_quote_the_benchmark(name):
    numbers, text = benchmark(), read(name).lower()
    assert f"найдено {numbers['recall']}%" in text
    assert f"ложных тревог {numbers['alarms'].replace('.', ',')}%" in text
    assert f"точность {numbers['precision']}%" in text


def test_readme_quotes_the_weak_spots():
    report, text = read("docs/benchmark.md"), read("README.md")
    few = re.search(r"сбор всего от трёх отправителей \| (\d+)%", report)[1]
    person = re.search(r"крупный перевод человеку \(долг, машина\) \| ([\d.]+)%", report)[1]
    assert f"от трёх отправителей найден в {few}% случаев" in text
    assert f"получает ложную тревогу в {float(person):.0f}%" in text
    assert f"{benchmark()['operations']:,}".replace(",", " ") + " операций" in text


def test_documents_quote_the_learning_check():
    report = (ROOT / "docs" / "learning.md").read_text(encoding="utf-8")
    usual, taught, careless = (row[1] for row in re.findall(
        r"^\| [^|]+ \| (\d+,\d) \| (\d+,\d) \| (\d+,\d) \|$", report, re.M))
    files, worse = re.search(r"из (\d+), больше в (\d+)\.", report).groups()
    texts = {name: " ".join(read(name).split()).replace("**", "").replace('" "', "")
             for name in ("README.md", "docs/methodology.md")}
    method = json.loads(read("site/content.json"))["method"]["learning"]
    texts["site"] = re.sub("<[^>]+>", "", method)
    texts["PDF"] = " ".join(" ".join(pdf_pages()).split())
    for name, text in texts.items():
        assert re.search(rf"{taught} лишнего дела вместо {usual}", text), name
        assert f"На {files} с" in text or f"на {files} с" in text, name
    for name in ("docs/methodology.md", "site"):
        assert careless in texts[name] and f"В {worse} файлах из {files} стало хуже" in texts[name]


def test_method_page_quotes_the_benchmark_and_the_replay():
    from ui.methodology import CHECKS

    numbers = benchmark()
    assert CHECKS[0][1] == f"{numbers['recall']}%"
    assert f"{float(numbers['alarms']):.1f}%".replace(".", ",") in CHECKS[0][0]
    assert f"**{CHECKS[1][1]}** дел" in read("docs/replay.md")


def test_readme_quotes_the_demo_file(real):
    text, table = read("README.md"), real.transactions
    score = table["risk_score"]
    cases = build_cases(real)
    several = sum(len(case.tids) > 1 for case in cases)
    millions = f"{table['amount'].sum() / 1e6:.1f}".replace(".", ",")
    assert f"{len(table)} операций, {len(real.accounts)} счетов, {millions} млн ₸" in text
    assert (f"{(score >= HIGH).sum()} операция с оценкой {HIGH} и выше, "
            f"{score.between(MEDIUM, HIGH - 1).sum()} от {MEDIUM} до {HIGH - 1}, "
            f"{(score < MEDIUM).sum()} ниже {MEDIUM}") in text
    assert f"собран в {len(cases)} дел. В {several} из них несколько переводов" in text
    assert f"Всего {len(RULES)} признаков" in text


def test_readme_route_matches_the_analysis(real):
    text, first = read("README.md"), build_cases(real)[0]
    minutes = int((first.end - first.start).total_seconds() // 60)
    assert f"{money(first.amount)} раздробили по счетам и за {minutes} минут" in text
    chain = max((c for c in real.chains if c.hops >= 3), key=lambda c: (c.hops, c.amount))
    minutes = int(chain.duration.total_seconds() // 60)
    assert len(chain.accounts) == 6
    assert f"{money(chain.amount)} прошли через шесть счетов за {minutes} минуты" in text
    signals = real.signals["T000181"]
    without = round_score(noisy_or(s.contribution for s in signals
                                   if s.rule != "impossible_travel"))
    score = int(real.transactions.set_index("transaction_id").loc["T000181", "risk_score"])
    assert f"была бы {without}, с ним {score}" in text


def test_methodology_lists_every_rule_with_its_weight(real_loaded):
    text = (ROOT / "docs" / "methodology.md").read_text(encoding="utf-8")
    rows = dict(re.findall(r"^\| ([^|]+?)(?: \(свой\))? \| (0,\d\d) \|", text, re.M))
    assert rows == {r.title: f"{r.weight:.2f}".replace(".", ",") for r in RULES.values()}
    own = {title for title in rows if f"| {title} (свой) |" in text}
    assert own == {r.title for r in RULES.values() if r.own}
    assert f"Всего {len(RULES)} признаков, из них {len(own)} собственных" in plain(text)
    assert f"это {money(Context(real_loaded.df).big)}" in plain(text)


# --- отчёты, созданные скриптами ------------------------------------------------------


def test_data_analysis_is_fresh(tmp_path, monkeypatch):
    import analyze_dataset

    target = tmp_path / "report.md"
    monkeypatch.setattr(analyze_dataset, "TARGET", target)
    monkeypatch.setattr(sys, "argv", ["analyze_dataset.py"])
    assert analyze_dataset.main() == 0
    committed = (ROOT / "docs" / "data.md").read_text(encoding="utf-8")
    assert target.read_text(encoding="utf-8") == committed, \
        "Отчёт устарел: запустите python scripts/analyze_dataset.py"


def test_replay_is_about_the_same_cases(real):
    text = (ROOT / "docs" / "replay.md").read_text(encoding="utf-8")
    high = int((real.transactions["risk_score"] >= HIGH).sum())
    assert f"| высокий риск по всему файлу | {high} |" in text
    rows = re.findall(r"^\| (\d+) \| ([^|]+) \| (\d+) \| \d+ \|", text, re.M)
    assert [(int(n), title, int(size)) for n, title, size in rows] == [
        (c.number, c.title, len(c.tids)) for c in build_cases(real) if len(c.tids) > 1]


# --- PDF ------------------------------------------------------------------------------


def test_pdf_has_all_required_sections():
    pages = pdf_pages()
    text = " ".join(pages)
    assert len(pages) <= 5
    for section in ("Задача", "Решение", "Как считается оценка", "Собственный признак",
                    "Что нашли в файле организаторов", "Как мы это проверяли",
                    "Где система может ошибаться", "Этика", "Две версии и запуск",
                    "Внешние компоненты и ИИ", "Claude Code", "Команда и роли"):
        assert section in text, section
    assert ETHICS in text


def test_pdf_numbers_match_the_analysis(real):
    text, numbers = " ".join(pdf_pages()), benchmark()
    score = real.transactions.set_index("transaction_id")["risk_score"]
    cases = build_cases(real)
    for rule in RULES.values():
        hits = fired(real, rule.id)
        assert f"{len(hits)} / {(score[hits] >= HIGH).sum()}" in text, rule.title
    assert f"Оценку {HIGH} и выше получила {(score >= HIGH).sum()} операция" in text
    assert f"всего дел: {len(cases)}" in text and cases[0].summary.replace("₸", "тенге") in text
    for value in (f"{numbers['recall']}%", f"{numbers['alarms'].replace('.', ',')}%",
                  f"{numbers['precision']}%"):
        assert value in text


# --- снимки и формулировки ------------------------------------------------------------


def test_screenshots_exist_and_none_is_forgotten():
    used = set(re.findall(r"docs/img/([\w.-]+)",
                          (ROOT / "README.md").read_text(encoding="utf-8")))
    script = (ROOT / "scripts" / "build_report.py").read_text(encoding="utf-8")
    used |= set(re.findall(r'shot\("([\w.-]+)"', script))
    assert used == {path.name for path in SCREENSHOTS.iterdir()}


@pytest.mark.parametrize("name", DOCUMENTS)
def test_links_between_documents_work(name):
    folder = (ROOT / name).parent
    text = (ROOT / name).read_text(encoding="utf-8")
    for link in re.findall(r"\]\((?!https?:)([^)#]+)\)", text):
        assert (folder / link).exists(), link


@pytest.mark.parametrize("name", [*DOCUMENTS, "PDF"])
def test_documents_do_not_accuse(name):
    text = (" ".join(pdf_pages()) if name == "PDF" else read(name)).lower()
    for phrase in ("обнаружили мошен", "обнаружено мошен", "нашли мошен", "выявили мошен",
                   "мошенник", "преступник"):
        assert phrase not in text, phrase
    assert "виновен" not in re.sub('["«]виновен["»]', "", text)


@pytest.mark.parametrize("name", ["README.md", "docs/methodology.md"])
def test_documents_quote_the_forecast(name, real):
    from trace_lite.forecast import Arrival, not_arrived, overview, still_there

    text, data = " ".join(read(name).split()), overview(real)
    left = still_there(data["curves"]["high"]["steps"], 30)
    arrivals = [Arrival(**a) for rows in json.loads(read("site/demo/arrival.json")).values()
                for a in rows]
    total, (saved, _) = sum(a.amount for a in arrivals), not_arrived(arrivals, 30)
    assert f"{data['hits']} из {data['stops']}" in text
    if name == "README.md":
        assert f"уходит {1 - left:.0%} крупных" in text
        assert f"{saved / 1e6:.1f} из {total / 1e6:.1f} млн".replace(".", ",") in text
        return
    assert f"остаётся {left:.0%}" in text
    assert f"{saved:,.0f} из {total:,.0f} ₸".replace(",", " ") in text

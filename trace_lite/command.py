"""Помощник: вопрос обычными словами -> отбор по файлу и ответ с цифрами.

Не языковая модель, а разбор по словарю: работает без интернета, ничего не придумывает и всегда
показывает, как понял вопрос и каких слов не понял. Словарь WORDS общий с сайтом: туда он уходит
через content.json, а site/command.js повторяет этот же разбор (сверяет tests/test_command.py).
"""

from __future__ import annotations

import re
from collections.abc import Mapping
from dataclasses import dataclass, field

import pandas as pd

from .cases import KINDS, build_cases
from .context import money, plural
from .engine import Analysis
from .learning import advice_text
from .rules import YOUNG_DAYS
from .scoring import HIGH, MEDIUM
from .summary import CHANNELS

# Русские буквы не входят в \w и \b у JavaScript, поэтому границы слов заданы явно.
START, END = "(?<![а-яa-z0-9])", "(?![а-яa-z0-9])"
UNIT = "(тысяч[аиу]?|тыс\\.?|млн\\.?|миллион[а-я]*|[кт](?![а-я]))?"
NUMBER = "(\\d[\\d ]*(?:[.,]\\d+)?) ?" + UNIT + " ?(₸|тенге|тг)?"
MORE, LESS = "(?:больше|более|свыше|выше|дороже|крупнее|от)", "(?:меньше|менее|ниже|дешевле|до)"
MONTHS = ["январ", "феврал", "март", "апрел", "ма[йя]", "июн", "июл", "август", "сентябр",
          "октябр", "ноябр", "декабр"]

WORDS = {
    "intent": [
        ["why", "почему|за что|объясни[а-я]*|причин[а-я]*"],
        ["money", "куда|откуда|где деньги|где сейчас"],
        ["next", "(?:что|какое дело) (?:проверить|открыть|делать) дальше|дальше|"
                 "следующ[а-я]* дел[а-я]*"],
        ["check", "что проверить|что делать|проверить"],
        ["innocent", "обычн[а-я]+ объяснени[а-я]*|невинн[а-я]*|оправдани[а-я]*"],
        ["start", "с чего начать|с кого начать|что важнее|главн[а-я]*|"
                  "перв(?:ым|ой|ую|ое) дел[а-я]*"],
        ["forecast", "прогноз[а-я]*|сколько времени|сколько минут|успе(?:ть|ем|ю|ет|ют)|"
                     "врем(?:я|ени) реакции|когда уйдут|как быстро"],
        ["method", "точност[а-я]*|ошиб[а-я]*|ложн[а-я]*|доверя[а-я]*|как счита[а-я]*|"
                   "как работа[а-я]*|методолог[а-я]*"],
        ["help", "помощь|что умеешь|что ты умеешь|помоги|примеры"],
    ],
    "hours": [["ночью, 0:00-5:59", "ночью|ночь|ночи|ночн[а-я]*", 0, 6],
              ["утром, 6:00-11:59", "утром|утр[оа]|утренн[а-я]*", 6, 12],
              ["днём, 12:00-17:59", "днем|дневн[а-я]*", 12, 18],
              ["вечером, 18:00-23:59", "вечером|вечер[а-я]*", 18, 24]],
    "days": [["в выходные", "выходн[а-я]*|в субботу|в воскресенье", [5, 6]],
             ["в будни", "будни[а-я]*|рабоч[а-я]+ дн[а-я]*", [0, 1, 2, 3, 4]]],
    "risk": [["высокий риск, от 70", "высок[а-я]+ риск[а-я]*|высокорисков[а-я]*|подозрительн[а-я]*"
                                     "|опасн[а-я]*|рисков[а-я]*", HIGH, 100],
             ["средний риск, 40-69", "средн[а-я]+ риск[а-я]*", MEDIUM, HIGH - 1],
             ["низкий риск, до 39", "низк[а-я]+ риск[а-я]*|обычн[а-я]*|безопасн[а-я]*",
              0, MEDIUM - 1]],
    "channel": [["atm", "банкомат[а-я]*"], ["card", "карт(?:а|ы|е|у|ой|ам|ами)|по карте"],
                ["web", "сайт[а-я]*|веб|браузер[а-я]*"],
                ["mobile", "приложени[а-я]*|мобильн[а-я]*|телефон[а-я]*"]],
    "kind": [["split_merge", "раздроб[а-я]*|дроб[а-я]*"], ["cycle", "по кругу|круг[а-я]*"],
             ["collector", "сбор[а-я]*|собира[а-я]*"], ["chain", "цепоч[а-я]*"],
             ["series", "раздач[а-я]*|разосла[а-я]*|рассыл[а-я]*"],
             ["threshold", "порог[а-я]*"],
             ["travel", "далек[а-я]*|перемещени[а-я]*|две точки"]],
    "role": [["Посредник", "посредник[а-я]*|дроп[а-я]*|мул[а-я]*"],
             ["Сборщик", "сборщик[а-я]*"], ["Источник", "источник[а-я]*"]],
    "young": "нов(?:ые|ых|ый|ого|ым) счет[а-я]*|молод[а-я]+ счет[а-я]*|недавно открыт[а-я]*",
    "accounts": "счет(?:а|ов|ам|ами|ах)|клиент[а-я]*|кто",
    "cases": "дел(?:а|ах|ам)?|схем[а-я]*",
    "largest": "сам[а-я]+ (?:крупн|больш)[а-я]*|крупн[а-я]*|больш(?:ие|их|ая|ой)|топ",
    "stop": "покажи[а-я]*|найди[а-я]*|выведи|откр(?:ой|ыть|ывать)|дай|мне|все|всего|есть|ли|"
            "какие|какой|какая|какую|какое|сколько|что|чем|где|когда|и|а|в|во|на|с|со|из|от|до|по|за|у|о|об|к|для|"
            "был[аои]?|были|это|эти|этот|со|не|же|бы|операци[а-я]*|перевод[а-я]*|платеж[а-я]*|"
            "транзакц[а-я]*|счет[а-я]*|сумм[а-я]*|деньг[а-я]*|денег|ушл[а-я]*|ушел|уходи[а-я]*|"
            "пришл[а-я]*|через|город[а-я]*|канал[а-я]*|риск[а-я]*|оценк[а-я]*|список|самые|самых|"
            "число|количеств[а-я]*|объем[а-я]*|тенге|там|тут|сейчас|нужно|надо|можно|файл[а-я]*|"
            "отправ[а-я]*|получ[а-я]*|звон[а-я]*|позвонить|перв[а-я]*|такая|такой|такие|только|который|которые|которых|времени",
    "months": MONTHS, "young_days": YOUNG_DAYS,
    "parts": {"MORE": MORE, "LESS": LESS, "NUMBER": NUMBER},
}
EXAMPLES = ["Подозрительные переводы ночью больше 100 тысяч", "Куда ушли деньги с ACC0207?",
            "Почему T000181?", "Цепочки", "Самые крупные переводы в Астане",
            "Сколько времени на звонок?", "Какое дело открыть дальше?"]


@dataclass
class Reply:
    view: str  # operations, accounts, cases, account, operation, case, forecast, method, help
    text: str = ""
    understood: list[str] = field(default_factory=list)
    unknown: list[str] = field(default_factory=list)
    ids: list = field(default_factory=list)  # операции, счета или номера дел
    question: str = ""  # какой вопрос о счёте задан


def word(pattern: str) -> str:
    return f"{START}(?:{pattern}){END}"


def _value(digits: str, unit: str | None) -> float:
    number = float(digits.replace(" ", "").replace(",", "."))
    unit = unit or ""
    return number * (1e6 if unit.startswith("м") else 1e3 if unit[:1] in ("т", "к") else 1)


def _month(name: str) -> int:
    return int(name) if name.isdigit() else 1 + next(
        i for i, month in enumerate(MONTHS) if re.fullmatch(month, name))


def city_stem(city: str) -> str:
    """«в Алматы», «из Астаны», «в Караганде»: у названия отбрасывается окончание."""
    name = city.lower().replace("ё", "е")
    return re.escape(re.sub(r"[аеиоуыэюяйь]$", "", name)) + "[а-я]{0,3}"


class _Text:
    """Вопрос, из которого по очереди вынимаются понятые слова."""

    def __init__(self, text: str):
        self.left = " " + re.sub(r"\s+", " ", text.lower().replace("ё", "е")).strip() + " "

    def take(self, pattern: str) -> re.Match | None:
        found = re.search(pattern, self.left)
        if found:
            self.left = self.left[:found.start()] + " " + self.left[found.end():]
        return found


def parse(text: str, tids: set[str], accounts: set[str], cities: list[str]) -> dict:
    """Условия, которые удалось понять. Значения уже в единицах файла."""
    rest, got = _Text(text), {"understood": [], "ids": [], "accounts": []}
    _names(rest, got, tids, accounts)
    if found := rest.take(START + "дел[а-я]* ?(?:№|номер)? ?(\\d+)" + END):
        got["case"] = int(found[1])
    _pick(rest, got, "intent")
    if rest.take(word(WORDS["young"])):
        got["young"] = YOUNG_DAYS
        got["understood"].append(f"счёт отправителя моложе {YOUNG_DAYS} дней")
    _risk(rest, got)
    _hours_between(rest, got)
    _dates(rest, got)
    _amounts(rest, got)
    _parts_of_time(rest, got)
    for city in cities:
        if rest.take(f"{START}(?:в |из |город[а-я]* )?{city_stem(city)}{END}"):
            got["city"] = city
            got["understood"].append(f"город {city}")
            break
    for key in ("role", "kind", "channel"):
        _pick(rest, got, key)
    if "channel" in got:
        got["understood"].append(f"канал: {CHANNELS[got['channel']]}")
    if "role" in got:
        got["understood"].append(f"роль: {got['role'].lower()}")
    if found := rest.take(f"{START}(?:топ|перв(?:ые|ых)|(?=\\d+ сам)) ?(\\d+){END}"):
        got["limit"], got["largest"] = int(found[1]), True
    for key, name in (("largest", "largest"), ("cases", "cases"), ("accounts", "of_accounts")):
        if rest.take(word(WORDS[key])):
            got[name] = True
    while rest.take(word(WORDS["stop"])):
        pass
    got["unknown"] = re.findall(r"[a-zа-я0-9][a-zа-я0-9\-_.]*", rest.left)
    return got


def _pick(rest: _Text, got: dict, key: str) -> None:
    for value, pattern in WORDS[key]:
        if rest.take(word(pattern)):
            got[key] = value
            return


SIDES = {"от": "sender", "с": "sender", "со": "sender", "из": "sender",
         "на": "receiver", "к": "receiver"}


def _names(rest: _Text, got: dict, tids: set[str], accounts: set[str]) -> None:
    """Номера операций и счетов, которые есть в файле."""
    known = {x.lower(): x for x in sorted(tids | accounts)}
    for token in re.findall(r"[a-zа-я0-9_\-]+", rest.left):
        if token not in known or not re.search(r"\d", token):
            continue
        side = rest.take(f"{START}(?:(от|с|со|из|на|к) )?{re.escape(token)}{END}")
        if known[token] in tids:
            got["ids"].append(known[token])
        else:
            got["accounts"].append((known[token], SIDES.get(side[1] if side else None, "")))


def _risk(rest: _Text, got: dict) -> None:
    for title, pattern, low, high in WORDS["risk"]:
        if rest.take(word(pattern)):
            got["risk"] = (low, high)
            got["understood"].append(title)
            break
    if found := rest.take(f"{START}(?:риск|оценк)[а-я]* ?({MORE}|{LESS}) (\\d+){END}"):
        edge, up = int(found[2]), re.fullmatch(MORE, found[1])
        got["risk"] = (edge, 100) if up else (0, edge)
        got["understood"].append(f"оценка {'от' if up else 'до'} {edge}")


def _hours_between(rest: _Text, got: dict) -> None:
    found = rest.take(f"{START}с (\\d\\d?)(?::00)? до (\\d\\d?)(?::00)? ?"
                      f"(?:час[а-я]*|утра|ночи)?{END}(?! ?(?:тыс|млн|₸))")
    if found:
        got["hours"] = (int(found[1]), int(found[2]))
        got["understood"].append(f"время с {int(found[1])}:00 до {int(found[2])}:00")


def _dates(rest: _Text, got: dict) -> None:
    dates, months = [], "|".join(MONTHS)
    if found := rest.take(f"{START}(?:с|от) (\\d\\d?) (?:по|до) (\\d\\d?) ({months})[а-я]*{END}"):
        dates = [(_month(found[3]), int(found[1])), (_month(found[3]), int(found[2]))]
    while found := (rest.take(f"{START}(\\d\\d?)\\.(\\d\\d)(?:\\.\\d{{2,4}})?{END}")
                    or rest.take(f"{START}(\\d\\d?) ({months})[а-я]*{END}")):
        dates.append((_month(found[2]), int(found[1])))
    if dates:
        first, last = min(dates), max(dates)
        got["dates"] = (first, last)
        got["understood"].append(f"{first[1]:02d}.{first[0]:02d}" + (
            f" - {last[1]:02d}.{last[0]:02d}" if first != last else ""))


def _parts_of_time(rest: _Text, got: dict) -> None:
    for title, pattern, low, high in WORDS["hours"]:
        if "hours" not in got and rest.take(word(pattern)):
            got["hours"] = (low, high)
            got["understood"].append(title)
    for title, pattern, days in WORDS["days"]:
        if "days" not in got and rest.take(word(pattern)):
            got["days"] = days
            got["understood"].append(title)


def _amounts(rest: _Text, got: dict) -> None:
    low = high = None
    if found := rest.take(f"{START}(?:от|между) {NUMBER} (?:до|и) {NUMBER}{END}"):
        unit = found[2] or found[5]  # «от 100 до 300 тысяч»
        low, high = _value(found[1], unit), _value(found[4], found[5])
    else:
        # Без единицы суммой считается только большое число: «больше 80» не про деньги.
        for pattern, side in ((MORE, "low"), (LESS, "high")):
            found = rest.take(f"{START}{pattern} (?:чем |на )?(?={NUMBER})(?:\\d{{4,}}|\\d[\\d ]*"
                              f"(?:[.,]\\d+)? ?(?:тыс|млн|миллион|к{END}|т{END}|₸|тенге|тг)|"
                              f"\\d{{1,3}}(?: \\d{{3}})+)[а-я.]*(?: ?(?:₸|тенге|тг))?{END}")
            if found and side == "low":
                low = _value(found[1], found[2])
            elif found:
                high = _value(found[1], found[2])
    if low is not None:
        got["low"] = low
        got["understood"].append(f"сумма от {money(low)}")
    if high is not None:
        got["high"] = high
        got["understood"].append(f"сумма до {money(high)}")


def _operations(n: int) -> str:
    return f"{n} {plural(n, 'операция', 'операции', 'операций')}"


def reply(analysis: Analysis, text: str, decided: Mapping[int, bool] | None = None) -> Reply:
    """Ответ на вопрос об открытом файле. decided: решения аналитика по делам."""
    table = analysis.transactions
    cities = sorted(set(table["city"]) - {""}, key=lambda c: (-len(c), c))
    got = parse(text, set(table["transaction_id"]), set(analysis.accounts["account"]), cities)
    answer = _reply(analysis, got, decided or {})
    answer.understood = got["understood"] + answer.understood
    answer.unknown = got["unknown"]
    return answer


def _reply(analysis: Analysis, got: dict, decided: Mapping[int, bool]) -> Reply:
    cases = build_cases(analysis)
    asked, filters = got.get("intent"), {"low", "high", "risk", "hours", "dates", "days", "city",
                                         "channel", "young", "largest"} & set(got)
    if got["ids"]:
        tid = got["ids"][0]
        row = analysis.transactions.set_index("transaction_id").loc[tid]
        return Reply("operation", f"{tid}: {money(row['amount'])}, оценка {row['risk_score']}. "
                     f"{row['reasons'][0][0].upper()}{row['reasons'][0][1:]}.", [f"операция {tid}"],
                     ids=[tid])
    if "case" in got:
        if 1 <= got["case"] <= len(cases):
            case = cases[got["case"] - 1]
            return Reply("case", f"{case.summary}. {case.check}", [f"дело {case.number}"],
                         ids=[case.number])
        return Reply("cases", f"Дела {got['case']} нет: в файле {len(cases)}.",
                     ids=[c.number for c in cases])
    if got["accounts"] and not filters:
        name = got["accounts"][0][0]
        row = analysis.accounts.set_index("account").loc[name]
        return Reply("account",
                     f"{name}: оценка {row['risk_score']}, роль {row['role'].lower()}. "
                     f"Получено {money(row['received_sum'])}, отправлено {money(row['sent_sum'])}.",
                     [f"счёт {name}"], ids=[name],
                     question=asked if asked in ("why", "money", "check", "innocent") else "why")
    if asked in ("forecast", "method", "help") and not filters:
        return Reply(asked)
    if not filters and not {"kind", "role"} & set(got) and (
            asked == "next" or asked == "start" and decided):
        text, order = advice_text(analysis, decided)
        return Reply("cases", text, ids=order)
    if "kind" in got or not filters and "role" not in got and (
            "cases" in got or asked in ("start", "check")):
        found = [c for c in cases if got.get("kind", c.kind) == c.kind]
        title = [dict((k, t) for k, t, _ in KINDS)[got["kind"]].lower()] if "kind" in got else []
        total = sum(c.amount for c in found)
        return Reply("cases", f"{len(found)} {plural(len(found), 'дело', 'дела', 'дел')} на "
                     f"{money(total)}. Сверху самые серьёзные." if found
                     else "Таких дел в файле нет.", [f"вид схемы: {t}" for t in title],
                     ids=[c.number for c in found])
    if "role" in got or "of_accounts" in got and not filters - {"risk", "largest"}:
        return _accounts(analysis, got)
    if not filters:
        return Reply("help")
    return _rows(analysis, got)


def _accounts(analysis: Analysis, got: dict) -> Reply:
    table = analysis.accounts
    low, high = got.get("risk", (0, 100))
    table = table[table["risk_score"].between(low, high)]
    if "role" in got:
        table = table[table["role"] == got["role"]]
    found = list(table["account"])[:got.get("limit")]
    return Reply("accounts", f"{len(found)} {plural(len(found), 'счёт', 'счёта', 'счетов')}. "
                 "Сверху самая высокая оценка." if found else "Таких счетов в файле нет.",
                 ids=found)


def _rows(analysis: Analysis, got: dict) -> Reply:
    table = analysis.transactions
    keep = pd.Series(True, index=table.index)
    when, notes = table["timestamp"], []
    if "low" in got:
        keep &= table["amount"] >= got["low"]
    if "high" in got:
        keep &= table["amount"] <= got["high"]
    if "risk" in got:
        keep &= table["risk_score"].between(*got["risk"])
    if "hours" in got:
        start, stop = got["hours"]
        hour = when.dt.hour
        keep &= ((hour >= start) & (hour < stop) if start < stop
                 else (hour >= start) | (hour < stop))
    if "days" in got:
        keep &= when.dt.dayofweek.isin(got["days"])
    if "dates" in got:
        first, last = got["dates"]
        day = when.dt.month * 100 + when.dt.day
        keep &= day.between(first[0] * 100 + first[1], last[0] * 100 + last[1])
    if "city" in got:
        keep &= table["city"] == got["city"]
    if "channel" in got:
        keep &= table["channel"] == got["channel"]
    if "young" in got:
        keep &= table["sender_account_age_days"].between(0, got["young"] - 1)
    for name, side in got["accounts"]:
        sent, came = table["sender_account"] == name, table["receiver_account"] == name
        keep &= sent if side == "sender" else came if side == "receiver" else sent | came
        notes.append({"sender": f"от {name}", "receiver": f"на {name}", "": f"счёт {name}"}[side])
    order = ["amount", "risk_score"] if "largest" in got else ["risk_score", "amount"]
    rows = table[keep].sort_values([*order, "transaction_id"], ascending=[False, False, True])
    if "largest" in got:
        notes.append("сначала крупные")
    if "limit" in got:
        rows = rows.head(got["limit"])
        notes.append(f"первые {got['limit']}")
    if not len(rows):
        return Reply("operations", "Таких операций в файле нет.", notes)
    risky = int((rows["risk_score"] >= HIGH).sum())
    return Reply("operations", f"{_operations(len(rows))} на {money(rows['amount'].sum())}. "
                 f"Высокий риск у {risky}.", notes, ids=list(rows["transaction_id"]))

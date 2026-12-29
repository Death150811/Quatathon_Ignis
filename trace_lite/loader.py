"""Загрузка и проверка CSV с транзакциями."""

from __future__ import annotations

import csv
import io
import re
from dataclasses import dataclass, field
from pathlib import Path

import pandas as pd

REQUIRED_COLUMNS = [
    "transaction_id",
    "timestamp",
    "sender_account",
    "receiver_account",
    "amount",
]
# Без этих колонок анализ работает, но часть правил отключается.
OPTIONAL_COLUMNS = {
    "channel": "",
    "city": "",
    "sender_account_age_days": "",
}
# Разметка, если она есть в файле. Движок её не видит: по ней только считают качество.
LABEL_COLUMNS = ("is_suspicious", "is_fraud", "fraud", "is_laundering", "label")
LABEL_VALUES = {
    **dict.fromkeys(["1", "1.0", "true", "yes", "да", "fraud", "suspicious"], True),
    **dict.fromkeys(["0", "0.0", "false", "no", "нет", "normal", "clean", "legit"], False),
}
UNKNOWN_AGE = -1
KNOWN_CHANNELS = {"mobile", "atm", "card", "web"}
MAX_ROWS = 200_000
# Разметка и управляющие символы в названиях ломают отчёт и экран, в номерах счетов их нет.
UNSAFE = r"[<>\[\]`$*\\\x00-\x1f]"


class DataError(ValueError):
    """Файл нельзя разобрать. Текст ошибки показывается пользователю."""


@dataclass
class LoadResult:
    df: pd.DataFrame
    warnings: list[str] = field(default_factory=list)
    skipped: pd.DataFrame = field(default_factory=pd.DataFrame)
    labels: dict[str, bool] = field(default_factory=dict)  # transaction_id -> подозрительна
    label_column: str = ""


def _read_bytes(source) -> bytes:
    if isinstance(source, bytes):
        return source
    if isinstance(source, (str, Path)):
        path = Path(source)
        if not path.is_file():
            raise DataError(f"Файл не найден: {path}")
        return path.read_bytes()
    return source.read()


def _decode(raw: bytes) -> str:
    for encoding in ("utf-8-sig", "cp1251"):
        try:
            return raw.decode(encoding)
        except UnicodeDecodeError:
            continue
    raise DataError("Не удалось прочитать файл. Сохраните его как CSV в кодировке UTF-8.")


def read_table(source) -> pd.DataFrame:
    """Читает CSV любой из частых разновидностей (запятая, ; или табуляция) строками."""
    raw = _read_bytes(source)
    if not raw.strip():
        raise DataError("Файл пустой.")
    utf16 = raw[:2] in (b"\xff\xfe", b"\xfe\xff")  # «Текст Юникод» из Excel
    if b"\x00" in raw[:4096] and not utf16:
        raise DataError("Это не текстовый CSV (похоже на Excel или другой двоичный файл).")
    text = raw.decode("utf-16", errors="replace") if utf16 else _decode(raw)
    if not text.strip():
        raise DataError("Файл пустой.")
    header = text.lstrip().splitlines()[0]
    separator = max([",", ";", "\t"], key=header.count)
    # Разбираем сами: pandas молча отрезает лишние значения (1,000 без кавычек стало бы 1).
    try:
        records = [r for r in csv.reader(io.StringIO(text, newline=None), delimiter=separator,
                                         strict=True)
                   if r and not (len(r) == 1 and not r[0].strip())]
    except csv.Error as exc:
        raise DataError(f"Файл не похож на корректный CSV: {exc}") from exc
    width = len(records[0])
    rows = records[1:]
    table = pd.DataFrame([(r + [""] * (width - len(r)))[:width] for r in rows],
                         columns=range(width), dtype=str)
    table.columns = [re.sub(r"[\s-]+", "_", c.strip().lower()) for c in records[0]]
    table.attrs["overflow"] = [i for i, r in enumerate(rows) if _overflows(r, width)]
    # «amount» и «Amount» в одном файле: берём первую колонку.
    return table.loc[:, ~table.columns.duplicated()]


def _overflows(row: list[str], width: int) -> bool:
    """Значений больше, чем колонок. Пустые хвосты «,,,» не в счёт, а разорванное
    запятой число (1,000) — в счёт, даже если после него одни пустые ячейки."""
    if len(row) <= width:
        return False
    return any(v.strip() for v in row[width:]) or any(
        re.fullmatch(r"\d{1,3}", a.strip()) and re.fullmatch(r"\d{3}(\.\d+)?", b.strip())
        for a, b in zip(row, row[1:]))


def clean_names(values: pd.Series) -> tuple[pd.Series, int]:
    """Заменяет в названиях символы разметки; возвращает, сколько значений изменено."""
    cleaned = values.str.replace(UNSAFE, "_", regex=True)
    return cleaned, int((cleaned != values).sum())


# Часовой пояс после времени: Z, +05, +0500, +05:00
ZONE = r"(?<=\d:\d\d)(\s?(?:Z|z|[+-]\d\d(?::?\d\d)?))$"
YEARS = (1990, 2100)  # даты вне этих лет — опечатка, а не операция
# 1,000 и 1,000,000 — разделители тысяч; 1.000.000 — тоже (но 1.000 — это единица)
COMMA_THOUSANDS = r"-?[1-9]\d{0,2}(?:,\d{3})+"
DOT_THOUSANDS = r"-?[1-9]\d{0,2}(?:\.\d{3}){2,}"


def _offset(zone: str) -> pd.Timedelta:
    digits = zone.strip().lstrip("Zz+-").replace(":", "")
    if not digits:
        return pd.Timedelta(0)
    minutes = int(digits[:2]) * 60 + int(digits[2:] or 0)
    return pd.Timedelta(minutes=-minutes if "-" in zone else minutes)


# 2026/11/01 и 2026.11.01 — год впереди; 11/28/2026 — день и месяц впереди
YEAR_FIRST = r"^(\d{4})[./](\d{1,2})[./](\d{1,2})"
DAY_MONTH = r"^(\d{1,2})[./-](\d{1,2})[./-]\d{4}"


def month_first(values: pd.Series) -> bool:
    """Даты вида 11/28/2026: второе число больше 12, а первое — нигде."""
    parts = values.str.strip().str.extract(DAY_MONTH).apply(pd.to_numeric)
    return bool((parts[1] > 12).any() and not (parts[0] > 12).any())


def parse_timestamps(values: pd.Series) -> pd.Series:
    """Местное время операций. Разные часовые пояса приводятся к самому частому."""
    text = values.str.strip()
    zones = text.str.extract(ZONE)[0]
    zoned = zones.notna()
    text = text.str.replace(ZONE, "", regex=True)
    text = text.str.replace(YEAR_FIRST, lambda m: f"{m[1]}-{int(m[2]):02d}-{int(m[3]):02d}",
                            regex=True)
    parsed = pd.to_datetime(text, errors="coerce", format="ISO8601")
    # Год впереди читается только так: иначе 2026-13-01 превратилось бы в 13 января.
    missing = parsed.isna() & ~text.str.match(r"\d{4}-")
    if missing.any():
        # Частый формат из Excel: 14.11.2026 03:12
        parsed.loc[missing] = pd.to_datetime(
            text[missing], errors="coerce", format="mixed", dayfirst=not month_first(text)
        )
    parsed = parsed.where(parsed.dt.year.between(*YEARS))
    if zoned.any():
        offsets = zones[zoned].map(_offset)
        parsed.loc[zoned] = parsed[zoned] + (offsets.mode().iloc[0] - offsets)
    return parsed


def parse_numbers(values: pd.Series) -> pd.Series:
    cleaned = values.str.replace(r"[\s\u00a0\u202f']", "", regex=True)
    # 1.234.567,89 и 1,234,567.89: дробную часть отделяет последний из двух знаков
    both = cleaned.str.contains(",", regex=False) & cleaned.str.contains(".", regex=False)
    comma_last = both & (cleaned.str.rfind(",") > cleaned.str.rfind("."))
    cleaned = cleaned.mask(comma_last, cleaned.str.replace(".", "", regex=False))
    cleaned = cleaned.mask(both & ~comma_last, cleaned.str.replace(",", "", regex=False))
    cleaned = cleaned.mask(cleaned.str.fullmatch(COMMA_THOUSANDS),
                           cleaned.str.replace(",", "", regex=False))
    cleaned = cleaned.mask(cleaned.str.fullmatch(DOT_THOUSANDS),
                           cleaned.str.replace(".", "", regex=False))
    numbers = pd.to_numeric(cleaned.str.replace(",", ".", regex=False), errors="coerce")
    return numbers.where(numbers.abs() < 1e15)


def _doubts(df: pd.DataFrame) -> list[str]:
    """Что в прочитанных данных может исказить анализ."""
    found = []
    unknown = sorted(set(df["channel"]) - KNOWN_CHANNELS - {""})
    if unknown:
        found.append("Неизвестные каналы: " + ", ".join(repr(c) for c in unknown[:5]) + ".")
    names = set(df["sender_account"]) | set(df["receiver_account"])
    if len({n.lower() for n in names}) < len(names):
        found.append("Есть номера счетов, которые отличаются только регистром букв "
                     "(acc1 и ACC1): они считаются разными счетами.")
    if len(df) >= 50 and (df["timestamp"].dt.second == 0).all():
        found.append("Время указано без секунд: порядок переводов внутри одной минуты "
                     "неизвестен, самые быстрые цепочки могут не найтись.")
    return found


def load_csv(source) -> LoadResult:
    """Проверяет колонки и значения. Строки с ошибками пропускаются и перечисляются."""
    table = read_table(source)
    missing = [c for c in REQUIRED_COLUMNS if c not in table.columns]
    if missing:
        raise DataError(
            "В файле не хватает колонок: " + ", ".join(missing)
            + ". Нужны: " + ", ".join(REQUIRED_COLUMNS) + "."
        )
    if len(table) == 0:
        raise DataError("В файле есть только заголовок, нет ни одной транзакции.")
    if len(table) > MAX_ROWS:
        raise DataError(f"Слишком большой файл: {len(table):,} строк, максимум {MAX_ROWS:,}.")

    warnings = []
    absent = [c for c in OPTIONAL_COLUMNS if c not in table.columns]
    if absent:
        warnings.append("Нет колонок: " + ", ".join(absent)
                        + ". Признаки, которым они нужны, отключены.")
    extra = [str(c) for c in table.columns
             if c not in (*REQUIRED_COLUMNS, *OPTIONAL_COLUMNS, *LABEL_COLUMNS)]
    if extra:
        names = ", ".join(clean_names(pd.Series(extra[:5]))[0])
        warnings.append(f"Лишние колонки не используются: {names}"
                        + (f" и ещё {len(extra) - 5}." if len(extra) > 5 else "."))
    for column in absent:
        table[column] = OPTIONAL_COLUMNS[column]

    overflow = table.attrs.get("overflow", [])
    label_column = next((c for c in LABEL_COLUMNS if c in table.columns), "")
    raw_labels = (table[label_column].str.strip().str.lower().map(LABEL_VALUES)
                  if label_column else None)
    table = table[REQUIRED_COLUMNS + list(OPTIONAL_COLUMNS)].copy()
    for column in ("transaction_id", "sender_account", "receiver_account", "channel", "city"):
        table[column] = table[column].fillna("").str.strip()
    renamed = 0
    for column in ("sender_account", "receiver_account", "channel", "city"):
        table[column], changed = clean_names(table[column])
        renamed += changed
    if renamed:
        warnings.append(f"Символы разметки (< > [ ] $ * и т. п.) в названиях заменены на _: "
                        f"значений {renamed}.")
    if month_first(table["timestamp"].fillna("")):
        warnings.append("Даты прочитаны в порядке месяц/день/год.")

    timestamp = parse_timestamps(table["timestamp"].fillna(""))
    amount = parse_numbers(table["amount"].fillna(""))
    age = parse_numbers(table["sender_account_age_days"].fillna(""))
    bad_age = (age.isna() | (age < 0)) & (table["sender_account_age_days"].fillna("") != "")
    if bad_age.any():
        warnings.append(f"Непонятный возраст счёта в строках: {int(bad_age.sum())}. "
                        "Он считается неизвестным.")
    age = age.where(age >= 0, UNKNOWN_AGE).fillna(UNKNOWN_AGE)

    problems = pd.Series("", index=table.index)

    def mark(mask: pd.Series, text: str) -> None:
        problems.loc[mask & (problems == "")] = text

    mark(table.index.isin(overflow),
         "значений больше, чем колонок (возможно, запятая в числе без кавычек)")
    mark(table["transaction_id"] == "", "пустой transaction_id")
    mark(table["transaction_id"].str.contains(UNSAFE), "символы разметки в transaction_id")
    mark(table["transaction_id"].duplicated(), "повтор transaction_id")
    mark(table["sender_account"] == "", "пустой sender_account")
    mark(table["receiver_account"] == "", "пустой receiver_account")
    mark(timestamp.isna(), "непонятная дата в timestamp")
    mark(amount.isna() | (amount <= 0), "amount должен быть положительным числом")

    skipped = table[problems != ""].copy()
    if len(skipped):
        skipped.insert(0, "строка", skipped.index + 2)
        skipped.insert(1, "причина", problems[problems != ""])

    grouped = table["amount"].fillna("").str.strip().str.fullmatch(COMMA_THOUSANDS)
    if grouped.any():
        warnings.append(f"Запятая в amount прочитана как разделитель тысяч (1,000 = 1000) в "
                        f"строках: {int(grouped.sum())}.")

    good = problems == ""
    if not good.any():
        raise DataError(
            "Ни одну строку не удалось разобрать. Пример ошибки: " + problems.iloc[0] + "."
        )

    labels = {}
    if label_column:
        known = raw_labels[good].dropna()
        labels = dict(zip(table.loc[known.index, "transaction_id"], known.astype(bool)))
        if len(known) < int(good.sum()):
            warnings.append(f"Непонятная разметка в колонке {label_column} в строках: "
                            f"{int(good.sum()) - len(known)}. В расчёт качества они не входят.")

    df = table[good].copy()
    df["timestamp"] = timestamp[good]
    df["amount"] = amount[good].astype(float)
    df["sender_account_age_days"] = age[good].astype(int)
    df["channel"] = df["channel"].str.lower()
    df = df.reset_index(drop=True)

    if len(skipped):
        warnings.append(f"Пропущено строк с ошибками: {len(skipped)}. Они не получат оценку.")
    warnings += _doubts(df)
    return LoadResult(df=df, warnings=warnings, skipped=skipped.reset_index(drop=True),
                      labels=labels, label_column=label_column if labels else "")

import io

import pandas as pd
import pytest

from conftest import DATA, HEADER, at, make_csv, tx
from trace_lite import DataError, analyze, load_csv
from trace_lite.loader import parse_timestamps, read_table
from trace_lite.reporting import account_csv, account_pdf

GOOD = [tx("T1", at(1), "A", "B", 100), tx("T2", at(2), "B", "C", 200.5)]


def test_valid_file():
    loaded = load_csv(make_csv(GOOD))
    assert list(loaded.df["transaction_id"]) == ["T1", "T2"]
    assert loaded.df["amount"].sum() == 300.5
    assert loaded.skipped.empty and not loaded.warnings


def test_organisers_dataset(real_loaded):
    assert len(real_loaded.df) == 1000
    assert real_loaded.skipped.empty
    assert real_loaded.df["transaction_id"].is_unique


@pytest.mark.parametrize("column", ["transaction_id", "timestamp", "sender_account",
                                    "receiver_account", "amount"])
def test_missing_required_column(column):
    header = HEADER.replace(column, "other_" + column)
    with pytest.raises(DataError, match=column):
        load_csv(make_csv(GOOD, header))


@pytest.mark.parametrize("row, reason", [
    (tx("", at(3), "A", "B", 5), "transaction_id"),
    (tx("T1", at(3), "A", "B", 5), "повтор"),
    (tx("T3", at(3), "", "B", 5), "sender_account"),
    (tx("T3", at(3), "A", "", 5), "receiver_account"),
    (tx("T3", at(3), "A", "B", "abc"), "amount"),
    (tx("T3", at(3), "A", "B", -5), "amount"),
    (tx("T3", at(3), "A", "B", ""), "amount"),
    ("T3,не дата,A,B,5,mobile,Актобе,10", "timestamp"),
])
def test_bad_row_is_skipped_and_explained(row, reason):
    loaded = load_csv(make_csv([*GOOD, row]))
    assert len(loaded.df) == 2
    assert len(loaded.skipped) == 1
    assert reason in loaded.skipped.iloc[0]["причина"]
    assert loaded.skipped.iloc[0]["строка"] == 4
    assert loaded.warnings


@pytest.mark.parametrize("raw, message", [
    (b"", "пустой"),
    (b"   \n\n", "пустой"),
    (HEADER.encode(), "только заголовок"),
    (b"PK\x03\x04\x00\x00\x00", "двоичный"),
    (make_csv(["x,x,x,x,x,x,x,x"]), "Ни одну строку"),
])
def test_unusable_file(raw, message):
    with pytest.raises(DataError, match=message):
        load_csv(raw)


def test_semicolon_decimal_comma_local_dates_and_cp1251():
    text = ("transaction_id;timestamp;sender_account;receiver_account;amount;city\n"
            "T1;14.11.2026 03:12;A;B;1 234,50;Алматы\n")
    loaded = load_csv(text.encode("cp1251"))
    row = loaded.df.iloc[0]
    assert row["amount"] == 1234.5
    assert (row["timestamp"].day, row["timestamp"].month, row["timestamp"].hour) == (14, 11, 3)
    assert row["city"] == "Алматы"


def test_tab_separator_and_extra_columns():
    header = HEADER.replace(",", "\t") + "\tcomment"
    rows = [r.replace(",", "\t") + "\tлишнее" for r in GOOD]
    loaded = load_csv(make_csv(rows, header))
    assert len(loaded.df) == 2 and "comment" not in loaded.df.columns


def test_optional_columns_may_be_absent():
    header = "transaction_id,timestamp,sender_account,receiver_account,amount"
    rows = [",".join(r.split(",")[:5]) for r in GOOD]
    loaded = load_csv(make_csv(rows, header))
    assert loaded.warnings
    analysis = analyze(loaded.df)
    assert len(analysis.transactions) == 2
    assert analysis.warnings  # правило про города честно сообщает, что отключено


def test_single_transaction():
    analysis = analyze(load_csv(make_csv(GOOD[:1])).df)
    assert len(analysis.transactions) == 1 and len(analysis.accounts) == 2


def test_data_file_is_utf8():
    DATA.read_text(encoding="utf-8")


@pytest.mark.parametrize("written, value", [
    ('"1,000"', 1000), ('"1,000,000"', 1_000_000), ('"1 000,50"', 1000.5),
    ('"1.234,5"', 1234.5), ('"1,234.5"', 1234.5), ("1.000", 1), ('"0,500"', 0.5),
])
def test_thousands_separators_are_not_read_as_decimals(written, value):
    row = f"T1,2026-11-14 10:00:00,A,B,{written},web,Актобе,100"
    loaded = load_csv(make_csv([row]))
    assert loaded.df["amount"].tolist() == [value]


def test_reading_a_comma_as_thousands_is_reported():
    loaded = load_csv(make_csv(['T1,2026-11-14 10:00:00,A,B,"2,500",web,Актобе,100']))
    assert any("разделитель тысяч" in w for w in loaded.warnings)


def test_timezones_are_brought_to_the_most_common_one():
    rows = [tx_row("T1", "2026-11-14 10:00:00+05:00"), tx_row("T2", "2026-11-14 10:30:00+05:00"),
            tx_row("T3", "2026-11-14 06:00:00Z"), tx_row("T4", "2026-11-14 12:00:00")]
    loaded = load_csv(make_csv(rows))
    assert [f"{t:%H:%M}" for t in loaded.df["timestamp"]] == ["10:00", "10:30", "11:00", "12:00"]


def test_impossible_year_is_skipped_not_crashing():
    loaded = load_csv(make_csv([tx_row("T1", "2026-11-14 10:00:00"),
                                tx_row("T2", "9999-01-01 00:00:00")]))
    assert loaded.df["transaction_id"].tolist() == ["T1"]
    assert loaded.skipped["причина"].tolist() == ["непонятная дата в timestamp"]


def tx_row(tid: str, time: str) -> str:
    return f"{tid},{time},A,B,100,web,Актобе,100"


def test_extra_values_in_a_row_are_not_silently_cut():
    rows = [tx("T1", at(1, 12), "A", "B", 5000), "T2,2026-11-01 12:05:00,A,B,1,000,,,",
            tx("T3", at(1, 13), "A", "B", 7000) + ",,,"]
    loaded = load_csv(make_csv(rows))
    assert list(loaded.df["transaction_id"]) == ["T1", "T3"]
    assert "запятая в числе" in loaded.skipped["причина"].iloc[0]


def test_duplicate_headers_and_blank_file():
    content = (HEADER + ",Amount\n" + tx("T1", at(1, 12), "A", "B", 5000) + ",9\n").encode()
    assert load_csv(content).df["amount"].tolist() == [5000]
    for blank in (b"\xef\xbb\xbf", b"\xef\xbb\xbf \r\n\n"):
        with pytest.raises(DataError, match="пустой"):
            load_csv(blank)


@pytest.mark.parametrize("values, expected", [
    (["11/01/2026 10:00", "11/28/2026 10:00"], ["2026-11-01", "2026-11-28"]),
    (["01/11/2026 10:00", "28/11/2026 10:00"], ["2026-11-01", "2026-11-28"]),
    (["2026/11/01 10:00", "2026.11.28 10:00"], ["2026-11-01", "2026-11-28"]),
])
def test_date_orders(values, expected):
    parsed = parse_timestamps(pd.Series(values))
    assert parsed.dt.strftime("%Y-%m-%d").tolist() == expected


def test_impossible_date_is_an_error_not_another_date():
    assert parse_timestamps(pd.Series(["2026-13-01 10:00"])).isna().all()


def test_markup_in_names_is_neutralised_and_report_is_built():
    names = ["<b>ACC", '<img src="x.png" width="9"/>', "A$_$B", "![x](http://127.0.0.1/a.png)",
             "=HYPERLINK(1)"]
    rows = [tx(f"T{i}", at(1, 12, i), name, "R", 5000 + i) for i, name in enumerate(names)]
    loaded = load_csv(make_csv(rows))
    senders = loaded.df["sender_account"].tolist()
    assert not any(set("<>[]$") & set(s) for s in senders)
    assert any("разметки" in w for w in loaded.warnings)
    analysis = analyze(loaded.df)
    for account in analysis.accounts["account"]:
        assert account_pdf(analysis, account).startswith(b"%PDF")
    assert b"'=HYPERLINK(1)" in account_csv(analysis, "=HYPERLINK(1)")


def test_excel_unicode_text_is_read():
    """«Текст Юникод» из Excel сохраняется в UTF-16 с табуляцией."""
    plain = ("transaction_id,timestamp,sender_account,receiver_account,amount\n"
             "T1,2026-11-01 10:00,Счёт1,Счёт2,1500\n")
    excel = plain.replace(",", "\t").replace("\n", "\r\n").encode("utf-16")
    table = read_table(io.BytesIO(excel))
    assert list(table.columns)[0] == "transaction_id"
    assert table.iloc[0].tolist() == ["T1", "2026-11-01 10:00", "Счёт1", "Счёт2", "1500"]

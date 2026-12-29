"""Советы и причины по счёту: чужие действия не приписываются клиенту. Плюс разборы жюри."""

import pandas as pd
import pytest
from conftest import at, background, make_csv, run, scores, tx

from trace_lite import analyze, load_csv
from trace_lite.accounts import TAG_VICTIM
from trace_lite.cases import build_cases
from trace_lite.cleared import cleared
from trace_lite.crypto import HIGH_CONFIDENCE, find_links, load_crypto
from trace_lite.notes import ACTOR, account_checks, account_operations


def test_questions_about_other_people_name_them(real):
    """«Серию сделал он сам?» спрашивают у отправителя серии, а не у получателя."""
    own = {"burst": "Подтвердить у клиента, что серию",
           "night": "Подтвердить у клиента, что операц"}
    for account in real.accounts.loc[real.accounts["risk_score"] >= 40, "account"]:
        operations = account_operations(real, account)
        for rule, words in own.items():
            did = operations[(operations[ACTOR[rule]] == account) & (operations["risk_score"] >= 40)
                             & operations["rules"].map(lambda r, rule=rule: rule in r)]
            asked = any(check.startswith(words) for check in account_checks(real, account))
            assert not asked or len(did), (account, rule)


def test_receiver_of_a_night_series_is_asked_about_the_sender(real):
    case = next(c for c in build_cases(real) if c.kind == "series")
    sender = case.start_account
    receivers = [a for a in case.accounts if a != sender]
    asked = [c for a in receivers for c in account_checks(real, a) if sender in c]
    assert asked and all("отправителя" in c or "за что" in c for c in asked)


def test_high_account_names_the_transfers_that_made_it_high(real):
    accounts = real.accounts.set_index("account")
    table = real.transactions
    for account in accounts.index[accounts["risk_score"] >= 70]:
        parts = accounts.loc[account, "components"]
        if "входящие переводы" not in parts:
            continue
        without = 1.0
        for name, value in parts.items():
            if name != "входящие переводы":
                without *= 1 - value
        if round(100 * (1 - without)) >= 70:
            continue
        reasons = " ".join(accounts.loc[account, "reasons"])
        assert "получил подозрительны" in reasons, (account, reasons)
        assert (table.loc[table["receiver_account"] == account, "risk_score"] >= 70).any()


def test_possible_victim_who_received_risky_money_is_not_cleared(real):
    accounts = real.accounts
    victims = accounts[accounts["tags"].map(lambda t: TAG_VICTIM in t)]
    risky = real.transactions[real.transactions["risk_score"] >= 70]
    for row in victims.itertuples():
        text = " ".join(row.reasons)
        assert "не подозреваемый" not in text
        if "переводил деньги на подозрительный счёт" in text:
            got = risky[risky["receiver_account"] == row.account]
            assert len(got) == 0 or "получил подозрительны" in text, row.account


def test_small_refund_does_not_turn_a_shop_into_a_suspect(real_loaded, real):
    before = scores(real)
    shop = sorted(real.merchants)[0]
    raw = real_loaded.df
    sale = raw[raw["receiver_account"] == shop].iloc[5]
    refund = sale.copy()
    refund["transaction_id"], refund["sender_account"] = "REFUND", shop
    refund["receiver_account"] = sale["sender_account"]
    refund["timestamp"] = sale["timestamp"] + pd.Timedelta(days=1)
    after = analyze(pd.concat([raw, refund.to_frame().T.astype(raw.dtypes)], ignore_index=True))
    assert shop in after.merchants
    now = scores(after)
    assert [t for t, s in before.items() if (s >= 70) != (now[t] >= 70)] == []


def test_forwarded_share_is_never_above_the_received_sum():
    rows = [tx("IN", at(20, 12), "A00", "HUB", 200_000, age=900)]
    rows += [tx(f"O{i}", at(20, 12, 5 + 5 * i), "HUB", f"R{i}", 190_000 + 1000 * i, age=10)
             for i in range(5)]
    analysis = run(rows)
    text = next(s.text for s in analysis.signals["IN"] if s.rule == "transit_in")
    share = int(text.split("переслал ")[1].split("%")[0])
    assert share <= 102, text


def test_largest_number_of_senders_is_the_same_for_everyone():
    rows = [tx(f"G{i}", at(20, 9 + i), f"P{i}", "HUB", 30_000 + 500 * i) for i in range(8)]
    analysis = run(rows)
    texts = {s.text for i in range(8) for s in analysis.signals[f"G{i}"]
             if s.rule == "collector_in"}
    assert texts == {"на счёт HUB за сутки перевели 8 разных отправителей"}


def test_collected_but_not_withdrawn_is_its_own_case():
    rows = [tx(f"G{i}", at(20, 9 + i // 2, 7 * i), f"A{i:02d}", "HUB", 70_000 + 900 * i)
            for i in range(9)]
    analysis = run(rows)
    case = next(c for c in build_cases(analysis) if "HUB" in c.accounts)
    assert case.kind == "gathering" and len(case.tids) == 9
    assert case.summary.startswith("9 человек") and "дальше деньги пока не ушли" in case.summary


def test_two_people_paid_and_one_transfer_took_it_all():
    analysis = run([
        tx("V1", at(20, 12, 0), "A01", "DROP", 200_000), tx("V2", at(20, 12, 20), "A02", "DROP",
                                                            180_000),
        tx("OUT", at(20, 12, 45), "DROP", "BOSS", 368_000, age=10)])
    text = next(s.text for s in analysis.signals["OUT"] if s.rule == "transit")
    assert "97% суммы" in text


def test_groups_of_honest_operations_do_not_contain_forwarding(real):
    transit = {"transit", "transit_in", "chain", "cycle", "collector_out"}
    forwarded = run([
        tx("N1", at(20, 12, 0), "A01", "NEW", 90_000), tx("N2", at(20, 12, 20), "NEW", "A05",
                                                          88_000, age=5)])
    for analysis in (real, forwarded):
        for group in cleared(analysis):
            if group.title == "Новые счета без других признаков":
                assert not any(transit & set(r) for r in group.operations["rules"])
                assert group.operations["risk_score"].max() < 40


def test_crypto_file_with_repeated_ids_and_one_bank_transfer(real):
    # Одна транзакция с двумя получателями и три перевода рядом с одной банковской операцией.
    head = "tx_id,timestamp,wallet_from,wallet_to,amount_kzt\n"
    row = real.transactions[real.transactions["amount"] == 273_600].iloc[0]
    near = [(row["timestamp"] + pd.Timedelta(minutes=m)).strftime("%Y-%m-%d %H:%M:%S")
            for m in (2, 4, 6)]
    data = load_crypto((head + "".join(f"X,{t},W1,W2,273600\n" for t in near)).encode())
    assert data.transfers["id"].is_unique
    links = find_links(real, data)
    assert links and all(link.confidence != HIGH_CONFIDENCE for link in links)


@pytest.mark.parametrize("header", ["Transaction ID,Timestamp,Sender Account,Receiver-Account,"
                                    "Amount"])
def test_column_names_with_spaces_are_understood(header):
    loaded = load_csv(f"{header}\nX1,2026-11-01 10:00:05,A,B,500\n".encode())
    assert list(loaded.df["transaction_id"]) == ["X1"]


def test_warnings_about_letter_case_and_missing_seconds():
    rows = background(60) + [tx("Z", at(5), "a01", "A02", 700)]
    text = " ".join(load_csv(make_csv(rows)).warnings)
    assert "регистром" in text and "без секунд" in text

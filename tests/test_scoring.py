from itertools import combinations

import pytest

from conftest import CHAIN, at, background, make_csv, rules_of, run, scores, tx
from trace_lite import analyze, load_csv
from trace_lite.cleared import cleared
from trace_lite.rules import RULES, Signal
from trace_lite.scoring import (NO_SIGNALS, calculate_transaction_risk, level, noisy_or,
                                score_signals)


def signal(rule, strength=1.0):
    return Signal(rule, strength, f"причина {rule}")


@pytest.mark.parametrize("score, name", [(0, "низкий"), (39, "низкий"), (40, "средний"),
                                         (69, "средний"), (70, "высокий"), (100, "высокий")])
def test_levels(score, name):
    assert level(score) == name


def test_score_stays_in_range_and_grows_with_evidence():
    everything = [signal(r) for r in RULES]
    assert score_signals([]) == 0
    assert 0 <= score_signals(everything) <= 100
    for first, second in combinations(RULES, 2):
        alone = score_signals([signal(first)])
        both = score_signals([signal(first), signal(second)])
        assert 0 <= alone <= 100 and both >= alone


def test_combination_formula():
    assert noisy_or([0.5, 0.5]) == 75


@pytest.mark.parametrize("rule", [r.id for r in RULES.values() if r.sensitive])
def test_city_or_age_is_never_the_only_ground_for_high_risk(rule):
    assert score_signals([signal(rule)]) < 70
    assert score_signals([signal(rule), signal("ml_anomaly")]) < 70


def test_city_signal_with_behaviour_can_be_high():
    assert score_signals([signal("impossible_travel")]) == 69
    assert score_signals([signal("impossible_travel"), signal("amount_spike", 0.2)]) >= 70


def test_reasons_are_one_to_three():
    result = calculate_transaction_risk([signal(r) for r in RULES])
    assert len(result["risk_reasons"]) == 3
    assert result["risk_level"] == "высокий"
    assert set(result["detected_patterns"]) == set(RULES) == set(result["features"])
    assert calculate_transaction_risk([])["risk_reasons"] == [NO_SIGNALS]


def test_same_input_gives_same_output(real, real_loaded):
    again = analyze(real_loaded.df)
    assert again.results().equals(real.results())
    assert again.accounts["risk_score"].equals(real.accounts["risk_score"])


def test_row_order_does_not_change_scores(real, real_loaded):
    shuffled = analyze(real_loaded.df.sample(frac=1, random_state=1).reset_index(drop=True))
    assert scores(shuffled) == scores(real)


def test_every_item_on_real_data_has_score_level_and_reasons(real):
    for table in (real.transactions, real.accounts):
        assert table["risk_score"].between(0, 100).all()
        assert table["reasons"].map(len).between(1, 3).all()
        assert (table["level"] == table["risk_score"].map(level)).all()


def test_every_high_score_has_a_behaviour_reason(real):
    high = real.transactions[real.transactions["risk_score"] >= 70]
    for tid in high["transaction_id"]:
        assert any(not RULES[r].sensitive and r != "ml_anomaly" for r in rules_of(real, tid))


def test_ordinary_transfers_are_low():
    analysis = analyze(load_csv(make_csv(background())).df)
    assert analysis.transactions["risk_score"].max() < 40


def test_large_night_transfer_to_new_receiver_is_high():
    analysis = run([tx("N1", at(20, 3), "A01", "STRANGER", 400000)])
    assert scores(analysis)["N1"] >= 70
    assert {"amount_spike", "night", "new_receiver"} <= rules_of(analysis, "N1")


def test_small_night_transfer_alone_is_not_high():
    analysis = run([tx("N1", at(20, 3), "A01", "A05", 3000)])
    assert scores(analysis)["N1"] < 70


def test_young_account_alone_is_not_high():
    analysis = run([tx("Y1", at(20, 12), "NEW", "A05", 18000, age=2)])
    assert "young_account" in rules_of(analysis, "Y1")
    assert scores(analysis)["Y1"] < 70


def test_split_below_round_threshold():
    rows = [tx(f"S{i}", at(20, 10 + i), "A01", "FRIEND", 99000 + i) for i in range(3)]
    analysis = run(rows)
    assert all("below_threshold" in rules_of(analysis, f"S{i}") for i in range(3))
    assert all(scores(analysis)[f"S{i}"] >= 70 for i in range(3))


def test_collect_then_cash_out():
    rows = [tx(f"G{i}", at(20, 10, i * 7), f"A{i:02d}", "HUB", 40000 + i) for i in range(8)]
    rows.append(tx("OUT", at(20, 13), "HUB", "FAR", 310000, age=5))
    analysis = run(rows)
    assert scores(analysis)["OUT"] >= 70
    assert "collector_out" in rules_of(analysis, "OUT")
    account = analysis.accounts.set_index("account").loc["HUB"]
    assert account["role"] == "Сборщик" and account["level"] == "высокий"
    # Тот, кто лишь перевёл деньги сборщику, не получает высокий риск счёта.
    victim = analysis.accounts.set_index("account").loc["A00"]
    assert victim["risk_score"] < 70


def test_salary_batch_is_not_suspicious():
    rows = [tx(f"P{i}", at(20, 11, i), "COMPANY", f"EMP{i}", 250000, channel="web", age=900)
            for i in range(12)]
    analysis = run(rows)
    assert max(scores(analysis)[f"P{i}"] for i in range(12)) < 40


def test_account_score_is_not_a_copy_of_the_top_operation(real):
    top = {}
    for row in real.transactions.itertuples():
        for account in (row.sender_account, row.receiver_account):
            top[account] = max(top.get(account, 0), row.risk_score)
    differs = [a for a, s in zip(real.accounts["account"], real.accounts["risk_score"])
               if s != top[a]]
    assert len(differs) > 20


def test_chain_members_are_high():
    analysis = run(CHAIN)
    assert all(scores(analysis)[f"C{i}"] >= 70 for i in range(1, 5))


def test_shop_prices_below_round_sums_are_not_smurfing():
    """Цены вида 99 990 ₸ в магазине — обычная торговля, а не дробление."""
    rows = [tx(f"P{i:03d}", at(2 + i % 20, 10 + i % 8, i % 60), f"C{i % 45:02d}", "SHOP", 99_990)
            for i in range(90)]
    analysis = run(rows)
    assert "SHOP" in analysis.merchants
    assert max(v for k, v in scores(analysis).items() if k.startswith("P")) < 70


def test_honest_lookalikes_are_listed_with_a_reason(real):
    groups = {g.title: g for g in cleared(real)}
    assert {"Магазины и сервисы", "Зарплатные выплаты", "Сборы в складчину"} <= set(groups)
    assert all(g.operations["risk_score"].max() < 70 and g.why for g in groups.values())


def test_account_is_not_blamed_for_what_the_sender_did(real):
    """Только получавший деньги счёт не «пересылал» и не «выводил» их."""
    texts = ("получил деньги от", "деньги ушли дальше через", "часть только что полученной",
             "серия:", "первый перевод этому")
    accounts = real.accounts
    only_received = accounts[(accounts["sent_count"] == 0) & (accounts["risk_score"] >= 40)]
    assert len(only_received) > 5
    for reasons in only_received["reasons"]:
        assert not [r for r in reasons if r.startswith(texts)]
    end = accounts.set_index("account").loc["ACC0105", "reasons"]
    assert "отправитель ACC0126: получил деньги от 11 разных людей и вывел 96%" in end


def test_time_of_forwarding_in_parts_is_the_time_of_the_last_part(real):
    reasons = [s.text for s in real.signals["T000803"]]
    assert "получатель за 23 мин переслал 97% суммы дальше частями" in reasons


def test_payments_in_parts_forwarded_at_once_are_a_transit():
    analysis = run([
        tx("P1", at(10, 13, 0), "VICTIM", "DROP", 70_000),
        tx("P2", at(10, 13, 12), "VICTIM", "DROP", 73_000),
        tx("P3", at(10, 13, 24), "VICTIM", "DROP", 76_000),
        tx("OUT", at(10, 13, 40), "DROP", "BOSS", 215_000, age=12)])
    assert scores(analysis)["OUT"] >= 70
    assert "transit" in rules_of(analysis, "OUT") and "transit_in" in rules_of(analysis, "P1")
    text = next(s.text for s in analysis.signals["P1"] if s.rule == "transit_in")
    assert "частями (3)" in text and "98%" in text


def test_mass_payout_does_not_start_a_chain():
    """Стипендия → родителям → за квартиру: выплата не должна становиться звеном цепочки."""
    payout = [tx(f"S{i}", at(10, 12, i), "FUND", f"STUD{i}", 52_000, age=900) for i in range(9)]
    onward = [tx("HOME", at(10, 12, 30), "STUD0", "MOM", 47_000),
              tx("RENT", at(10, 12, 58), "MOM", "LANDLORD", 45_000)]
    analysis = run(payout + onward)
    assert all("transit_in" not in rules_of(analysis, f"S{i}") for i in range(9))
    assert max(scores(analysis)[t] for t in ("S0", "HOME", "RENT")) < 70


def test_equal_shares_from_different_people_weigh_less_than_splitting():
    """Трое скинулись на аренду по 48 000 — это не один человек, который дробит сумму."""
    def threshold(sender):
        analysis = run([tx(f"R{i}", at(10, 10 + i), sender(i), "LANDLORD", 48_000)
                        for i in range(3)])
        return next(s for s in analysis.signals["R0"] if s.rule == "below_threshold")

    shared, split = threshold(lambda i: f"A0{i}"), threshold(lambda i: "A00")
    assert shared.contribution < 0.7 * split.contribution
    assert "дробление" in split.text and "дробление" not in shared.text


def test_regular_payers_soften_the_collector():
    """Репетитор: пять учеников платят каждую неделю, раз в неделю деньги уходят домой."""
    lessons = [tx(f"L{w}{i}", at(3 + 7 * w + i, 18), f"PUPIL{i}", "TUTOR", 20_000)
               for w in range(4) for i in range(5)]
    home = [tx(f"H{w}", at(3 + 7 * w + 5, 12), "TUTOR", "FAMILY", 98_000) for w in range(4)]
    analysis = run(lessons + home)
    assert all(scores(analysis)[f"H{w}"] < 70 for w in range(4))
    notes = analysis.transactions.set_index("transaction_id").loc["H1", "notes"]
    assert any("одни и те же люди" in note for note in notes)


def test_tiny_file_warns_about_weak_comparison():
    rows = [tx(f"X{i}", at(10, 14, 5 + 9 * i), f"Z{i}", f"Z{i + 1}", int(500_000 * 0.97 ** i))
            for i in range(5)]
    assert any("мало операций" in w for w in analyze(load_csv(make_csv(rows)).df).warnings)
    assert not any("мало операций" in w for w in run(rows).warnings)

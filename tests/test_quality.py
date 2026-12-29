"""Precision и recall на размеченном файле."""

import pytest
from conftest import HEADER, ROOT, at, make_csv, tx

from trace_lite import analyze, load_csv
from trace_lite.quality import evaluate

SAMPLE = ROOT / "data" / "labelled_demo_synthetic.csv"


def labelled(rows: list[str], column: str = "is_fraud"):
    return load_csv(make_csv(rows, HEADER + "," + column))


def test_labels_are_read_but_do_not_change_scores():
    rows = [tx(f"T{i}", at(1 + i, 12), "A", "B", 1000 * (i + 1)) for i in range(6)]
    marks = ["1", "0", "да", "нет", "true", "maybe"]
    loaded = labelled([f"{row},{mark}" for row, mark in zip(rows, marks)])
    assert loaded.label_column == "is_fraud"
    assert loaded.labels == {"T0": True, "T1": False, "T2": True, "T3": False, "T4": True}
    assert any("Непонятная разметка" in w for w in loaded.warnings)
    plain = analyze(load_csv(make_csv(rows)).df)
    assert analyze(loaded.df).results().equals(plain.results())


def test_counts_of_hits_misses_and_false_alarms():
    analysis = analyze(load_csv(SAMPLE).df)
    loaded = load_csv(SAMPLE)
    quality = evaluate(analysis, loaded.labels)
    scores = analysis.transactions.set_index("transaction_id")["risk_score"]
    positive = [t for t, label in loaded.labels.items() if label]
    assert quality.positives == len(positive)
    assert quality.found == sum(scores[t] >= 70 for t in positive)
    assert quality.precision == pytest.approx(
        quality.found / (quality.found + len(quality.false_alarms)))
    # Пример должен показывать и пропуски, и ложные тревоги, а не идеальный результат.
    assert len(quality.missed) and len(quality.false_alarms)


def test_no_labels_means_no_numbers(real_loaded):
    assert real_loaded.labels == {} and real_loaded.label_column == ""


def test_sample_file_is_what_the_script_builds():
    import importlib.util

    spec = importlib.util.spec_from_file_location("bench", ROOT / "scripts/benchmark.py")
    script = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(script)
    built = script.labelled_sample().to_csv(index=False, lineterminator="\n")
    assert built == SAMPLE.read_text("utf-8")

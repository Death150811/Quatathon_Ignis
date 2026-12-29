"""Качество на синтетических схемах не должно незаметно ухудшаться."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

from benchmark import run, summarise  # noqa: E402


def test_planted_schemes_are_still_found():
    result = summarise(run(seeds=2))
    assert result["recall"] >= 0.82
    assert result["false_alarms"] <= 0.012


def test_dense_file_does_not_flood_with_alarms():
    result = summarise(run(seeds=1, config={"people": 100, "tx_per_person": 90, "days": 14}))
    assert result["false_alarms"] <= 0.025

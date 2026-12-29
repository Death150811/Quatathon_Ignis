import os
import subprocess
import sys

import pandas as pd
import pytest

from conftest import DATA, ROOT
from trace_lite.results import check_results


@pytest.fixture(scope="module")
def generated(tmp_path_factory):
    path = tmp_path_factory.mktemp("out") / "results.csv"
    subprocess.run([sys.executable, str(ROOT / "scripts" / "generate_results.py"), "-o",
                    str(path)], check=True, capture_output=True)
    return path


def test_format(generated, real_loaded):
    table = pd.read_csv(generated)
    assert list(table.columns) == ["transaction_id", "risk_score"]
    assert len(table) == 1000
    assert table["transaction_id"].is_unique
    assert set(table["transaction_id"]) == set(real_loaded.df["transaction_id"])
    assert table["risk_score"].between(0, 100).all()
    assert check_results(generated, real_loaded.df["transaction_id"]) == []


def test_committed_file_matches_engine_and_ui(generated, real):
    committed = (ROOT / "results.csv").read_bytes()
    assert committed == generated.read_bytes()
    shown = real.results().reset_index(drop=True)  # эти же оценки показывает интерфейс
    pd.testing.assert_frame_equal(pd.read_csv(ROOT / "results.csv"), shown, check_dtype=False)


@pytest.mark.parametrize("text", [
    "id,score\nT1,5\nT2,5\n",
    "transaction_id,risk_score\nT1,5\n",
    "transaction_id,risk_score\nT1,5\nT1,5\n",
    "transaction_id,risk_score\nT1,5\nT2,101\n",
    "transaction_id,risk_score\nT1,5\nT2,5.5\n",
    "transaction_id,risk_score\nT1,5\nT9,5\n",
])
def test_checker_rejects_broken_files(tmp_path, text):
    path = tmp_path / "results.csv"
    path.write_text(text, encoding="utf-8")
    assert check_results(path, ["T1", "T2"])


def test_bad_input_gives_message_not_traceback(tmp_path):
    bad = tmp_path / "bad.csv"
    bad.write_text("a,b\n1,2\n", encoding="utf-8")
    run = subprocess.run([sys.executable, str(ROOT / "scripts" / "generate_results.py"),
                          str(bad), "-o", str(tmp_path / "r.csv")], capture_output=True, text=True)
    assert run.returncode == 1
    assert "не хватает колонок" in run.stderr and "Traceback" not in run.stderr


def test_dataset_is_unchanged():
    lines = DATA.read_text(encoding="utf-8").splitlines()
    assert len(lines) == 1001


def test_every_start_gives_the_same_explanations():
    """Порядок множеств в Python меняется от запуска к запуску: на причины он влиять не должен."""
    script = ("from trace_lite import analyze, load_csv; a = analyze(load_csv(open("
              "'data/transactions.csv', 'rb').read()).df); "
              "print(a.accounts.to_csv(index=False) + a.transactions.to_csv(index=False))")
    runs = [subprocess.Popen([sys.executable, "-c", script], cwd=ROOT, stdout=subprocess.PIPE,
                             env={**os.environ, "PYTHONHASHSEED": seed,
                                  "PYTHONIOENCODING": "utf-8"}) for seed in ("1", "2")]
    first, second = (run.communicate(timeout=120)[0] for run in runs)
    assert first and first == second

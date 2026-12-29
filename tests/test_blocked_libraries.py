"""Приложение должно работать, если Windows не даёт загрузить часть библиотек."""

import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

SCRIPT = """
import sys
for name in ("sklearn", "scipy", "matplotlib"):
    sys.modules[name] = None
from trace_lite import analyze, load_csv
from trace_lite.network import build_graph, web_layout
from trace_lite.reporting import account_pdf
analysis = analyze(load_csv(open("data/transactions.csv", "rb").read()).df)
assert web_layout(build_graph(analysis.transactions))
assert account_pdf(analysis, analysis.accounts["account"].iloc[0]).startswith(b"%PDF")
print(analysis.results().to_csv(index=False, lineterminator="\\n"), end="")
"""


def test_works_without_blocked_libraries():
    done = subprocess.run([sys.executable, "-c", SCRIPT], cwd=ROOT, capture_output=True,
                          text=True, encoding="utf-8", timeout=120)
    assert done.returncode == 0, done.stderr
    assert done.stdout.split() == (ROOT / "results.csv").read_text().split()

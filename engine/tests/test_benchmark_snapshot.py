import subprocess
import sys

from conftest import ROOT


def test_evaluation_page_numbers_match_committed_benchmark():
    """The web /evaluation page renders web/lib/benchmark.json; it must equal the committed benchmark results."""
    res = subprocess.run([sys.executable, str(ROOT / "scripts" / "benchmark_snapshot.py"), "--check"],
                         capture_output=True, text=True)
    assert res.returncode == 0, res.stdout + res.stderr

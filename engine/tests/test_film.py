import subprocess
import sys

from conftest import ROOT


def test_landing_film_numbers_match_a_real_run():
    """The landing page animates web/lib/film.json; it must equal a fresh deterministic engine run."""
    res = subprocess.run([sys.executable, str(ROOT / "scripts" / "film_snapshot.py"), "--check"],
                         capture_output=True, text=True)
    assert res.returncode == 0, res.stdout + res.stderr

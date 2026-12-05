from pathlib import Path

import pytest

from sentinel.engine import TriageEngine
from sentinel.pipeline.runbooks import load_runbook_dir

ROOT = Path(__file__).resolve().parents[2]
RUNBOOK_DIR = ROOT / "data" / "samples" / "runbooks"
SCENARIO_DIR = ROOT / "eval" / "scenarios"


@pytest.fixture(scope="session")
def runbooks():
    return load_runbook_dir(RUNBOOK_DIR)


@pytest.fixture()
def engine(runbooks):
    return TriageEngine(runbooks)

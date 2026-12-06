"""The held-out scenario set is frozen, and the benchmark harness produces every metric."""

import hashlib
from pathlib import Path

import pytest
from conftest import RUNBOOK_DIR

from sentinel.benchmark import aggregate, run_benchmark, score_one

ROOT = Path(__file__).resolve().parents[2]
HELDOUT = ROOT / "eval" / "heldout" / "scenarios"
HELDOUT2 = ROOT / "eval" / "heldout2" / "scenarios"


@pytest.mark.parametrize("root", [HELDOUT, HELDOUT2], ids=["heldout", "heldout2"])
def test_heldout_scenarios_are_frozen(root):
    HELDOUT = root  # noqa: N806
    manifest = (HELDOUT / "MANIFEST.sha256").read_text().split("\n")
    entries = [line.split("  ", 1) for line in manifest if line.strip()]
    assert len(entries) >= 8 * 2  # logs + truth for at least 8 scenarios
    for digest, rel in entries:
        assert hashlib.sha256((HELDOUT / rel).read_bytes()).hexdigest() == digest, f"held-out file changed: {rel}"
    listed = {rel for _, rel in entries}
    actual = {str(p.relative_to(HELDOUT)) for p in HELDOUT.rglob("*") if p.is_file() and p.name != "MANIFEST.sha256"}
    assert actual == listed, "held-out files added or removed without regenerating the manifest"


def test_heldout2_set_shape():
    import json
    truths = [json.loads(p.read_text()) for p in HELDOUT2.glob("*/truth.json")]
    assert len(truths) >= 12
    assert sum(not t["incident"] for t in truths) >= 5  # healthy volume changes: the false-positive test
    assert any("during a volume spike" in t["kind"] for t in truths)  # a real incident inside a spike


def test_heldout_set_shape():
    import json
    truths = [json.loads(p.read_text()) for p in HELDOUT.glob("*/truth.json")]
    assert len(truths) >= 8
    assert sum(not t["incident"] for t in truths) >= 2
    assert sum(t["root_cause_category"] == "novel" for t in truths) >= 1
    assert sum("ambiguous" in t["kind"] for t in truths) >= 2


def test_benchmark_reports_all_metrics():
    rows, m = run_benchmark(HELDOUT, RUNBOOK_DIR)
    assert len(rows) == m["scenarios"] >= 8
    for k in ("detection_precision", "detection_recall", "false_positive_rate", "root_cause_top1",
              "root_cause_top3", "category_top1", "novel_calibrated", "confirmed_wrong", "ttd_median_s"):
        assert k in m


def test_scoring_rules():
    truth = {"id": "x", "incident": True, "onset": "2026-01-01T00:00:00Z", "root_cause_services": ["db"],
             "root_cause_category": "disk_full"}
    pred = {"detected": True, "suspects": [{"service": "api"}, {"service": "db"}], "category": "disk_full",
            "status": "confirmed", "first_flagged": "2026-01-01T00:00:30Z"}
    row = score_one(truth, pred)
    assert row["top1"] is False and row["top3"] is True and row["category_top1"] is True
    assert row["ttd_s"] == 30.0 and row["confirmed_wrong"] is False
    healthy = score_one({"id": "h", "incident": False, "root_cause_services": [], "root_cause_category": None},
                        {**pred, "suspects": []})
    m = aggregate([row, healthy])
    assert m["false_positive_rate"] == 1.0 and m["detection_precision"] == 0.5 and healthy["confirmed_wrong"]

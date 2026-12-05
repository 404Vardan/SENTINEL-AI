import json
import re
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[2]
SCENARIOS = sorted((ROOT / "eval" / "scenarios").iterdir())
RUNBOOKS = sorted((ROOT / "data" / "samples" / "runbooks").glob("*.md"))


def front_matter(path: Path) -> dict:
    text = path.read_text()
    m = re.match(r"^---\n(.*?)\n---\n", text, re.DOTALL)
    assert m, f"{path.name} has no front-matter"
    return yaml.safe_load(m.group(1))


def test_runbooks_have_front_matter_and_sections():
    ids = set()
    for rb in RUNBOOKS:
        fm = front_matter(rb)
        assert fm["id"] == rb.stem
        assert fm["tags"], rb.name
        ids.add(fm["id"])
        text = rb.read_text()
        for section in ("## Symptoms", "## Diagnosis", "## Mitigation"):
            assert section in text, f"{rb.name} missing {section}"
        assert "```" in text
    assert len(ids) == len(RUNBOOKS) >= 9


def test_every_scenario_is_well_formed():
    runbook_ids = {front_matter(rb)["id"] for rb in RUNBOOKS}
    categories = {t for rb in RUNBOOKS for t in front_matter(rb)["tags"]}
    assert len(SCENARIOS) >= 12
    for sc in SCENARIOS:
        exp = json.loads((sc / "expected.json").read_text())
        e = exp["expected"]
        for f in exp["log_files"]:
            assert (sc / "logs" / f).exists()
        assert set(e["must_cite_runbooks"]) <= runbook_ids
        assert set(e["allowed_command_runbooks"]) <= runbook_ids
        if e["root_cause_category"] is not None:
            assert e["root_cause_category"] in categories
            assert exp["signal_log_ids"], sc.name
        for sig in exp["signal_log_ids"]:
            _, fname, line = sig.split(":")
            lines = (sc / "logs" / fname).read_text().splitlines()
            assert 1 <= int(line) <= len(lines)

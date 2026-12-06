"""Copy the measured benchmark results the web /evaluation page shows into web/lib/benchmark.json.

The page must only show numbers from a real `sentinel benchmark` run, so this file is derived from the committed
results in eval/benchmark/ and `--check` (run by the engine test suite) fails if the two drift apart.
"""

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "web" / "lib" / "benchmark.json"
SOURCES = {
    "current": ("v0.3-traffic-norm.json", None),
    "set2_before_fix": ("heldout2-baseline-v0.2.json", "held-out-2 · behavioral"),
}


def build() -> dict:
    out: dict = {"source_files": {}}
    for key, (name, only) in SOURCES.items():
        data = json.loads((ROOT / "eval" / "benchmark" / name).read_text())
        out["source_files"][key] = f"eval/benchmark/{name}"
        out[key] = {only: data[only]} if only else data
    return out


def main() -> int:
    snap = build()
    text = json.dumps(snap, indent=1, ensure_ascii=False) + "\n"
    if "--check" in sys.argv:
        if not OUT.exists() or json.loads(OUT.read_text()) != snap:
            print(f"{OUT} is out of date: run python scripts/benchmark_snapshot.py")
            return 1
        print("benchmark snapshot up to date")
        return 0
    OUT.write_text(text)
    print(f"wrote {OUT}")
    return 0


if __name__ == "__main__":
    sys.exit(main())

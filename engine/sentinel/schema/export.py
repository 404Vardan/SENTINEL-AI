"""Export the public JSON Schemas. Run: python -m sentinel.schema.export"""

from __future__ import annotations

import json
from pathlib import Path

from sentinel.schema.llm_output import LLMTriage
from sentinel.schema.report import IncidentReport

SCHEMA_DIR = Path(__file__).parent
REPORT_SCHEMA_PATH = SCHEMA_DIR / "report.schema.json"
LLM_SCHEMA_PATH = SCHEMA_DIR / "llm_output.schema.json"


def report_schema() -> dict:
    schema = IncidentReport.model_json_schema()
    schema["$id"] = "https://github.com/404Vardan/SENTINEL-AI/schema/incident-report-1.0.json"
    schema["$schema"] = "https://json-schema.org/draft/2020-12/schema"
    return schema


def llm_schema() -> dict:
    return LLMTriage.model_json_schema()


def _dump(obj: dict) -> str:
    return json.dumps(obj, indent=2, sort_keys=True) + "\n"


def main() -> None:
    REPORT_SCHEMA_PATH.write_text(_dump(report_schema()))
    LLM_SCHEMA_PATH.write_text(_dump(llm_schema()))
    print(f"wrote {REPORT_SCHEMA_PATH}\nwrote {LLM_SCHEMA_PATH}")


if __name__ == "__main__":
    main()

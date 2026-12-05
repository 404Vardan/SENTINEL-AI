import json

import jsonschema
import pytest
from pydantic import ValidationError

from sentinel.schema.export import LLM_SCHEMA_PATH, REPORT_SCHEMA_PATH, _dump, llm_schema, report_schema
from sentinel.schema.llm_output import LLMTriage
from sentinel.schema.report import IncidentReport


def minimal_report() -> dict:
    return {
        "schema_version": "1.0",
        "report_id": "0123456789abcdef",
        "generated_at": "2026-11-20T14:30:00Z",
        "generation": {"mode": "deterministic", "engine_version": "0.1.0"},
        "input": {"log_files": ["orders-api.log"], "log_lines": 10, "parsed_events": 10, "runbooks_considered": 9},
        "incident": {
            "title": "Orders API database connection pool exhausted",
            "summary": "...",
            "severity": "SEV2",
            "severity_basis": ["F1"],
            "affected_services": ["orders-api"],
            "time_window": {"start": "2026-11-20T14:12:00Z", "end": "2026-11-20T14:26:00Z"},
        },
        "findings": [
            {
                "id": "F1",
                "type": "root_cause",
                "status": "confirmed",
                "origin": "rule",
                "category": "db_connection_pool_exhaustion",
                "statement": "Connection pool exhausted",
                "confidence": 0.9,
                "evidence": [{"kind": "log", "id": "L:orders-api.log:183", "quote": "Connection is not available"}],
                "reasoning": "Signature db_pool_timeout matched 120 lines",
            }
        ],
        "root_cause": {"primary_finding_id": "F1", "status": "confirmed", "alternatives": []},
        "remediation_checklist": [
            {
                "step": 1,
                "phase": "mitigate",
                "action": "Restart the leaking deployment",
                "command": {
                    "id": "C:db-connection-pool-exhaustion#mitigation:2",
                    "text": "kubectl rollout restart deployment/orders-api -n production",
                    "verbatim": True,
                    "source_doc_id": "D:db-connection-pool-exhaustion#mitigation",
                },
                "risk": "medium",
                "requires_approval": True,
                "origin": "rule",
                "citations": [{"kind": "doc", "id": "D:db-connection-pool-exhaustion#mitigation",
                               "quote": "restart it to release its pool"}],
            }
        ],
        "citations": [
            {"id": "D:db-connection-pool-exhaustion#mitigation", "doc": "db-connection-pool-exhaustion.md",
             "title": "PostgreSQL connection pool exhaustion",
             "section_path": "PostgreSQL connection pool exhaustion > Mitigation", "line_start": 40,
             "line_end": 52, "trust": "bundled"}
        ],
        "security": {"injection_flags": [], "untrusted_sources": [], "redactions": 0},
        "validation": {"passed": True, "rejected_items": [], "ungrounded_claims_removed": 0},
        "limitations": [],
    }


def test_minimal_report_valid_in_pydantic_and_jsonschema():
    data = minimal_report()
    IncidentReport.model_validate(data)
    jsonschema.validate(data, report_schema())


def test_exported_schemas_are_up_to_date():
    assert REPORT_SCHEMA_PATH.read_text() == _dump(report_schema()), "run: python -m sentinel.schema.export"
    assert LLM_SCHEMA_PATH.read_text() == _dump(llm_schema()), "run: python -m sentinel.schema.export"


@pytest.mark.parametrize(
    "mutate",
    [
        lambda d: d.update(unexpected="x"),  # extra top-level field
        lambda d: d["findings"][0].update(evidence=[]),  # finding without evidence
        lambda d: d["remediation_checklist"][0].update(citations=[]),  # step without citation
        lambda d: d["remediation_checklist"][0]["command"].update(verbatim=False),
        lambda d: d["remediation_checklist"][0]["command"].update(id="rm -rf /"),  # not a catalog id
        lambda d: d["findings"][0].update(confidence=1.5),
        lambda d: d["incident"].update(severity="SEV0"),
        lambda d: d["findings"][0].update(status="certain"),
    ],
)
def test_invalid_reports_rejected(mutate):
    data = minimal_report()
    mutate(data)
    with pytest.raises(ValidationError):
        IncidentReport.model_validate(data)
    with pytest.raises(jsonschema.ValidationError):
        jsonschema.validate(data, report_schema())


def test_llm_schema_has_no_free_text_command_field():
    schema = json.dumps(llm_schema())
    assert '"command"' not in schema and '"command_text"' not in schema
    LLMTriage.model_validate({
        "incident_title": "t", "incident_summary": "s", "hypotheses": [], "primary_hypothesis_index": None,
        "remediation": [], "suspected_injection_ids": [],
    })

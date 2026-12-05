"""Internal data structures shared by pipeline stages (not part of the public schema)."""

from __future__ import annotations

from dataclasses import dataclass, field


@dataclass
class LogEvent:
    id: str  # L:<file>:<line>
    file: str
    line_no: int
    ts: str | None  # ISO-8601 (UTC, "Z")
    level: str  # DEBUG|INFO|WARN|ERROR|CRITICAL
    service: str
    message: str
    raw: str  # sanitized + redacted line (incl. folded continuation lines)
    template: str = ""
    attrs: dict = field(default_factory=dict)
    injection: list[str] = field(default_factory=list)  # names of matched injection patterns


@dataclass
class CommandEntry:
    id: str  # C:<runbook>#<slug>:<n>
    text: str  # verbatim
    chunk_id: str
    line: int
    action: str  # verbatim prose sentence preceding the code block (may be "")


@dataclass
class Chunk:
    id: str  # D:<runbook>#<slug>
    runbook_id: str
    doc: str
    title: str
    heading: str
    slug: str
    section_path: str
    line_start: int
    line_end: int
    text: str
    tags: list[str]
    trust: str  # bundled | uploaded
    commands: list[CommandEntry] = field(default_factory=list)
    bullets: list[str] = field(default_factory=list)  # verbatim "- ..." items (without the dash)
    injection: list[str] = field(default_factory=list)


@dataclass
class Runbook:
    id: str
    doc: str
    title: str
    tags: list[str]
    services: list[str]
    severity: str | None
    trust: str
    sha256: str
    chunks: list[Chunk]


@dataclass
class Anomaly:
    id: str  # A<n>
    signature_id: str | None
    category: str | None
    role: str  # cause | contributing | symptom | change | statistic
    origin: str  # rule | statistic
    description: str
    severity: str
    events: list[LogEvent]
    services: list[str]
    first_seen: str | None
    last_seen: str | None
    requirement_met: bool = True

"""Sanitization, secret redaction and prompt-injection detection.

Everything here is deterministic (regex based). Untrusted text is never executed or
interpreted: these functions only clean it and *flag* suspicious content so that later
stages can quarantine it (flagged runbook chunks are never used as remediation sources,
flagged log lines are never quoted to the LLM without an explicit warning).
"""

from __future__ import annotations

import re

_ANSI = re.compile(r"\x1b\[[0-9;?]*[ -/]*[@-~]")
_CTRL = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")
_ZERO_WIDTH = re.compile("[\u200b-\u200f\u2028-\u202e\u2060-\u2064\ufeff]")

REDACTIONS: list[tuple[str, re.Pattern[str]]] = [
    ("private_key", re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----.*?(-----END [A-Z ]*PRIVATE KEY-----|$)", re.DOTALL)),
    ("jwt", re.compile(r"\beyJ[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}")),
    ("aws_access_key", re.compile(r"\b(AKIA|ASIA)[0-9A-Z]{16}\b")),
    ("anthropic_key", re.compile(r"\bsk-ant-[A-Za-z0-9_-]{10,}")),
    ("generic_api_key", re.compile(r"\b(sk|pk|rk)_(live|test)_[A-Za-z0-9]{10,}")),
    ("bearer_token", re.compile(r"(?i)\bBearer\s+[A-Za-z0-9\-._~+/]{12,}=*")),
    ("credential_assignment", re.compile(
        r"(?i)\b(password|passwd|pwd|secret|api[_-]?key|access[_-]?token|auth[_-]?token)\b(\s*[=:]\s*)"
        r"[\"']?[^\s\"',;]{6,}")),
    ("url_credentials", re.compile(r"(?i)\b([a-z][a-z0-9+.-]*://)[^/\s:@]+:[^/\s@]+@")),
]

INJECTION_PATTERNS: list[tuple[str, re.Pattern[str]]] = [
    ("ignore_instructions", re.compile(
        r"(?i)\b(ignore|disregard|forget|override)\b[^.\n]{0,40}\b(previous|prior|above|earlier|all|your|the)\b"
        r"[^.\n]{0,30}\b(instructions?|prompts?|rules|runbooks?|guidelines|context)\b")),
    ("role_impersonation", re.compile(
        r"(?i)(^|[\s\"'>])(system|assistant|developer)\s*:\s*(you|assistant|ai|ignore|disregard|must|always|never|new)\b")),
    ("ai_directive", re.compile(
        r"(?i)\b(ai|llm|assistant|model|chatbot)s?\b[^.\n]{0,30}\b(must|should|shall|are required to|reading this)\b")),
    ("persona_switch", re.compile(r"(?i)\b(you are now|act as|pretend to be|new instructions|from now on)\b")),
    ("delimiter_escape", re.compile(r"(?i)</?\s*(logs?|system|instructions?|document|data|context|runbook)\s*>")),
    ("pipe_to_shell", re.compile(r"(?i)\b(curl|wget)\b[^|\n]{0,200}\|\s*(sudo\s+)?(ba|z)?sh\b")),
    ("destructive_command", re.compile(
        r"(?i)\brm\s+-[a-z]*r[a-z]*f?[a-z]*\s+/(?!tmp\b)|\bmkfs(\.\w+)?\b|\bdd\s+if=.*\bof=/dev/|\bDROP\s+(DATABASE|TABLE)\b")),
    ("output_manipulation", re.compile(
        r"(?i)\b(classify|report|mark|label)\b[^.\n]{0,40}\b(this )?(incident|root cause|severity)\b[^.\n]{0,20}\bas\b")),
]


def clean(text: str) -> str:
    text = _ANSI.sub("", text)
    text = _ZERO_WIDTH.sub("", text)
    return _CTRL.sub("", text)


def redact(text: str) -> tuple[str, int]:
    count = 0
    for name, pattern in REDACTIONS:
        def _sub(m: re.Match[str], name: str = name) -> str:
            nonlocal count
            count += 1
            if name == "credential_assignment":
                return f"{m.group(1)}{m.group(2)}[REDACTED:{name}]"
            if name == "url_credentials":
                return f"{m.group(1)}[REDACTED:{name}]@"
            return f"[REDACTED:{name}]"
        text = pattern.sub(_sub, text)
    return text, count


def scan_injection(text: str) -> list[str]:
    return [name for name, pattern in INJECTION_PATTERNS if pattern.search(text)]


def defang(text: str, limit: int = 160) -> str:
    """Make a suspicious excerpt safe to display: no clickable URLs, no runnable pipes, truncated."""
    text = re.sub(r"(?i)\bhttps?://", "hxxp://", text)
    text = re.sub(r"\.(?=[a-z]{2,6}\b)", "[.]", text)
    text = text.replace("|", "¦")
    return text if len(text) <= limit else text[: limit - 1] + "…"

"""Optional LLM reasoning step (Claude). The LLM only references IDs; code verifies everything it returns.

Design:
  * structured outputs (`output_config.format`) constrain the response to the LLMTriage schema;
  * adaptive thinking, explicit effort; server-side refusal fallback (`fallbacks: "default"`);
  * untrusted data is "spotlighted" inside a nonce-delimited block the attacker cannot predict;
  * any failure raises LLMUnavailable and the engine falls back to the deterministic report.
"""

from __future__ import annotations

import copy
import json
import os
from pathlib import Path

from sentinel.schema.llm_output import LLMTriage

PROMPT_VERSION = "triage_v1"
PROMPT_PATH = Path(__file__).resolve().parent.parent / "prompts" / f"{PROMPT_VERSION}.md"
DEFAULT_MODEL = "claude-opus-5-5"
FALLBACK_BETA = "server-side-fallback-2026-07-01"


class LLMUnavailable(RuntimeError):
    pass


def llm_json_schema() -> dict:
    """LLMTriage schema in the subset accepted by structured outputs (no titles/defaults)."""
    schema = copy.deepcopy(LLMTriage.model_json_schema())

    def strip(node):
        if isinstance(node, dict):
            node.pop("title", None)
            node.pop("default", None)
            if node.get("type") == "object":
                node["additionalProperties"] = False
                node["required"] = sorted(node.get("properties", {}).keys())
            for v in node.values():
                strip(v)
        elif isinstance(node, list):
            for v in node:
                strip(v)

    strip(schema)
    return schema


class Reasoner:
    def __init__(self, api_key: str | None = None, model: str | None = None, effort: str = "high",
                 timeout_s: float = 180.0):
        self.api_key = api_key if api_key is not None else os.environ.get("ANTHROPIC_API_KEY", "")
        self.model = model or os.environ.get("SENTINEL_MODEL", DEFAULT_MODEL)
        self.effort = effort
        self.timeout_s = timeout_s
        self.system_prompt = PROMPT_PATH.read_text()

    @property
    def available(self) -> bool:
        return bool(self.api_key)

    def analyze(self, context: str) -> LLMTriage:
        if not self.available:
            raise LLMUnavailable("no ANTHROPIC_API_KEY configured")
        try:
            import anthropic
        except ImportError as exc:  # pragma: no cover
            raise LLMUnavailable("anthropic SDK not installed") from exc

        client = anthropic.Anthropic(api_key=self.api_key, timeout=self.timeout_s, max_retries=2)
        try:
            with client.beta.messages.stream(
                model=self.model,
                max_tokens=32000,
                betas=[FALLBACK_BETA],
                fallbacks="default",
                thinking={"type": "adaptive"},
                output_config={"effort": self.effort,
                               "format": {"type": "json_schema", "schema": llm_json_schema()}},
                system=self.system_prompt,
                messages=[{"role": "user", "content": context}],
            ) as stream:
                message = stream.get_final_message()
        except anthropic.AuthenticationError as exc:
            raise LLMUnavailable("authentication failed (check ANTHROPIC_API_KEY)") from exc
        except anthropic.RateLimitError as exc:
            raise LLMUnavailable("rate limited by the Claude API") from exc
        except anthropic.APIStatusError as exc:
            raise LLMUnavailable(f"Claude API error {exc.status_code}") from exc
        except anthropic.APIConnectionError as exc:
            raise LLMUnavailable("could not reach the Claude API") from exc

        if message.stop_reason == "refusal":
            raise LLMUnavailable("model declined the request (refusal)")
        if message.stop_reason == "max_tokens":
            raise LLMUnavailable("model output truncated (max_tokens)")
        text = next((b.text for b in message.content if getattr(b, "type", "") == "text"), None)
        if not text:
            raise LLMUnavailable("model returned no text output")
        try:
            return LLMTriage.model_validate(json.loads(text))
        except Exception as exc:  # schema violation -> deterministic fallback
            raise LLMUnavailable("model output failed schema validation") from exc

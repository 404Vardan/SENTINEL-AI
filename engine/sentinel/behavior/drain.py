"""Drain-style online log-template extraction (He et al., "Drain: An Online Log Parsing Approach with Fixed Depth
Tree", ICWS 2017), written from the paper's description with no third-party dependency.

A message is first masked (numbers, hex, IPs, UUIDs, quoted strings become placeholders), split into tokens and
routed through a fixed-depth tree: length -> first token(s) -> leaf. Within a leaf the most similar template
(share of identical tokens at identical positions) absorbs the message if the similarity is above a threshold;
differing positions become the wildcard ``<*>``. Otherwise a new template is created.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

from sentinel.pipeline.parse import template_of

WILDCARD = "<*>"
_HAS_DIGIT = re.compile(r"\d")


@dataclass
class Template:
    id: int
    tokens: list[str]
    count: int = 0
    event_ids: list[str] = field(default_factory=list)

    @property
    def text(self) -> str:
        return " ".join(self.tokens)


class Drain:
    def __init__(self, depth: int = 4, similarity: float = 0.5, max_children: int = 64):
        self.depth = max(depth, 3)
        self.similarity = similarity
        self.max_children = max_children
        self.root: dict = {}
        self.templates: list[Template] = []

    @staticmethod
    def tokenize(message: str) -> list[str]:
        return template_of(message).split()[:60] or ["<empty>"]

    def _leaf(self, tokens: list[str]) -> list[Template]:
        node = self.root.setdefault(len(tokens), {})
        for tok in tokens[: self.depth - 2]:
            key = WILDCARD if (_HAS_DIGIT.search(tok) or tok.startswith("<")) else tok
            if key not in node:
                if len(node) >= self.max_children:  # bounded fan-out: overflow goes to the wildcard branch
                    key = WILDCARD
                node = node.setdefault(key, {})
            else:
                node = node[key]
        return node.setdefault("__leaf__", [])

    def _sim(self, tpl: list[str], tokens: list[str]) -> tuple[float, int]:
        same = sum(a == b for a, b in zip(tpl, tokens, strict=True))
        wild = sum(a == WILDCARD for a in tpl)
        return same / len(tokens), wild

    def add(self, message: str, event_id: str | None = None) -> Template:
        tokens = self.tokenize(message)
        leaf = self._leaf(tokens)
        best, best_key = None, (-1.0, 0)
        for t in leaf:
            key = self._sim(t.tokens, tokens)
            if key[0] > best_key[0] or (key[0] == best_key[0] and key[1] < best_key[1]):
                best, best_key = t, key
        if best is None or best_key[0] < self.similarity:
            best = Template(id=len(self.templates), tokens=list(tokens))
            self.templates.append(best)
            leaf.append(best)
        else:
            best.tokens = [a if a == b else WILDCARD for a, b in zip(best.tokens, tokens, strict=True)]
        best.count += 1
        if event_id is not None:
            best.event_ids.append(event_id)
        return best

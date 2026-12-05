"""Deterministic hybrid retrieval: BM25 over runbook chunks fused (RRF) with category-tag matching.

No embeddings, no network: identical inputs always produce identical rankings (ties broken by chunk id).
"""

from __future__ import annotations

import math
import re
from collections import Counter

from sentinel.pipeline.models import Chunk

STOP = {"a", "an", "and", "are", "as", "at", "be", "by", "for", "from", "has", "have", "if", "in", "into", "is", "it", "its", "of", "on", "or", "that", "the", "this", "to", "was", "were", "will", "with", "when", "then", "than", "not", "no", "can", "may", "must", "should", "all", "any", "each", "per", "via", "your", "you"}
RE_TOKEN = re.compile(r"[a-z][a-z0-9_]{1,}")


def tokenize(text: str) -> list[str]:
    toks = RE_TOKEN.findall(text.lower().replace("-", "_"))
    out: list[str] = []
    for t in toks:
        if t in STOP:
            continue
        out.append(t)
        if "_" in t:
            out.extend(p for p in t.split("_") if len(p) > 1 and p not in STOP)
    return out


class BM25:
    def __init__(self, chunks: list[Chunk], k1: float = 1.4, b: float = 0.75):
        self.chunks = chunks
        self.k1, self.b = k1, b
        self.docs = [Counter(tokenize(c.section_path + "\n" + c.text + "\n" + " ".join(c.tags))) for c in chunks]
        self.lens = [sum(d.values()) for d in self.docs]
        self.avg = (sum(self.lens) / len(self.lens)) if self.lens else 0.0
        df: Counter = Counter()
        for d in self.docs:
            df.update(d.keys())
        n = len(chunks)
        self.idf = {t: math.log(1 + (n - f + 0.5) / (f + 0.5)) for t, f in df.items()}

    def scores(self, query: str) -> list[float]:
        q = tokenize(query)
        out = []
        for d, ln in zip(self.docs, self.lens, strict=True):
            s = 0.0
            for t in q:
                tf = d.get(t, 0)
                if tf:
                    s += self.idf[t] * tf * (self.k1 + 1) / (tf + self.k1 * (1 - self.b + self.b * ln / (self.avg or 1)))
            out.append(s)
        return out


def rank(chunks: list[Chunk], query: str, category: str | None, k: int = 8, rrf_k: int = 60
         ) -> list[tuple[Chunk, float, float]]:
    """Return [(chunk, fused_score, bm25_score)] best first."""
    if not chunks:
        return []
    bm = BM25(chunks).scores(query)
    order_bm = sorted(range(len(chunks)), key=lambda i: (-bm[i], chunks[i].id))
    rank_bm = {i: r for r, i in enumerate(order_bm)}
    fused = []
    for i, c in enumerate(chunks):
        score = 1.0 / (rrf_k + rank_bm[i] + 1) if bm[i] > 0 else 0.0
        if category and category in c.tags:
            score += 1.0 / (rrf_k + 1)
        fused.append((c, score, bm[i]))
    fused = [f for f in fused if f[1] > 0]
    fused.sort(key=lambda f: (-f[1], f[0].id))
    return fused[:k]


def symptom_overlap(chunk: Chunk, text: str) -> set[str]:
    """Informative tokens shared by a runbook (symptoms) chunk and log evidence text."""
    generic = {"error", "errors", "log", "logs", "lines", "such", "service", "services", "request", "requests"}
    return (set(tokenize(chunk.text)) & set(tokenize(text))) - generic

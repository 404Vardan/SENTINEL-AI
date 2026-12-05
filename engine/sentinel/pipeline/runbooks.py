"""Markdown runbook loading, heading-aware chunking and verbatim command extraction.

Chunk = one H2 section (plus an "overview" chunk for the H1 + intro). Headings inside fenced
code blocks are ignored. Every non-comment line of a fenced shell block becomes a catalog
command, copied verbatim; the prose line right before the block is kept (verbatim) as the
action description. Nothing is ever paraphrased.
"""

from __future__ import annotations

import hashlib
import re
from pathlib import Path

import yaml

from sentinel.pipeline.models import Chunk, CommandEntry, Runbook
from sentinel.pipeline.sanitize import clean, scan_injection

MAX_RUNBOOK_BYTES = 512_000
SHELL_LANGS = {"", "bash", "sh", "shell", "console", "zsh", "sql", "psql"}
RE_FRONT = re.compile(r"^---\n(.*?)\n---\n", re.S)
RE_HEADING = re.compile(r"^(#{1,3})\s+(.+?)\s*#*\s*$")
RE_FENCE = re.compile(r"^\s*(```|~~~)\s*([\w+-]*)")
RE_ENUM = re.compile(r"^\s*(\d+[.)]|[-*])\s+")


def slugify(text: str) -> str:
    s = re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")
    return s or "section"


def runbook_id_from_name(name: str) -> str:
    return slugify(Path(name).stem)


def _strip_enum(line: str) -> str:
    return RE_ENUM.sub("", line, count=1).strip()


def parse_runbook(name: str, text: str, trust: str = "bundled") -> Runbook:
    text = clean(text.replace("\r\n", "\n"))[:MAX_RUNBOOK_BYTES]
    sha = hashlib.sha256(text.encode()).hexdigest()
    lines = text.split("\n")
    meta: dict = {}
    body_start = 0
    if m := RE_FRONT.match(text):
        try:
            loaded = yaml.safe_load(m.group(1))
            meta = loaded if isinstance(loaded, dict) else {}
        except yaml.YAMLError:
            meta = {}
        body_start = m.group(0).count("\n")
    rb_id = slugify(str(meta.get("id") or runbook_id_from_name(name)))
    tags = [slugify(str(t)).replace("-", "_") for t in (meta.get("tags") or [])]
    services = [str(s) for s in (meta.get("services") or [])]

    # split into sections on H1/H2 (H3 stays inside its H2), ignoring fenced blocks
    sections: list[tuple[int, str, int, int]] = []  # (level, heading, start_idx, end_idx)
    in_fence = False
    title = str(meta.get("title") or "")
    current: list = [1, title or rb_id, body_start, None]
    for i in range(body_start, len(lines)):
        line = lines[i]
        if RE_FENCE.match(line):
            in_fence = not in_fence
            continue
        if in_fence:
            continue
        hm = RE_HEADING.match(line)
        if hm and len(hm.group(1)) <= 2:
            level, heading = len(hm.group(1)), hm.group(2).strip()
            if level == 1 and not title:
                title = heading
            if i > current[2]:
                sections.append((current[0], current[1], current[2], i - 1))
            current = [level, heading, i, None]
    sections.append((current[0], current[1], current[2], len(lines) - 1))
    title = title or rb_id

    chunks: list[Chunk] = []
    used: dict[str, int] = {}
    for level, heading, start, end in sections:
        while end > start and not lines[end].strip():
            end -= 1
        body = "\n".join(lines[start:end + 1]).strip("\n")
        if not body.strip():
            continue
        slug = "overview" if level == 1 else slugify(heading)
        used[slug] = used.get(slug, 0) + 1
        if used[slug] > 1:
            slug = f"{slug}-{used[slug]}"
        chunk_id = f"D:{rb_id}#{slug}"
        chunk = Chunk(
            id=chunk_id, runbook_id=rb_id, doc=name, title=title, heading=heading, slug=slug,
            section_path=title if level == 1 else f"{title} > {heading}",
            line_start=start + 1, line_end=end + 1, text=body, tags=tags, trust=trust,
            injection=scan_injection(body),
        )
        _extract_commands_and_bullets(chunk, lines, start, end)
        chunks.append(chunk)
    return Runbook(id=rb_id, doc=name, title=title, tags=tags, services=services,
                   severity=meta.get("severity"), trust=trust, sha256=sha, chunks=chunks)


def _extract_commands_and_bullets(chunk: Chunk, lines: list[str], start: int, end: int) -> None:
    in_fence = False
    fence_lang = ""
    last_prose = ""
    pending = ""
    pending_line = 0
    n = 0
    for i in range(start, end + 1):
        line = lines[i]
        fm = RE_FENCE.match(line)
        if fm:
            if not in_fence:
                in_fence, fence_lang = True, fm.group(2).lower()
            else:
                in_fence = False
                last_prose = ""
            continue
        if in_fence:
            if fence_lang not in SHELL_LANGS:
                continue
            stripped = line.strip()
            if not stripped or stripped.startswith("#") or stripped.startswith("--"):
                continue
            if pending:
                pending += "\n" + line
            else:
                pending, pending_line = line.strip(), i + 1
            if stripped.endswith("\\"):
                continue
            n += 1
            chunk.commands.append(CommandEntry(id=f"C:{chunk.runbook_id}#{chunk.slug}:{n}", text=pending,
                                               chunk_id=chunk.id, line=pending_line, action=last_prose))
            pending = ""
            continue
        stripped = line.strip()
        if not stripped or RE_HEADING.match(line):
            continue
        if re.match(r"^\s*[-*]\s+", line):
            chunk.bullets.append(_strip_enum(line))
        last_prose = _strip_enum(line).rstrip(":").strip()


def load_runbook_dir(path: str | Path, trust: str = "bundled") -> list[Runbook]:
    p = Path(path)
    if not p.exists():
        return []
    return [parse_runbook(f.name, f.read_text(errors="replace"), trust) for f in sorted(p.glob("*.md"))]

"""Music-production skills exposed as MCP resources (Batch 10).

`fl://skills` lists every authored skill; `fl://skills/{name}` serves its
SKILL.md verbatim. Files live inside the installed package
(`fl_studio_mcp/skills/<name>/SKILL.md`), so every client reads the same
authored craft. The directory may be partially populated while skills are
authored — anything without a SKILL.md is simply not listed.
"""
from __future__ import annotations

import json
import re
from pathlib import Path

from mcp.server.mcpserver import MCPServer

_SKILLS_DIR = Path(__file__).resolve().parent.parent / "skills"
_NAME_RE = re.compile(r"^[a-z0-9]+(-[a-z0-9]+)*$")


def _skill_dirs() -> list[Path]:
    if not _SKILLS_DIR.is_dir():
        return []
    return sorted(p for p in _SKILLS_DIR.iterdir()
                  if p.is_dir() and (p / "SKILL.md").is_file())


def parse_frontmatter(text: str) -> tuple[dict[str, str], str]:
    """Parse the constrained frontmatter subset the skill conventions allow.

    Top-level `key: value` lines plus a nested `metadata` string map (indented
    `key: value` lines directly under `metadata:`); quoted values are
    unquoted, nested keys flatten to `metadata.key`. Returns ({}, text)
    unchanged when no frontmatter is present — the resource layer never
    hard-fails over authoring style.
    """
    if not text.startswith("---"):
        return {}, text
    lines = text.splitlines()
    if len(lines) < 2 or lines[0].strip() != "---":
        return {}, text
    meta: dict[str, str] = {}
    end = None
    nested: str | None = None
    for i, line in enumerate(lines[1:], start=1):
        if line.strip() == "---":
            end = i
            break
        if line[:1] in (" ", "\t") and nested is not None:
            m = re.match(r"^\s+([A-Za-z0-9_-]+):\s*(.*)$", line)
            if m is None:
                continue
            key, value = m.group(1), m.group(2).strip()
            if len(value) >= 2 and value[0] == value[-1] and value[0] in "\"'":
                value = value[1:-1]
            meta[f"{nested}.{key}"] = value
            continue
        nested = None
        m = re.match(r"^([A-Za-z0-9_-]+):\s*(.*)$", line)
        if m is None:
            continue
        key, value = m.group(1), m.group(2).strip()
        if value == "":
            nested = key if line.startswith(key) else None
            meta[key] = ""
            continue
        if len(value) >= 2 and value[0] == value[-1] and value[0] in "\"'":
            value = value[1:-1]
        meta[key] = value
    if end is None:
        return {}, text
    body = "\n".join(lines[end + 1:])
    return meta, body


def _skill_response(name: str) -> str:
    if _NAME_RE.fullmatch(name) is None:
        raise ValueError("skill name must be lowercase letters/digits/hyphens")
    path = _SKILLS_DIR / name / "SKILL.md"
    if not path.is_file():
        raise FileNotFoundError(f"no skill named {name!r}")
    return path.read_text(encoding="utf-8")


def register(mcp: MCPServer) -> None:
    @mcp.resource(
        "fl://skills",
        name="skills_index",
        title="Music production skills",
        description="Index of authored production skills (name, description, URI).",
        mime_type="application/json",
    )
    def skills_index() -> str:
        entries = []
        for path in _skill_dirs():
            meta, _ = parse_frontmatter((path / "SKILL.md").read_text(encoding="utf-8"))
            # `name` is the directory: it must always resolve through the
            # template, whatever the frontmatter says (conformance pins them
            # equal for authored skills).
            entries.append({
                "name": path.name,
                "title": meta.get("title") or path.name.replace("-", " "),
                "description": meta.get("description", ""),
                "uri": f"fl://skills/{path.name}",
            })
        return json.dumps({"skills": entries}, indent=2)

    @mcp.resource(
        "fl://skills/{name}",
        name="skill_content",
        title="Music production skill",
        description="The full SKILL.md of one authored production skill.",
        mime_type="text/markdown",
    )
    def skill_content(name: str) -> str:
        return _skill_response(name)

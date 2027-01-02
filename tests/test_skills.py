"""Batch 10 skill conformance: spec format, real-action pins, resource serving.

The skills are authored guidance (data), so these tests enforce the parts that
can break clients: agentskills.io frontmatter rules, the one-level references
rule, line budgets, and — most importantly — that every backticked action an
acceptance check names ACTUALLY EXISTS in the tool registry. A check that
names an invented action would send clients dispatching into refusals.
"""
from __future__ import annotations

import re
from pathlib import Path

import pytest
from anyio import run

from fl_studio_mcp.resources.skills import parse_frontmatter, _skill_response, _skill_dirs
from fl_studio_mcp.server import build_app

SKILLS_DIR = Path(__file__).resolve().parent.parent / "src" / "fl_studio_mcp" / "skills"
_NAME_RE = re.compile(r"^[a-z0-9]+(-[a-z0-9]+)*$")
ACTION_RE = re.compile(r"`([a-z][a-z_]*\.[A-Za-z_][A-Za-z0-9_]*)`")


def _skill_paths() -> list[Path]:
    return [p for p in sorted(SKILLS_DIR.iterdir()) if (p / "SKILL.md").is_file()] \
        if SKILLS_DIR.is_dir() else []


def test_all_eight_skills_authored():
    names = {p.name for p in _skill_paths()}
    assert {"harmony-and-progression", "melody-and-motif", "drum-programming-genre",
            "bass-and-groove-lock", "arrangement-architecture", "mixing-balance",
            "mastering-and-delivery", "sound-selection-and-layering"} <= names


@pytest.mark.parametrize("path", _skill_paths(), ids=lambda p: p.name)
def test_skill_frontmatter_and_budget(path):
    text = (path / "SKILL.md").read_text(encoding="utf-8")
    meta, body = parse_frontmatter(text)
    assert meta.get("name") == path.name, "frontmatter name must equal the directory"
    assert _NAME_RE.fullmatch(meta["name"]) and len(meta["name"]) <= 64
    description = meta.get("description", "")
    assert 0 < len(description) <= 1024
    body_lines = body.count("\n") + 1
    assert body_lines < 500, f"{path.name} body is {body_lines} lines (budget 500)"
    refs = path / "references"
    if refs.is_dir():
        for item in refs.iterdir():
            if item.is_dir():
                pytest.fail(f"{path.name}/references must stay one level deep")
    for ref in re.findall(r"\(references/([^)]+)\)", body):
        assert (path / "references" / ref).is_file(), f"dangling reference {ref}"


@pytest.mark.parametrize("path", _skill_paths(), ids=lambda p: p.name)
def test_acceptance_checks_name_only_real_actions(path):
    text = (path / "SKILL.md").read_text(encoding="utf-8")
    for extra in sorted((path / "references").glob("*.md")) if (path / "references").is_dir() else []:
        text += extra.read_text(encoding="utf-8")
    known = set()
    for tool_file in (Path(__file__).resolve().parent.parent / "src" / "fl_studio_mcp" / "tools").glob("*.py"):
        known |= set(re.findall(r'call\(\s*["\']([a-zA-Z_][\w.]*)["\']', tool_file.read_text(encoding="utf-8")))
    referenced = set(ACTION_RE.findall(text))
    unknown = {a for a in referenced if a not in known}
    assert not unknown, f"{path.name} names nonexistent actions: {sorted(unknown)}"


def test_mastering_delivery_targets_are_sourced_and_apple_is_flagged():
    skill = SKILLS_DIR / "mastering-and-delivery" / "SKILL.md"
    if not skill.is_file():
        pytest.fail("mastering-and-delivery skill missing")
    text = skill.read_text(encoding="utf-8")
    normalized = text.replace("−", "-")
    assert "-14 LUFS" in normalized and "-1 dBTP" in normalized
    assert "BS.1770-5" in normalized, "the current algorithm revision must be named"
    apple = re.search(r"Apple[^\n]*(verified|unverified|Digital Masters)", text)
    # Apple's -1 dBTP ceiling is verified from the Apple Digital Masters brochure; the -16 LUFS
    # figure is documented as a third-party-measured community default (b21 audit) - either way
    # the guide must keep naming its sources.
    assert apple, "Apple claims must stay explicitly sourced or flagged"


def test_skills_serve_through_the_mcp_server():
    if not _skill_paths():
        pytest.fail("no skills authored")

    async def exercise():
        app = build_app()
        resources = await app.list_resources()
        assert "fl://skills" in {str(r.uri) for r in resources}
        index = await app.read_resource("fl://skills")
        body = index[0].content if isinstance(index, list) else index.content
        text = getattr(body, "text", str(body))
        for path in _skill_paths():
            assert path.name in text
        name = _skill_paths()[0].name
        served = await app.read_resource(f"fl://skills/{name}")
        raw = served[0].content if isinstance(served, list) else served.content
        assert getattr(raw, "text", str(raw)).startswith("---")
        with pytest.raises(Exception):
            await app.read_resource("fl://skills/Nope-Missing")

    run(exercise)


def test_skill_response_helper_roundtrip():
    dirs = _skill_dirs()
    assert dirs, "no skills authored"
    first = dirs[0]
    text = _skill_response(first.name)
    meta, _ = parse_frontmatter(text)
    assert meta.get("name") == first.name


def test_parse_frontmatter_supports_nested_metadata_map():
    text = "---\nname: demo-skill\ndescription: Does a thing.\nmetadata:\n  genre: techno\n  bpm: \"134\"\n---\n# Body\n"
    meta, body = parse_frontmatter(text)
    assert meta["name"] == "demo-skill"
    assert meta["metadata.genre"] == "techno"
    assert meta["metadata.bpm"] == "134"
    assert body.startswith("# Body")


# --- batch14: reference files serve through the TOOL (tunnel connectors have no resources) ---


def _payload(result):
    payload = result.structured_content
    if payload:
        return payload
    import json as _json

    return _json.loads(result.content[0].text)


def test_skill_reference_files_serve_through_the_tool(monkeypatch):
    monkeypatch.setenv("FLMCP_TOOLSETS", "all")

    async def exercise():
        from mcp import Client

        async with Client(build_app()) as client:
            result = await client.call_tool("fl_skill_read", {
                "name": "sound-selection-and-layering",
                "file": "references/instruments-and-plugins.md"})
            assert not result.is_error
            payload = _payload(result)
            assert payload["file"] == "references/instruments-and-plugins.md"
            assert len(payload["text"]) > 500  # the instruments map is substantial

    run(exercise)


def test_skill_reference_traversal_and_missing_files_are_refused(monkeypatch):
    monkeypatch.setenv("FLMCP_TOOLSETS", "all")

    async def exercise():
        from mcp import Client

        async with Client(build_app()) as client:
            for bad in ("../../../Documents/secret.md", "references/../../device_FLStudioMCP.py",
                        "references/no-such-file.md"):
                result = await client.call_tool("fl_skill_read", {
                    "name": "sound-selection-and-layering", "file": bad})
                assert result.is_error, f"fl_skill_read accepted {bad!r}"
                blob = result.content[0].text
                assert "relative path of simple names" in blob or "Unknown file" in blob

    run(exercise)


def test_skill_read_without_file_still_serves_skill_md(monkeypatch):
    monkeypatch.setenv("FLMCP_TOOLSETS", "all")

    async def exercise():
        from mcp import Client

        async with Client(build_app()) as client:
            result = await client.call_tool("fl_skill_read", {
                "name": "sound-selection-and-layering"})
            assert not result.is_error
            payload = _payload(result)
            assert payload["text"].startswith("---")
            assert "file" not in payload

    run(exercise)

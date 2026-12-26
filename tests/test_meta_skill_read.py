"""fl_skill_read is security-bearing (traversal guards, bounds) and ships in
the flat catalog served to remote clients — every guard branch gets a pin.

The tool duplicates, more strictly, the resource layer's validation, so the
resource tests in test_skills.py protect none of it (test-gap audit P1)."""

from __future__ import annotations

import pytest
from mcp.server.mcpserver.exceptions import ToolError

from fl_studio_mcp.tools import meta


@pytest.fixture()
def skill_tools():
    from test_fl_windows import Registrar

    reg = Registrar()
    meta.register(reg, lambda: {})
    return reg.tools


def _shadow_skills(monkeypatch, tmp_path) -> None:
    """Point the tool's package-relative skills dir at a scratch tree.

    The function derives the base from Path(__file__).parents[1]; patching the
    module __file__ keeps every test off the real installed skills directory."""
    fake_pkg = tmp_path / "pkg"
    (fake_pkg / "skills").mkdir(parents=True)
    monkeypatch.setattr(meta, "__file__", str(fake_pkg / "tools" / "meta.py"))
    return fake_pkg


@pytest.mark.parametrize(
    "name", ["../x", "A/B", "Drum-Programming", "a" * 65, ".hidden", "under_score", "a/b/c"]
)
def test_invalid_names_fail_closed_before_any_path_work(skill_tools, name):
    with pytest.raises(ToolError, match="lowercase letters, digits and hyphens"):
        skill_tools["fl_skill_read"](name=name)


def test_regex_boundary_is_inclusive_then_existence_decides(skill_tools):
    # 64 characters is regex-valid; only the missing skill refuses, proving the
    # length boundary itself passes (65 is refused by the regex above).
    with pytest.raises(ToolError, match="Unknown skill"):
        skill_tools["fl_skill_read"](name="a" * 64)


def test_listing_mode_returns_the_authored_skills_sorted(skill_tools):
    result = skill_tools["fl_skill_read"]()
    names = result["skills"]
    assert names == sorted(names)
    assert "drum-programming-genre" in names
    import re

    for name in names:
        assert re.fullmatch(r"[a-z0-9][a-z0-9-]{0,63}", name)


def test_valid_skill_read_returns_text(skill_tools):
    result = skill_tools["fl_skill_read"](name="drum-programming-genre")
    assert result["name"] == "drum-programming-genre"
    assert isinstance(result["text"], str) and result["text"]
    assert "path" in result


def test_read_is_byte_bounded_and_never_buffers_the_whole_file(tmp_path, monkeypatch, skill_tools):
    pkg = _shadow_skills(monkeypatch, tmp_path)
    big = pkg / "skills" / "big"
    big.mkdir()
    (big / "SKILL.md").write_bytes(b"A" * 70000)

    from pathlib import Path

    def _no_full_read(self, *args, **kwargs):
        raise AssertionError("read_text buffers the whole file before truncation")

    monkeypatch.setattr(Path, "read_text", _no_full_read)
    result = skill_tools["fl_skill_read"](name="big")
    # 65536 bytes read, decoded with replacement: ASCII content maps 1:1.
    assert len(result["text"]) == 65536


def test_symlinked_skill_dir_is_refused_by_containment(tmp_path, monkeypatch, skill_tools):
    pkg = _shadow_skills(monkeypatch, tmp_path)
    outside = tmp_path / "outside"
    outside.mkdir()
    (outside / "SKILL.md").write_text("outside the package", encoding="utf-8")
    link = pkg / "skills" / "evil"
    try:
        link.symlink_to(outside, target_is_directory=True)
    except OSError:
        pytest.skip("symlink creation denied on this host")
    with pytest.raises(ToolError, match="Unknown skill"):
        skill_tools["fl_skill_read"](name="evil")


def test_read_errors_map_to_tool_error(tmp_path, monkeypatch, skill_tools):
    pkg = _shadow_skills(monkeypatch, tmp_path)
    skill = pkg / "skills" / "locked"
    skill.mkdir()
    (skill / "SKILL.md").write_bytes(b"content")

    from pathlib import Path

    real_open = Path.open

    def refusing_open(self, *args, **kwargs):
        if self.name == "SKILL.md":
            raise PermissionError(13, "denied")
        return real_open(self, *args, **kwargs)

    monkeypatch.setattr(Path, "open", refusing_open)
    with pytest.raises(ToolError, match="Cannot read skill"):
        skill_tools["fl_skill_read"](name="locked")


def test_listing_errors_map_to_tool_error(tmp_path, monkeypatch, skill_tools):
    _shadow_skills(monkeypatch, tmp_path)

    from pathlib import Path

    def refusing_iterdir(self):
        raise PermissionError(13, "denied")

    monkeypatch.setattr(Path, "iterdir", refusing_iterdir)
    with pytest.raises(ToolError, match="Cannot list skills"):
        skill_tools["fl_skill_read"]()

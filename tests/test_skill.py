"""The translation skill ships its own copy of the language reference; it must match the package's."""
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def test_skill_format_copy_is_current():
    pkg = (ROOT / "src" / "knitsim" / "docs" / "format.md").read_text(encoding="utf-8")
    skill = (ROOT / "skills" / "knitsim-translate" / "format.md").read_text(encoding="utf-8")
    assert skill == pkg, "run: cp src/knitsim/docs/format.md skills/knitsim-translate/format.md"


def test_skill_has_frontmatter():
    text = (ROOT / "skills" / "knitsim-translate" / "SKILL.md").read_text(encoding="utf-8")
    assert text.startswith("---\nname: knitsim-translate\ndescription: ")

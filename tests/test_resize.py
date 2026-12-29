"""Resizing: a new size column scaled from an existing one, the knitter's gauge, and a check of the result."""
from pathlib import Path

from knitsim.dsl.parser import parse
from knitsim.resize import resize

HERE = Path(__file__).parent

BEANIE = '''pattern "Two sizes"
sizes: small, large
gauge: 20 sts x 28 rounds = 10 cm
section body: in the round
  cast on 80 (100)
  repeat round: *k2, p2* to end
    until length 10 (12) cm
  sts: 80 (100)
section crown:
  round: *k2, k2tog* to end
  sts: 60 (75)
  bind off: gather
'''


def test_scaled_size_added_and_gauge_replaced():
    r = resize(BEANIE, "large", 1.2, (22, 30), "mine")
    p = parse(r.source)
    assert p.sizes == ["small", "large", "mine"]
    assert "cast on 80 (100, 120)" in r.source
    assert "until length 10 (12, 12) cm" in r.source          # lengths are kept
    assert "gauge: 22 sts x 30 rounds = 10 cm" in r.source
    assert r.source.startswith("#") and not [d for d in r.diagnostics if d["severity"] == "error"]   # 120 -> 90 adds up
    assert "all add up" in r.source


def test_problems_are_listed_with_file_line_numbers():
    r = resize(BEANIE, "small", 1.025, None, "odd")            # 82 sts is not a multiple of 4: the crown round fails
    assert "cast on 80 (100, 82)" in r.source
    assert any(d["severity"] == "error" for d in r.diagnostics)
    lines = r.source.splitlines()
    for d in r.diagnostics:
        if d["line"]:
            assert f"line {d['line']}" in r.source
            assert not lines[d["line"] - 1].startswith("#")      # points into the pattern, past the comment block


def test_single_size_pattern_gets_a_sizes_line():
    src = (HERE / "patterns" / "stockinette_flat.knit").read_text(encoding="utf-8")
    r = resize(src, "one", 1.5, None, "wide")
    p = parse(r.source)
    assert p.sizes == ["one", "wide"]
    assert "sizes: one, wide" in r.source

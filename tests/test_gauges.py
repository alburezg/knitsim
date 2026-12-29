from pathlib import Path

import pytest

from knitsim.checker import check_size
from knitsim.dsl.ast import PatternError
from knitsim.dsl.parser import parse, parse_file
from knitsim.physical import Physics, dimensions

HERE = Path(__file__).parent


def test_second_gauge_overrides_factors():
    p = parse_file(HERE / "patterns" / "rib_gauge.knit")
    assert len(p.extra_gauges) == 1 and p.extra_gauges[0].kind == "rib1x1"
    res = check_size(p, p.sizes[0])
    dims = dimensions(p, res.graph, Physics(p))
    cuff = next(s for s in dims.sections if s.name == "cuff")
    # 25 sts / 10 cm on 4 mm, worked on 3.5 mm -> 4 mm * 3.5/4 = 3.5 mm per stitch
    assert cuff.kind == "rib1x1"
    assert cuff.stitch_w == pytest.approx(100 / 25 * 3.5 / 4)
    assert any("rib1x1 gauge" in d.message for d in res.diagnostics)


def test_second_gauge_needs_stitch_pattern():
    text = ('pattern "x"\ngauge: 20 sts x 28 rows = 10 cm\ngauge: 22 sts x 28 rows = 10 cm\n'
            "section a: flat\n  cast on 4\n  row: k4\n")
    with pytest.raises(PatternError) as e:
        parse(text)
    assert e.value.line == 3


def test_format_doc_example_checks_clean():
    """The worked example in docs/format.md must stay valid."""
    import re
    doc = (HERE.parent / "src" / "knitsim" / "docs" / "format.md").read_text(encoding="utf-8")
    ex = re.search(r"```\n(pattern \"Small hat\".*?)```", doc, re.S).group(1)
    p = parse(ex)
    assert p.ease_mm == pytest.approx(-40)
    for size in p.sizes:
        res = check_size(p, size)
        assert not [d for d in res.diagnostics if d.severity == "error"], size


def test_unblocked_gauge_shrinks_on_washing_for_wool():
    base = 'pattern "w"\nyarn: "Some wool", worsted, 200 m / 100 g\nsection a: flat\n  cast on 20\n  rows 1-10: k20\n'
    p1 = parse('gauge: 20 sts x 28 rows = 10 cm\n' + base)
    p2 = parse('gauge: 20 sts x 28 rows = 10 cm, unblocked\n' + base)
    assert not p1.gauge.unblocked and p2.gauge.unblocked
    d1 = dimensions(p1, check_size(p1, "one").graph, Physics(p1))
    d2 = dimensions(p2, check_size(p2, "one").graph, Physics(p2))
    assert d2.sections[0].width_max == pytest.approx(d1.sections[0].width_max * 3.8 / 4.1)
    assert d2.sections[0].length == pytest.approx(d1.sections[0].length * 5.0 / 5.3)
    assert any("after washing" in n for n in d2.notes)
    p3 = parse('gauge: 20 sts x 28 rows = 10 cm, unblocked\n' + base.replace("Some wool", "Acrylic yarn"))
    d3 = dimensions(p3, check_size(p3, "one").graph, Physics(p3))
    assert d3.sections[0].width_max == pytest.approx(d1.sections[0].width_max)


def test_clustered_decreases_warn():
    p = parse('pattern "c"\ngauge: 20 sts x 28 rows = 10 cm\nsection a: in the round\n  cast on 40\n'
              "  round 1: k to end\n  round 2: *k2tog* x6, k to end\n")
    res = check_size(p, "one")
    assert any(d.severity == "warning" and "side by side" in d.message for d in res.diagnostics)

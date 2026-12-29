import json

import pytest
from conftest import HERE

from knitsim.checker import check, check_size
from knitsim.cli import main
from knitsim.dsl.parser import parse_file
from knitsim.export_json import to_json
from knitsim.physical import Physics, dimensions

STATED_CIRC_CM = {"youth": 38.5, "adult": 47.5}


@pytest.mark.parametrize("size", ["youth", "adult"])
def test_beanie_counts(beanie, size):
    r = check_size(beanie, size)
    g = r.graph
    assert not [d for d in r.diagnostics if d.severity == "error"]
    # pattern's own stitch counts
    assert [(a.expected, a.actual) for a in g.assertions] == \
        [(60, 60), (20, 20), (12, 12)] if size == "youth" else [(76, 76), (20, 20), (12, 12)]
    body = g.section_courses("body")
    assert len(body) == (17 if size == "youth" else 21)
    assert all(len(l.parents) <= 2 for l in g.loops)
    assert g.closed_by == "gather"
    assert len(g.courses[-1].loops) == 12


@pytest.mark.parametrize("size", ["youth", "adult"])
def test_beanie_consumption_and_circumference(beanie, size):
    r = check_size(beanie, size)
    g = r.graph
    for c in g.courses[1:]:
        used = sorted(p for i in c.loops for p in g.loops[i].parents)
        assert used == sorted(g.courses[c.index - 1].loops)
    dims = dimensions(beanie, g, Physics(beanie))
    body = next(s for s in dims.sections if s.name == "body")
    assert body.width_start / 10 == pytest.approx(STATED_CIRC_CM[size], rel=0.10)


def test_beanie_json_roundtrip(beanie):
    r = check_size(beanie, "adult")
    dims = dimensions(beanie, r.graph, Physics(beanie))
    d = json.loads(to_json(r.graph, dims))
    assert len(d["loops"]) == len(r.graph.loops)
    assert d["sections"][0]["kind"] == "rib1x1"
    assert d["loops"][100][0] == 100


def test_broken_beanie_single_error():
    p = parse_file(HERE / "patterns" / "broken_beanie.knit")
    for r in check(p):
        errs = [d for d in r.diagnostics if d.severity == "error"]
        assert len(errs) == 1 and errs[0].line == 8, errs


def test_cli_render(beanie, tmp_path):
    from conftest import BEANIE
    assert main(["render", str(BEANIE), "--size", "youth", "--out", str(tmp_path)]) == 0
    html = (tmp_path / "rhinebeck_beanie" / "youth_report.html").read_text(encoding="utf-8")
    for s in ("brim", "body", "crown", "no errors"):
        assert s in html
    assert (tmp_path / "rhinebeck_beanie" / "youth_chart.svg").exists()
    assert main(["check", str(HERE / "patterns" / "broken_beanie.knit")]) == 1

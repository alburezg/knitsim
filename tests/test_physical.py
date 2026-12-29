import json
from pathlib import Path

import pytest

from knitsim.dsl.parser import parse
from knitsim.interpreter import interpret
from knitsim.physical import FACTORS, Physics, base_gauge, dimensions

H = 'pattern "t"\ngauge: 18 sts x 28 rows = 10 cm\n'


def test_base_gauge():
    g = base_gauge(parse(H + "section a:\n  cast on 2\n"))
    assert g.stitch_w == pytest.approx(100 / 18) and g.row_h == pytest.approx(100 / 28)


def test_factor_table_matches_csv():
    assert 0.6 < FACTORS["rib1x1"]["width"] < 0.85
    assert FACTORS["stockinette"]["width"] == 1.0
    csv = Path(__file__).resolve().parents[2] / "data" / "knitdb" / "swatches.csv"
    if not csv.exists():
        pytest.skip("KnitDB CSV not present")
    import csv as _csv
    rows = {r["simpleName"]: r for r in _csv.DictReader(open(csv, encoding="utf-8"))}
    st, rib = rows["2_1_004Stockinette"], rows["3_3_009k1p1rib"]
    assert FACTORS["rib1x1"]["width"] == pytest.approx(
        float(rib["Relaxed Width (mm)"]) / float(st["Relaxed Width (mm)"]), abs=1e-3)


def test_swatch_dimensions():
    p = parse(H + "section a: flat\n  cast on 20\n  rows 1-10: k to end\n")
    phys = Physics(p)
    g = interpret(p, "one", phys)
    d = dimensions(p, g, phys)
    s = d.sections[0]
    assert s.kind == "garter"                  # knit every row, flat
    p2 = parse(H + "section a: flat, stitch stockinette\n  cast on 20\n  rows 1-10: k to end\n")
    phys2 = Physics(p2)
    d2 = dimensions(p2, interpret(p2, "one", phys2), phys2)
    s2 = d2.sections[0]
    assert s2.width_start == pytest.approx(111.1, abs=0.1)
    assert s2.length == pytest.approx(35.7, abs=0.1)


def test_needle_scaling_and_rib_factor():
    p = parse(H.replace("10 cm", "10 cm on main") + "needles: main 4.5 mm, rib 3.75 mm\n"
              "section a: in the round, needles rib\n  cast on 20\n  rounds 1-4: *k1, p1* to end\n")
    phys = Physics(p)
    g = interpret(p, "one", phys)
    d = dimensions(p, g, phys)
    s = d.sections[0]
    assert s.kind == "rib1x1" and s.classified
    assert s.stitch_w == pytest.approx(100 / 18 * 3.75 / 4.5 * FACTORS["rib1x1"]["width"])


def test_classification():
    def kind(body, flat=False):
        p = parse(H + f"section a: {'flat' if flat else 'in the round'}\n  cast on 12\n" + body)
        phys = Physics(p)
        g = interpret(p, "one", phys)
        return dimensions(p, g, phys).sections[0].kind
    assert kind("  rounds 1-4: k to end\n") == "stockinette"
    assert kind("  rounds 1-4: {k2, p2} to end\n") == "rib2x2"
    assert kind("  round 1: {k1, p1} to end\n  round 2: {p1, k1} to end\n  repeat rounds 1-2 x2 more\n") == "seed"
    assert kind("  rows 1-4: k to end\n", flat=True) == "garter"
    assert kind("  row 1: k to end\n  row 2: p to end\n  repeat rows 1-2 x2 more\n", flat=True) == "stockinette"

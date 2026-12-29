"""Cast off inside rows, holders, short rows, multi-row 'until', 'work' and colours."""
from pathlib import Path

from knitsim.checker import check_size
from knitsim.dsl.parser import parse, parse_file

PAT = Path(__file__).parent / "patterns"


def run(name, size="one"):
    res = check_size(parse_file(PAT / name), size)
    return res.graph, [d for d in res.diagnostics if d.severity == "error"]


def counts(g):
    return [(c.label, len(c.loops)) for c in g.courses]


def test_cast_off_and_holders():
    g, errs = run("shaping.knit")
    assert errs == []
    cs = {c.label: c for c in g.courses}
    assert len(cs["row 3"].loops) == 17 and len(cs["row 3"].bound_off) == 3
    assert len(cs["row 4"].loops) == 14
    assert [n for lab, n in counts(g) if lab.startswith("cast off 2")] == [12, 10]
    # neck: 3 + (4 cast off) + 3, then each side worked on its own and bound off
    neck = [n for lab, n in counts(g)][7:]
    assert neck == [6, 3, 3, 3, 3]
    assert g.closed_by == "bind off"
    # the two sides have different parents (no sharing)
    sideA = g.courses[8].loops; sideB = g.courses[10].loops
    pa = {p for i in sideA for p in g.loops[i].parents}
    pb = {p for i in sideB for p in g.loops[i].parents}
    assert pa.isdisjoint(pb)


def test_short_rows_turn_where_they_should():
    g, errs = run("shortrows.knit")
    assert errs == []
    assert [n for _, n in counts(g)] == [12, 11, 10, 9, 8, 10, 12]
    assert [c.turned for c in g.courses] == [False, True, True, True, True, False, False]
    wrapped = [lp for lp in g.loops if "wrapped" in lp.mods]
    assert len(wrapped) == 4
    # the full rows pick up the stitches left behind at each turn
    par6 = {g.loops[p].course for i in g.courses[6].loops for p in g.loops[i].parents}
    assert par6 == {5, 3, 1}
    par5 = {g.loops[p].course for i in g.courses[5].loops for p in g.loops[i].parents}
    assert par5 == {4, 2, 0}


def test_multirow_until_ending_ws_and_colours():
    g, errs = run("multirow.knit")
    assert errs == []
    # 4 cm at 5 mm per row = 8 rows, ending with a WS row, then one 'work' row
    assert len(g.courses) == 10
    assert g.courses[8].rs is False
    cols = [g.loops[c.loops[0]].colour for c in g.courses[1:9]]
    assert cols == ["a", "b"] * 4
    # 'work to end' on a RS row after a purled WS row knits
    assert all(g.loops[i].kind == "k" for i in g.courses[-1].loops)


def test_work_as_set_keeps_rib_and_garter():
    p = parse('pattern "w"\ngauge: 20 sts x 20 rows = 10 cm\nsection a: flat\n  cast on 6\n'
              '  row 1: *k1, p1* x3\n  row 2: work to end\n  row 3: work to end\nsection b:\n'
              '  row 1: k to end\n  row 2: work to end\n  bind off\n')
    g = check_size(p, "one").graph
    faces = lambda c: "".join(g.loops[i].face for i in g.courses[c].loops)
    assert faces(2) == "kpkpkp" and faces(3) == "kpkpkp"      # rib stays rib on the WS
    assert faces(5) == "pppppp"                                 # garter: purl back after a knit row


def test_parser_accepts_pattern_wording():
    p = parse('pattern "w"\ngauge: 20 sts x 20 rows = 10 cm\nsection a: flat\n  cast on 10\n'
              '  row: bind off 2 sts, k to end\n  row: bo 2, p3, wrap and turn\n  row: k to end\n'
              '  cast off 1 st at beg of next 2 rows\n  hold rem sts as x\n  take x, starting ws\n  row: p to end\n  bind off\n')
    g = check_size(p, "one").graph
    assert [d for d in g.diagnostics if d.severity == "error"] == []


def test_pieces_seams_and_layout():
    import numpy as np
    from knitsim.geometry import build_shape
    from knitsim.physical import Physics, dimensions
    g, errs = run("mini_sweater.knit")
    assert errs == []
    assert g.pieces == ["back", "front", "sleeve_left", "sleeve_right", "neckband"]
    assert len(g.seams) == 8 and all(s.a and s.b for s in g.seams)
    assert "front_right_shoulder" in g.named_edges
    assert [len(sm.a) for sm in g.seams[:2]] == [8, 8]
    pu = next(c for c in g.courses if c.picked_from)
    assert len(pu.loops) == 44 and sum(1 for q in pu.picked_from if q < 0) == 18   # 18 held back-neck sts knitted (40 - 6 - 16)
    p = parse_file(PAT / "mini_sweater.knit")
    dims = dimensions(p, g, Physics(p))
    sh = build_shape(g, dims, iters=300)
    F = sh.flat
    piece_of = {s.name: s.piece for s in g.sections}
    pc = np.array([piece_of[lp.section] for lp in g.loops])
    # front face up (thickness axis is the third stored coordinate), back face down
    assert F[pc == "front", 2].mean() > 0 > F[pc == "back", 2].mean()
    # sleeves lie clear of the body, one on each side
    bx = F[(pc == "front") | (pc == "back"), 0]
    for sl in ("sleeve_left", "sleeve_right"):
        sx = F[pc == sl, 0]
        assert sx.min() > bx.max() - 50 or sx.max() < bx.min() + 50, sl   # a 12 cm sleeve top sewn to a 7 cm armhole overlaps a little


def test_until_sts_with_block_and_zero_extra_rows(tmp_path):
    def run(until):
        src = ('pattern "u"\ngauge: 20 sts x 28 rows = 10 cm\n'
               'section a: flat\n  cast on 10\n  row 1: kfb, k to last 1, kfb\n  row 2: p to end\n'
               '  repeat rows 1-2 until sts 16\n  sts: 16\n'
               f'  row 3: k to end\n  row 4: p to end\n  repeat rows 3-4 until length {until} cm\n  bind off\n')
        f = tmp_path / "u.knit"; f.write_text(src, encoding="utf-8")
        r = check_size(parse_file(str(f)), "one")
        assert [d for d in r.diagnostics if d.severity == "error"] == []
        g = r.graph
        assert len(g.courses[-2].loops) == 16         # 'until sts' worked through plain purl rows
        return sum(1 for c in g.courses if c.label and c.label.startswith(("row 3", "row 4")))
    assert run(1) == 2            # already longer than 1 cm when the repeat is reached: no extra rows
    n = run(3.5)                  # whole passes of the block until the section is 3.5 cm long
    assert n > 2 and n % 2 == 0


def test_stepped_cast_off_edge_is_ordered_across_the_fabric(tmp_path):
    """'cast off 4 at beg of next 4 rows': the first half of that edge is one shoulder, not rows 1 and 2."""
    f = tmp_path / "s.knit"
    f.write_text('pattern "s"\ngauge: 20 sts x 28 rows = 10 cm\nsection body: flat\n  cast on 30\n'
                 '  row 1: k to end\n  row 2: p to end\nsection shoulders:\n'
                 '  cast off 4 sts at beg of next 4 rows\n  bind off as neck\n'
                 'section strap: flat\n  cast on 8\n  row: k to end\n  bind off as top\n'
                 'seam first 8 sts of cast off edge of shoulders to top\n', encoding="utf-8")
    r = check_size(parse_file(str(f)), "one")
    assert [d for d in r.diagnostics if d.severity == "error"] == []
    g = r.graph
    rows = {c.index: c for c in g.courses if c.section == "shoulders"}
    first_half = g.seams[0].a
    assert len(first_half) == 8
    # a cast-off stitch is the loop consumed, which sits in the course below the cast-off row:
    # rows 1 and 3 (both at the right-side right) consume loops of the courses two apart
    from_rows = sorted({g.loops[l].course for l in first_half})
    assert len(from_rows) == 2 and from_rows[1] - from_rows[0] == 2
    assert from_rows[0] == min(rows) - 1


def test_seam_edge_reversed():
    from knitsim.dsl.parser import parse
    from knitsim.checker import check_size
    src = ('pattern "r"\ngauge: 20 sts x 28 rows = 10 cm\n'
           'piece a\nsection body: flat\n  cast on 6\n  rows 1-8: k to end\n  bind off\n'
           'piece b\nsection body: flat\n  cast on 6\n  rows 1-8: k to end\n  bind off\n'
           'seam left edge of a.body to right edge of b.body reversed\n')
    res = check_size(parse(src), "one")
    assert not [d for d in res.diagnostics if d.severity == "error"]
    fwd = check_size(parse(src.replace(" reversed", "")), "one").graph.seams[0]
    rev = res.graph.seams[0]
    assert rev.a == fwd.a and rev.b == fwd.b[::-1]


def test_over_shoulder_pullover_lays_out_as_a_pullover():
    """A one-piece pullover (back up, sleeves cast on and knitted in, fronts down from the shoulders):
    fronts face up over the back, the loose sleeve cast-ons spread to their width beside the yoke, the
    hems hang below the shoulders, and side seams written in knitting order still close."""
    import numpy as np
    from knitsim.geometry import build_shape
    from knitsim.physical import Physics, dimensions
    g, errs = run("over_shoulder.knit")
    assert errs == []
    p = parse_file(PAT / "over_shoulder.knit")
    dims = dimensions(p, g, Physics(p))
    sh = build_shape(g, dims, iters=400)
    F = sh.flat
    piece_of = {s.name: s.piece for s in g.sections}
    pc = np.array([piece_of[lp.section] for lp in g.loops])
    sec = np.array([lp.section for lp in g.loops])
    assert F[pc == "back", 2].mean() < 0
    for f in ("front_left", "front_right", "front"):
        assert F[pc == f, 2].mean() > 0, f
    sw = 5.0                                                     # stitch width at 20 sts / 10 cm
    for s in ("back.sleeve_co_right", "back.sleeve_co_left"):
        span = np.ptp(F[sec == s, 0])
        assert 0.7 * 5 * sw < span < 1.4 * 5 * sw, (s, span)      # 6 loops, not bunched, not torn
    yoke_y = F[sec == "back.yoke", 1].mean()
    assert F[sec == "back.hem", 1].mean() < yoke_y and F[sec == "front.body", 1].mean() < yoke_y
    # the garment is T-shaped: the yoke rows are wider than the hems
    assert np.ptp(F[sec == "back.yoke", 0]) > 1.5 * np.ptp(F[sec == "back.hem", 0])
    # side seams closed (written in knitting order, oriented by the layout)
    for sm in g.seams[2:]:
        d = np.linalg.norm(F[sm.a] .mean(axis=0) - F[sm.b].mean(axis=0))
        assert d < 3 * sw, (sm.label, d)

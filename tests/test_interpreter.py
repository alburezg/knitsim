from conftest import HERE, run

from knitsim.dsl.parser import parse_file
from knitsim.interpreter import compress, interpret

H = 'pattern "t"\ngauge: 20 sts x 20 rows = 10 cm\n'


def test_flat_stockinette():
    p = parse_file(HERE / "patterns" / "stockinette_flat.knit")
    g = interpret(p, "one", lambda g, s: 10.0)
    assert not g.errors
    assert len(g.courses) == 5 and len(g.loops) == 50
    assert [c.rs for c in g.courses[1:]] == [True, False, True, False]
    # each loop's parent is in the previous course
    for lp in g.loops[10:]:
        assert len(lp.parents) == 1 and g.loops[lp.parents[0]].course == lp.course - 1
    # turning the work: first stitch of row 2 sits on the last stitch of row 1
    r1, r2 = g.courses[1].loops, g.courses[2].loops
    assert g.loops[r2[0]].parents == [r1[-1]]


def test_decrease_round():
    g = run(H + "section a: in the round\n  cast on 8\n  round: *k2tog* x4\n")
    assert not g.errors
    last = g.course_loops(1)
    assert len(last) == 4 and all(len(l.parents) == 2 for l in last)


def test_more_means_additional():
    g = run(H + "section a: in the round\n  cast on 8\n  round: *k1, p1* x3 more\n")
    assert not g.errors and len(g.courses[1].loops) == 8
    g = run(H + "section a: in the round\n  cast on 6\n  round 1: k to end\n  round 2: p to end\n  repeat rounds 1-2 x2 more\n")
    assert len(g.courses) == 1 + 2 + 4
    g = run(H + "section a: in the round\n  cast on 6\n  round 1: k to end\n  round 2: p to end\n  repeat rounds 1-2 x2\n")
    assert len(g.courses) == 1 + 2 + 2


def test_brace_divisibility_error():
    g = run(H + "section a: in the round\n  cast on 9\n  round: {k1, p1} to end\n")
    assert any("whole number" in d.message for d in g.errors)


def test_sm_without_marker():
    g = run(H + "section a: in the round\n  cast on 8\n  round: k3, sm, k5\n")
    assert any("no marker" in d.message for d in g.errors)


def test_markers_carried_and_removed():
    g = run(H + "section a: in the round\n  cast on 12\n  round: *k3, pm* x3, k3\n  round 1: *k to m, sm* x4\n"
            "  round: k to end\n  round: *k to m, rm* x4\n")
    assert not g.errors
    assert g.courses[1].markers == [3, 6, 9]
    assert g.courses[2].markers == [3, 6, 9]
    assert g.courses[3].markers == [3, 6, 9]          # carried implicitly by "k to end"
    assert g.courses[4].markers == []


def test_decrease_across_marker_is_error():
    g = run(H + "section a: in the round\n  cast on 8\n  round: k3, pm, k5\n  round: k2, k2tog, k4\n")
    assert any("across a marker" in d.message for d in g.errors)


def test_until_length_with_stub():
    g = run(H + "section a: in the round\n  cast on 6\n  repeat round: k to end\n    until length 3 cm\n", row_h=10.0)
    assert len(g.courses) == 1 + 3


def test_until_sts():
    g = run(H + "section a: in the round\n  cast on 16\n  repeat round: *k2tog, k to m* x1\n    until sts 12\n")
    assert not g.errors and len(g.courses[-1].loops) == 12


def test_repeat_reexecutes_targets():
    g = run(H + "section a: in the round\n  cast on 16\n  round 1: k2tog, k to end\n  repeat rounds 1-1 x3 more\n")
    assert [len(c.loops) for c in g.courses] == [16, 15, 14, 13, 12]


def test_unworked_stitches_reported():
    g = run(H + "section a: in the round\n  cast on 10\n  round: k8\n")
    assert any("2 left unworked" in d.message for d in g.errors)


def test_increases():
    g = run(H + "section a: in the round\n  cast on 4\n  round: *k1, m1* x4\n  round: *kfb* x8\n")
    assert not g.errors
    assert [len(c.loops) for c in g.courses] == [4, 8, 16]


def test_compress():
    assert compress(["k", "p"] * 4) == "{k1, p1} ×4"
    assert compress(["k", "k", "k", "sm"]) == "k3, sm"

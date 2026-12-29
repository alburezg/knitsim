import pytest

from knitsim.dsl.ast import BraceRepeat, PatternError, SimpleOp, StarRepeat
from knitsim.dsl.parser import parse, parse_ops

HDR = 'pattern "t"\nsizes: s, m\ngauge: 18 sts x 28 rows = 10 cm\n'


def test_header():
    p = parse(HDR + 'yarn: "Wool", worsted, 183 m / 100 g\nneedles: main 4.5 mm, rib 3.75 mm\nsection a: flat\n  cast on 10 (12)\n')
    assert p.sizes == ["s", "m"]
    assert p.gauge.sts == 18 and p.gauge.rows == 28 and p.gauge.per_mm == 100
    assert p.yarn.m_per_100g == pytest.approx(183)
    assert p.needles == {"main": 4.5, "rib": 3.75}
    assert p.sections[0].stmts[0].n.values == (10, 12)


def test_gauge_inches():
    p = parse('pattern "t"\ngauge: 18 sts x 28 rounds = 4 in in texture on main\nneedles: main 4.5 mm\nsection a:\n  cast on 4\n')
    assert p.gauge.per_mm == pytest.approx(101.6)
    assert p.gauge.kind == "texture" and p.gauge.needle == "main"


@pytest.mark.parametrize("txt", ["k15", "k 15", "K15", "k 15 (15)"])
def test_count_forms(txt):
    (op,) = parse_ops(txt, 1, 2)
    assert isinstance(op, SimpleOp) and op.name == "k" and op.count.iget(0) == 15


def test_glued_names():
    ops = parse_ops("k2tog, ssk, m1l, sl1 wyif, k1 tbl, sk2p", 1, 1)
    assert [o.name for o in ops] == ["k2tog", "ssk", "m1l", "sl", "k", "sk2p"]
    assert ops[3].mods == ("wyif",) and ops[4].mods == ("tbl",)


def test_targets_and_repeats():
    ops = parse_ops("*ssk, k to 2 before m, k2tog, sm* x4 (8 sts dec'd)", 1, 1)
    star = ops[0]
    assert isinstance(star, StarRepeat) and star.times.iget(0) == 4
    assert star.ops[1].target.kind == "before_m" and star.ops[1].target.n.iget(0) == 2
    assert ops[1].text == "8 sts dec'd"
    (b,) = parse_ops("{p1, k1} to 1 st before m", 1, 1)
    assert isinstance(b, BraceRepeat) and b.target.kind == "before_m"
    (s,) = parse_ops("*k1, p1* to end", 1, 1)
    assert isinstance(s, BraceRepeat) and s.target.kind == "end"


def test_size_values_must_match():
    with pytest.raises(PatternError, match="3 values"):
        parse(HDR + "section a:\n  cast on 10 (12, 14)\n")


def test_unknown_op_reports_line_and_col():
    with pytest.raises(PatternError) as e:
        parse(HDR + "section a:\n  cast on 10\n  row: k2, frob3, k5\n")
    assert e.value.line == 6 and "frob" in e.value.msg and e.value.col


def test_comments_ignored_and_repeat_until():
    p = parse(HDR + "section a: in the round  # comment\n  cast on 10\n  repeat round: k to end\n    until length 2 (3) cm\n")
    ru = p.sections[0].stmts[1]
    assert ru.cond == "length" and ru.value.values == (20.0, 30.0)


def test_until_must_follow_repeat():
    with pytest.raises(PatternError, match="until"):
        parse(HDR + "section a:\n  cast on 10\n  until length 2 cm\n")


def test_repeat_single_labelled_round():
    from knitsim.dsl.parser import parse
    from knitsim.checker import check_size
    src = 'pattern "g"\ngauge: 20 sts x 28 rounds = 10 cm\nsection a: in the round\n  cast on 10\n  round 1: k to end, m1\n  repeat round 1 x3 more\n  sts: 14\n  bind off\n'
    res = check_size(parse(src), "one")
    assert not [d for d in res.diagnostics if d.severity == "error"]

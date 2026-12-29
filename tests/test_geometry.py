import base64
from pathlib import Path
import json
import re

import numpy as np
import pytest

from knitsim.checker import check_size
from knitsim.dsl.parser import parse
from knitsim.geometry import build_shape
from knitsim.physical import Physics, dimensions
from knitsim.render.viewer_html import size_payload, viewer_html

HAT = '''pattern "Small hat"
gauge: 20 sts x 28 rounds = 10 cm
needles: main 4 mm
section brim: in the round, folded
  cast on 40
  rounds 1-12: *k1, p1* to end
section body:
  rounds 1-10: k to end
section crown:
  round: *k2tog, k3* to end
  round: k to end
  round: *k2tog, k2* to end
  round: *k2tog, k1* to end
  round: *k2tog* to end
  bind off: gather
'''


@pytest.fixture(scope="module")
def hat():
    p = parse(HAT)
    res = check_size(p, p.sizes[0])
    assert not [d for d in res.diagnostics if d.severity == "error"]
    dims = dimensions(p, res.graph, Physics(p))
    return p, res, dims, build_shape(res.graph, dims, head_circ_mm=dims.max_width + 40, iters=400)


def test_shape_is_finite_and_sized(hat):
    p, res, dims, sh = hat
    n = len(res.graph.loops)
    assert sh.relaxed.shape == (n, 3) and sh.worn.shape == (n, 3)
    assert np.isfinite(sh.relaxed).all() and np.isfinite(sh.worn).all()
    assert sh.triangles.max() < n and len(sh.triangles) > n
    # folded brim: total height well below the knitted length
    assert sh.stats["relaxed_height_mm"] < dims.total_length


def test_fold_flips_lower_half_of_brim(hat):
    p, res, dims, sh = hat
    g = res.graph
    brim = g.section("brim")
    brim_ids = [lid for c in g.courses[brim.first_course:brim.last_course + 1] for lid in c.loops]
    frac = sh.flipped[brim_ids].mean()
    assert 0.35 < frac < 0.65
    assert not sh.flipped[g.courses[-1].loops].any()


def test_gather_closes_crown(hat):
    p, res, dims, sh = hat
    last = res.graph.courses[-1].loops
    P = sh.relaxed[last]
    radius = np.linalg.norm(P[:, :2] - P[:, :2].mean(axis=0), axis=1).max()
    assert radius < dims.sections[0].stitch_w * 3


def test_worn_pose_stays_outside_head(hat):
    p, res, dims, sh = hat
    hd = sh.head
    W = sh.worn
    z = np.maximum(W[:, 2] - hd["z1"], 0.0) / hd["c"]          # 0 on the straight part of the head
    x, y = W[:, 0] / hd["a"], W[:, 1] / hd["b"]
    f = x * x + y * y + z * z
    assert f[W[:, 2] > 0].min() > 0.98


def test_viewer_html_is_self_contained(hat):
    p, res, dims, sh = hat
    html = viewer_html(p, [size_payload(res.graph, dims, sh, [])], "small_hat")
    assert "data:text/javascript;base64," in html
    assert "http://" not in html.split("<script type=\"importmap\">")[1].split("</script>")[0]
    data = json.loads(re.search(r'<script id="knitdata" type="application/json">(.*?)</script>', html, re.S).group(1))
    s = data["sizes"][0]
    pos = np.frombuffer(base64.b64decode(s["relaxed"]), np.float32)
    assert pos.size == 3 * len(res.graph.loops)
    assert set(data["kinds"]) >= {"co", "k", "p", "k2tog"}


def test_viewer_shows_wrong_side_rows_from_the_right_side():
    """Stockinette worked flat (k RS, p WS) must look all-knit on the right side."""
    p = parse('pattern "s"\ngauge: 20 sts x 28 rows = 10 cm\nsection a: flat\n  cast on 6\n'
              "  rows 1-4: k6\n  row 5: k6\n  row 6: p6\n")
    res = check_size(p, p.sizes[0])
    dims = dimensions(p, res.graph, Physics(p))
    sh = build_shape(res.graph, dims, iters=50)
    s = size_payload(res.graph, dims, sh, [])
    face = np.frombuffer(base64.b64decode(s["face"]), np.uint8)
    last = res.graph.courses[-1].loops            # row 6, purled on the WS
    assert (face[last] == 0).all()                # 0 = knit on the RS
    row4 = res.graph.courses[4].loops             # garter-like rows 1-4 (knit every row): row 4 is WS
    assert (face[row4] == 1).all()                # knit on the WS shows purl on the RS


def test_flat_pose_is_two_thin_layers(hat):
    p, res, dims, sh = hat
    F = sh.flat
    assert F is not None and F.shape == sh.relaxed.shape
    # stored as (x, length, thickness): the thickness spread is a few yarn diameters, the width about half
    # the widest circumference
    thick = F[:, 2].max() - F[:, 2].min()
    width = F[:, 0].max() - F[:, 0].min()
    assert thick < 0.15 * width
    assert 0.35 * dims.max_width < width < 0.65 * dims.max_width


def test_short_row_heel_bends_the_tube():
    """A sock heel: after the short rows the foot's axis must turn away from the heel side."""
    from knitsim.dsl.parser import parse_file
    from knitsim.checker import check_size
    from knitsim.physical import Physics, dimensions
    from knitsim import geometry as G
    import numpy as np
    src = Path(__file__).parent / "patterns" / "sock_heel.knit"
    p = parse_file(str(src))
    g = check_size(p, p.sizes[0]).graph
    dims = dimensions(p, g, Physics(p))
    w, h, _ = G._section_sizes(g, dims)
    frames = {}
    G._initial(g, w, h, G._u_param(g), frames)
    first = g.courses[1].loops[0]
    last = g.courses[-1].loops[0]
    d0, d1 = frames["d"][first], frames["d"][last]
    assert abs(float(d0 @ np.array([0, 0, 1.0])) - 1) < 1e-9
    assert float(d0 @ d1) < 0.8            # the axis turned by more than 35 degrees


def test_seamed_flat_section_is_laid_out_as_a_tube(tmp_path):
    from knitsim.dsl.parser import parse_file
    from knitsim.checker import check_size
    from knitsim.physical import Physics, dimensions
    from knitsim import geometry as G
    import numpy as np
    f = tmp_path / "t.knit"
    f.write_text('pattern "t"\ngauge: 20 sts x 28 rows = 10 cm\nsection leg: flat\n  cast on 40\n'
                 '  row 1: k to end\n  row 2: p to end\n  repeat rows 1-2 x5 more\n  bind off\n'
                 'seam left edge of leg to right edge of leg\n', encoding="utf-8")
    p = parse_file(str(f))
    g = check_size(p, "one").graph
    assert g.seams[0].closes == "leg"
    dims = dimensions(p, g, Physics(p))
    w, h, _ = G._section_sizes(g, dims)
    P = G._initial(g, w, h, G._u_param(g))
    row = np.array(g.courses[3].loops)
    r = np.linalg.norm(P[row][:, :2] - P[row][:, :2].mean(0), axis=1)
    assert r.std() < 0.05 * r.mean()       # a ring, not a strip

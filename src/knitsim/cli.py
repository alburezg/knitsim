"""Command line: python -m knitsim {new,check,expand,render,json,serve} pattern.knit [--size S]"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

from .checker import check_size
from .dsl.ast import PatternError
from .dsl.parser import parse_file
from .export_json import to_json
from .physical import Physics, dimensions
from .pipeline import render_pattern, slug as _slug
from .render.chart_svg import chart_svg
from .render.report_html import report_html
from .render.schematic_svg import schematic_svg


def main(argv: list[str] | None = None) -> int:
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except Exception:
        pass
    ap = argparse.ArgumentParser(prog="knitsim", description="Hand-knitting pattern simulator")
    sub = ap.add_subparsers(dest="cmd", required=True)
    for name, hlp in [("check", "check stitch counts and report problems"),
                      ("expand", "print every course written out"),
                      ("render", "write chart, schematic, HTML report and JSON"),
                      ("json", "print the stitch graph as JSON"),
                      ("serve", "open the pattern in the local web app: edit, render, view"),
                      ("new", "write a commented template pattern to start from"),
                      ("resize", "add a size for your own cast-on and gauge, and check it")]:
        sp = sub.add_parser(name, help=hlp)
        sp.add_argument("pattern", nargs="?" if name == "serve" else None)
        if name == "new":
            sp.add_argument("--example", default="new_pattern_template",
                            help="which shipped example to copy (default: an annotated hat template)")
            continue
        if name == "resize":
            sp.add_argument("--size", required=True, help="the pattern size to derive the new one from")
            sp.add_argument("--scale", type=float, help="multiply every stitch and row count by this (e.g. 1.1)")
            sp.add_argument("--cast-on", type=int, help="instead of --scale: the wanted cast-on of the first section")
            sp.add_argument("--gauge", help="your gauge per 10 cm as STSxROWS, e.g. 22x30 (default: keep the pattern's)")
            sp.add_argument("--name", default="custom", help="name of the new size (default custom)")
            sp.add_argument("--out", help="file to write (default: print to stdout)")
            continue
        if name == "serve":
            sp.add_argument("--port", type=int, default=8765, help="port on localhost (default 8765)")
            sp.add_argument("--no-browser", action="store_true", help="do not open a browser tab")
            continue
        sp.add_argument("--size", help="size name (default: all sizes; json/expand: first size)")
        if name == "render":
            sp.add_argument("--out", default="out", help="output folder (default: out)")
            sp.add_argument("--head", help="head circumference in cm for the 'on a head' pose, one value or one "
                                           "per size separated by commas (default: largest circumference minus the pattern's "
                                           "'ease:', or / 0.85 if it gives none)")
            sp.add_argument("--no-3d", action="store_true", help="skip the 3D shape and viewer")
            sp.add_argument("--public", action="store_true",
                            help="write only the 3D viewer, without the pattern text inside it (for putting on the web)")
            sp.add_argument("--all-shapes", action="store_true",
                            help="build the 3D shape of every size (default: the middle size only, with the measurements of all)")
            sp.add_argument("--iters", type=int, default=1500, help="relaxation iterations (default 1500)")
        if name == "check":
            sp.add_argument("--quiet", action="store_true", help="hide info lines")
    a = ap.parse_args(argv)

    if a.cmd == "new":
        from .server import example, example_names
        if a.example not in example_names():
            print(f"unknown example {a.example!r}; shipped: {', '.join(example_names())}")
            return 1
        dest = Path(a.pattern)
        if dest.exists():
            print(f"{dest} exists already; not overwritten")
            return 1
        dest.write_text(example(a.example), encoding="utf-8")
        print(f"wrote {dest}: edit it, then  knitsim serve {dest}")
        return 0

    if a.cmd == "serve":
        from .server import serve
        return serve(Path(a.pattern) if a.pattern else None, port=a.port, open_browser=not a.no_browser)

    if a.cmd == "resize":
        from .resize import resize
        path = Path(a.pattern)
        src = path.read_text(encoding="utf-8")
        try:
            scale = a.scale
            if a.cast_on:
                pattern = parse_file(path)
                res = check_size(pattern, a.size)
                first = next((len(c.loops) for c in res.graph.courses if c.loops), None)
                if not first:
                    print("could not find the cast-on of the first section"); return 1
                scale = a.cast_on / first
            if not scale:
                print("give --scale or --cast-on"); return 1
            g = tuple(float(x) for x in a.gauge.lower().split("x")) if a.gauge else None
            r = resize(src, a.size, scale, g, a.name)
        except PatternError as e:
            print(f"{path}:{e.line}: error: {e.msg}"); return 1
        if a.out:
            Path(a.out).write_text(r.source, encoding="utf-8")
            print(f"wrote {a.out}: size {r.size}, counts x{r.scale:.3f}, {len(r.diagnostics)} problem(s) to fix (listed at the top of the file)")
        else:
            sys.stdout.write(r.source)
        return 1 if any(d["severity"] == "error" for d in r.diagnostics) else 0

    path = Path(a.pattern)
    try:
        pattern = parse_file(path)
    except PatternError as e:
        print(f"{path}:{e.line}: error: {e.msg}" + (f" (column {e.col})" if e.col else ""))
        return 1
    except FileNotFoundError:
        print(f"{path}: file not found")
        return 1
    if a.size and a.size not in pattern.sizes:
        print(f"unknown size {a.size!r}; this pattern has: {', '.join(pattern.sizes)}")
        return 1

    if a.cmd in ("json", "expand"):
        sizes = [a.size or pattern.sizes[0]]
    else:
        sizes = [a.size] if a.size else pattern.sizes

    heads: dict[str, float] = {}
    if a.cmd == "render" and a.head:
        vals = [float(v) * 10 for v in a.head.split(",")]
        if len(vals) == 1:
            vals = vals * len(pattern.sizes)
        if len(vals) != len(pattern.sizes):
            print(f"--head needs 1 or {len(pattern.sizes)} values")
            return 1
        heads = dict(zip(pattern.sizes, vals))
    if a.cmd == "render":
        ro = render_pattern(pattern, sizes, iters=a.iters, three_d=not a.no_3d, heads_mm=heads, public=a.public, shapes="all" if a.all_shapes else "one")
        out = Path(a.out) / _slug(pattern.name)          # reports, charts and data in a folder per pattern
        if not a.public:
            out.mkdir(parents=True, exist_ok=True)
        for so in ro.sizes:
            if a.public:
                print(f"{so.size}: {len(so.errors)} error(s)")
                continue
            g, dims, res = so.result.graph, so.dims, so.result
            base = out / f"{_slug(so.size)}"
            Path(f"{base}_chart.svg").write_text(chart_svg(g), encoding="utf-8")
            Path(f"{base}_schematic.svg").write_text(schematic_svg(dims, f"{pattern.name} — {so.size}"), encoding="utf-8")
            Path(f"{base}_report.html").write_text(report_html(pattern, g, dims, res.diagnostics, path.name), encoding="utf-8")
            Path(f"{base}.json").write_text(to_json(g, dims, {"sizes": pattern.sizes, "source": str(path)}), encoding="utf-8")
            print(f"{so.size}: {len(so.errors)} error(s); wrote {base}_report.html, _chart.svg, _schematic.svg, .json")
        if ro.viewer:
            rendered = [so.size for so in ro.sizes if so.payload]
            name = _slug(pattern.name) + ("" if len(rendered) == len(pattern.sizes) else "_" + _slug(rendered[0]))
            p3d = Path(a.out) / f"{name}.html"             # the 3D viewer sits at the top level
            p3d.parent.mkdir(parents=True, exist_ok=True)
            p3d.write_text(ro.viewer, encoding="utf-8")
            print(f"3D viewer: {p3d}")
        return 1 if ro.any_errors else 0

    any_err = False
    for size in sizes:
        res = check_size(pattern, size)
        g = res.graph
        errs = [d for d in res.diagnostics if d.severity == "error"]
        any_err |= bool(errs)
        if a.cmd == "check":
            print(f"== {pattern.name} — size {size}: {len(errs)} error(s)")
            for d in res.diagnostics:
                if a.quiet and d.severity == "info":
                    continue
                print("  " + d.format(path.name))
        elif a.cmd == "expand":
            for c in g.courses:
                print(f"{c.section:>10} | {c.label:<26} | {len(c.loops):>4} | {c.expanded}")
        elif a.cmd == "json":
            dims = dimensions(pattern, g, Physics(pattern))
            print(to_json(g, dims, {"sizes": pattern.sizes, "source": str(path)}))
    return 1 if any_err else 0


if __name__ == "__main__":
    raise SystemExit(main())

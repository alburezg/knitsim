"""`python -m knitsim serve [pattern.knit]`: a small local web app (standard library only).

One page on localhost: the `.knit` source in an editor on the left, the 3D viewer on the right. "Render"
checks the pattern and rebuilds the viewer; problems are listed with their line numbers; "Save" writes the
source back to the file it was opened from. Nothing leaves the machine: the server binds to 127.0.0.1 and
serves only this page, its render requests and the reports.
"""
from __future__ import annotations

import json
import threading
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from importlib import resources
from pathlib import Path
from urllib.parse import parse_qs, urlparse

from .dsl.ast import PatternError
from .dsl.parser import parse
from .pipeline import RenderOutput, render_pattern
from .resize import resize
from .render.chart_svg import chart_svg
from .render.report_html import report_html

def example(name: str = "plain_beanie") -> str:
    """One of the patterns shipped with the package (src/knitsim/examples)."""
    return (resources.files("knitsim") / "examples" / f"{name}.knit").read_text(encoding="utf-8")


def example_names() -> list[str]:
    folder = resources.files("knitsim") / "examples"
    return sorted(f.name[:-5] for f in folder.iterdir() if f.name.endswith(".knit"))


EXAMPLE_NAME = "plain_beanie"


class _State:
    def __init__(self, path: Path | None):
        self.path = path
        self.last: RenderOutput | None = None
        self.lock = threading.Lock()

    def source(self) -> str:
        if self.path and self.path.exists():
            return self.path.read_text(encoding="utf-8")
        return example(EXAMPLE_NAME)


def _diag_list(ro: RenderOutput) -> list[dict]:
    out = []
    for so in ro.sizes:
        for d in so.result.diagnostics:
            out.append({"size": so.size, "severity": d.severity, "line": d.line, "message": d.message})
    return out


def make_handler(state: _State):
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, fmt, *args):          # quiet
            pass

        def _send(self, body: bytes | str, ctype="text/html; charset=utf-8", status=200):
            if isinstance(body, str):
                body = body.encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(body)

        def _json(self, obj, status=200):
            self._send(json.dumps(obj), "application/json; charset=utf-8", status)

        def do_GET(self):
            url = urlparse(self.path)
            if url.path == "/":
                page = (resources.files("knitsim") / "viewer" / "app.html").read_text(encoding="utf-8")
                name = state.path.name if state.path else "(unsaved example)"
                self._send(page.replace("__FILENAME__", name))
            elif url.path == "/source":
                self._send(state.source(), "text/plain; charset=utf-8")
            elif url.path == "/examples":
                self._json(example_names())
            elif url.path == "/example":
                name = parse_qs(url.query).get("name", [EXAMPLE_NAME])[0]
                if name not in example_names():
                    self._send("no such example", "text/plain", 404)
                    return
                self._send(example(name), "text/plain; charset=utf-8")
            elif url.path == "/help":
                import html as _html
                text = (resources.files("knitsim") / "docs" / "format.md").read_text(encoding="utf-8")
                self._send("<!DOCTYPE html><meta charset='utf-8'><title>knitsim: the pattern language</title>"
                           "<pre style='font:13px/1.45 ui-monospace,Consolas,monospace;white-space:pre-wrap;max-width:110ch;margin:2em auto'>"
                           + _html.escape(text) + "</pre>")
            elif url.path == "/viewer":
                with state.lock:
                    v = state.last.viewer if state.last else None
                self._send(v or "<p style='font-family:sans-serif;padding:2em'>Nothing rendered yet.</p>")
            elif url.path == "/report":
                size = parse_qs(url.query).get("size", [None])[0]
                with state.lock:
                    ro = state.last
                so = next((s for s in (ro.sizes if ro else []) if s.size == size), None)
                if so is None:
                    self._send("no such size", "text/plain", 404)
                    return
                html = report_html(ro.pattern, so.result.graph, so.dims, so.result.diagnostics,
                                   state.path.name if state.path else "")
                self._send(html)
            elif url.path == "/chart":
                size = parse_qs(url.query).get("size", [None])[0]
                with state.lock:
                    ro = state.last
                so = next((s for s in (ro.sizes if ro else []) if s.size == size), None)
                if so is None:
                    self._send("no such size", "text/plain", 404)
                    return
                self._send(chart_svg(so.result.graph), "image/svg+xml")
            else:
                self._send("not found", "text/plain", 404)

        def _body(self) -> dict:
            n = int(self.headers.get("Content-Length", "0"))
            return json.loads(self.rfile.read(n).decode("utf-8") or "{}")

        def do_POST(self):
            url = urlparse(self.path)
            if url.path == "/render":
                req = self._body()
                src = req.get("source", "")
                try:
                    pattern = parse(src)
                except PatternError as e:
                    self._json({"ok": False, "diagnostics": [
                        {"size": "", "severity": "error", "line": e.line, "message": e.msg}]})
                    return
                sizes = req.get("sizes") or None
                if sizes:
                    sizes = [s for s in sizes if s in pattern.sizes] or None
                iters = int(req.get("iters") or 800)
                ro = render_pattern(pattern, sizes, iters=iters, three_d=not req.get("no_3d"),
                                    shapes="all" if req.get("all_shapes") else "one")
                with state.lock:
                    state.last = ro
                self._json({"ok": True, "pattern": pattern.name, "sizes": pattern.sizes,
                            "rendered": [s.size for s in ro.sizes if s.payload],
                            "diagnostics": _diag_list(ro), "has_viewer": ro.viewer is not None,
                            "measurements": [{"size": s.size, "total_length_cm": round(s.dims.total_length / 10, 1),
                                              "max_width_cm": round(s.dims.max_width / 10, 1),
                                              "yarn_m": round(s.dims.yarn_m)} for s in ro.sizes]})
            elif url.path == "/resize":
                # {source, size, scale, sts, rows, name, note} -> a pattern with a new size column for the knitter's measures
                req = self._body()
                try:
                    g = (float(req["sts"]), float(req["rows"])) if req.get("sts") and req.get("rows") else None
                    r = resize(req.get("source", ""), req.get("size", ""), float(req.get("scale") or 1),
                               g, req.get("name") or "custom", req.get("note") or "")
                except (PatternError, ValueError, KeyError) as e:
                    self._json({"ok": False, "message": getattr(e, "msg", str(e))})
                    return
                self._json({"ok": True, "source": r.source, "size": r.size, "diagnostics": r.diagnostics})
            elif url.path == "/save":
                req = self._body()
                if not state.path:
                    self._json({"ok": False, "message": "no file: start the app with a pattern file to save into"})
                    return
                state.path.write_text(req.get("source", ""), encoding="utf-8")
                self._json({"ok": True, "path": str(state.path)})
            else:
                self._send("not found", "text/plain", 404)

    return Handler


def serve(path: Path | None, port: int = 8765, open_browser: bool = True) -> int:
    state = _State(path)
    srv = ThreadingHTTPServer(("127.0.0.1", port), make_handler(state))
    url = f"http://127.0.0.1:{port}/"
    print(f"knitsim: editing {path if path else 'the built-in example'} at {url}  (Ctrl+C to stop)")
    if open_browser:
        threading.Timer(0.5, lambda: webbrowser.open(url)).start()
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        srv.server_close()
    return 0

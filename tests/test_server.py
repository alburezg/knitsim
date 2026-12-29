"""The local web app: serves the page, renders a pattern, reports errors, saves."""
import json
import threading
import urllib.request
from http.server import ThreadingHTTPServer
from pathlib import Path

import pytest

from knitsim.server import _State, make_handler

HERE = Path(__file__).parent


@pytest.fixture
def app(tmp_path):
    src = (HERE / "patterns" / "stockinette_flat.knit").read_text(encoding="utf-8")
    path = tmp_path / "edit.knit"
    path.write_text(src, encoding="utf-8")
    srv = ThreadingHTTPServer(("127.0.0.1", 0), make_handler(_State(path)))
    t = threading.Thread(target=srv.serve_forever, daemon=True)
    t.start()
    yield f"http://127.0.0.1:{srv.server_address[1]}", path
    srv.shutdown()
    srv.server_close()


def _post(url, obj):
    req = urllib.request.Request(url, data=json.dumps(obj).encode(), headers={"Content-Type": "application/json"})
    return json.load(urllib.request.urlopen(req, timeout=120))


def test_page_and_source(app):
    url, path = app
    page = urllib.request.urlopen(url + "/").read().decode()
    assert "<textarea" in page and "edit.knit" in page
    assert urllib.request.urlopen(url + "/source").read().decode() == path.read_text(encoding="utf-8")


def test_render_viewer_report_and_save(app):
    url, path = app
    src = path.read_text(encoding="utf-8")
    j = _post(url + "/render", {"source": src, "iters": 50})
    assert j["ok"] and j["has_viewer"] and j["rendered"] == j["sizes"]
    assert not [d for d in j["diagnostics"] if d["severity"] == "error"]
    viewer = urllib.request.urlopen(url + "/viewer").read().decode()
    assert "<canvas" in viewer or "three" in viewer
    report = urllib.request.urlopen(url + "/report?size=" + j["sizes"][0]).read().decode()
    assert "Checks" in report or "check" in report.lower()
    j2 = _post(url + "/save", {"source": src + "\n# edited\n"})
    assert j2["ok"] and path.read_text(encoding="utf-8").endswith("# edited\n")


def test_render_reports_parse_error(app):
    url, _ = app
    j = _post(url + "/render", {"source": "pattern \"x\"\nsection a:\n  cast on 4\n  row: k 2, zz\n"})
    assert not j["ok"] or any(d["severity"] == "error" for d in j["diagnostics"])


def test_resize_route(app):
    url, path = app
    src = path.read_text(encoding="utf-8")
    j = _post(url + "/resize", {"source": src, "size": "one", "scale": 1.5, "sts": 24, "rows": 32, "name": "custom"})
    assert j["ok"] and j["size"] == "custom" and "sizes: one, custom" in j["source"]
    assert "gauge:" in j["source"] and "24 sts" in j["source"]
    j2 = _post(url + "/resize", {"source": src, "size": "nope", "scale": 1.5})
    assert not j2["ok"] and "nope" in j2["message"]

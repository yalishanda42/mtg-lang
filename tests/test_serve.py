"""mtglang serve: the converter's live API and the convert.json route."""
import json
import threading
import urllib.error
import urllib.request
from http.server import ThreadingHTTPServer
from pathlib import Path

import pytest

ROOT = Path(__file__).parent.parent


@pytest.fixture(scope="module")
def server(tmp_path_factory):
    from mtglang.serve import make_handler
    out = tmp_path_factory.mktemp("site")
    (out / "index.html").write_text("<html></html>")
    (out / "convert.json").write_text('{"cards": {}, "symbols": []}')
    httpd = ThreadingHTTPServer(("127.0.0.1", 0), make_handler(ROOT, out, "en"))
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{httpd.server_address[1]}"
    httpd.shutdown()


def post(url, body: bytes):
    req = urllib.request.Request(url, data=body, method="POST", headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req) as r:
            return r.status, json.loads(r.read())
    except urllib.error.HTTPError as e:
        return e.code, json.loads(e.read() or b"{}")


def test_api_convert_text(server):
    code, res = post(server + "/api/convert", json.dumps(
        {"text": "Draw a card.", "name": "Test", "type_line": "Sorcery"}).encode())
    assert code == 200 and res["ok"]
    card = res["card"]
    assert "Draw a card." in card["outputs"]["en"] and card["parsed"] == card["lines"] == 1
    assert card["ast"]["kind"] == "card"


def test_api_convert_bad_input(server):
    assert post(server + "/api/convert", b"")[0] == 413
    assert post(server + "/api/convert", b"not json")[0] == 400
    assert post(server + "/api/convert", b'{"name": "x"}')[0] == 400


def test_convert_json_served(server):
    with urllib.request.urlopen(server + "/convert.json") as r:
        assert json.loads(r.read()) == {"cards": {}, "symbols": []}


def test_api_convert_odd_bodies(server):
    import http.client
    host, port = server.split("//")[1].split(":")
    c = http.client.HTTPConnection(host, int(port))
    c.putrequest("POST", "/api/convert")
    c.putheader("Content-Length", "abc")
    c.endheaders()
    assert c.getresponse().status == 400
    code, res = post(server + "/api/convert", b"[" * 100000)
    assert code == 400 and res["errors"]

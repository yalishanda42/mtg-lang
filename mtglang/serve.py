"""`mtglang serve`: the single-page gallery on localhost, with saving for the glossary editor."""
from __future__ import annotations

import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from mtglang.convert import convert_card
from mtglang.edit import EditError, apply_symbol_edits
from mtglang.render import render_site

MAX_BODY = 1 << 20


def live_card(name: str, type_line: str, text: str):
    """A one-face Scryfall card built from pasted text, for the converter's live box."""
    from mtglang.scryfall import ScryCard, ScryFace
    return ScryCard(slug="live", set_code="", name=name, layout="normal",
                    faces=[ScryFace(name=name, mana_cost="", type_line=type_line, oracle_text=text)])


def _parser_state(root: Path) -> dict:
    from mtglang.glossary import load_glossary
    from mtglang.parse_en import EnVocab
    from mtglang.scryfall import load_snapshot
    g = load_glossary(root / "glossary")
    snap = load_snapshot(root / "data")
    return {"g": g, "snap": snap, "vocab": EnVocab(g, snap)}


def make_handler(root: Path, out: Path, lang: str):
    lock = threading.Lock()
    state = _parser_state(Path(root))

    class Handler(BaseHTTPRequestHandler):
        def _send(self, code: int, body: bytes, ctype: str) -> None:
            self.send_response(code)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(body)

        def _json(self, code: int, data: dict) -> None:
            self._send(code, json.dumps(data, ensure_ascii=False).encode("utf-8"), "application/json; charset=utf-8")

        def do_GET(self) -> None:
            path = self.path.split("?", 1)[0]
            if path == "/api/ping":
                return self._json(200, {"ok": True, "lang": lang})
            if path in ("/", "/index.html"):
                with lock:
                    body = (out / "index.html").read_bytes()
                return self._send(200, body, "text/html; charset=utf-8")
            if path == "/convert.json" and (out / "convert.json").exists():
                with lock:
                    body = (out / "convert.json").read_bytes()
                return self._send(200, body, "application/json; charset=utf-8")
            self._send(404, b"not found", "text/plain")

        def _body(self):
            """The JSON request body, or None after sending 413/400."""
            try:
                n = int(self.headers.get("Content-Length") or 0)
            except ValueError:
                self._json(400, {"ok": False, "errors": ["bad Content-Length"]})
                return None
            if not 0 < n <= MAX_BODY:
                self._json(413, {"ok": False, "errors": ["request too large or empty"]})
                return None
            try:
                return json.loads(self.rfile.read(n))
            except (ValueError, RecursionError):
                self._json(400, {"ok": False, "errors": ["expected a JSON body"]})
                return None

        def _convert(self) -> None:
            req = self._body()
            if req is None:
                return
            text = req.get("text") if isinstance(req, dict) else None
            if not isinstance(text, str) or not text.strip():
                return self._json(400, {"ok": False, "errors": ["expected JSON {\"text\": \"Oracle text\", ...}"]})
            name = str(req.get("name") or "Card").strip() or "Card"
            type_line = str(req.get("type_line") or "Sorcery").strip() or "Sorcery"
            try:
                card = live_card(name, type_line, text)
                with lock:
                    rec = convert_card(card, state["g"], root, state["snap"], vocab=state["vocab"])
            except Exception as e:           # a parser bug answers with a message, never a dropped connection
                return self._json(200, {"ok": False, "errors": [f"{type(e).__name__}: {e}"]})
            self._json(200, {"ok": True, "card": rec})

        def do_POST(self) -> None:
            if self.path == "/api/convert":
                return self._convert()
            if self.path != "/api/glossary":
                return self._send(404, b"not found", "text/plain")
            n = int(self.headers.get("Content-Length") or 0)
            if not 0 < n <= MAX_BODY:
                return self._json(413, {"ok": False, "errors": ["request too large or empty"]})
            try:
                edits = json.loads(self.rfile.read(n))["edits"]
                assert isinstance(edits, list)
            except (ValueError, KeyError, TypeError, AssertionError):
                return self._json(400, {"ok": False, "errors": ["expected JSON {\"edits\": [...]}"]})
            with lock:
                try:
                    result = apply_symbol_edits(root, edits, lang)
                except EditError as e:
                    return self._json(200, {"ok": False, "errors": e.errors})
                render_site(root, out, lang)
                state.update(_parser_state(root))
            print(f"saved {len(edits)} symbol edit(s): {result['lines']} line(s) in {result['files']} card file(s)", flush=True)
            self._json(200, {"ok": True, **result})

        def log_message(self, fmt, *args) -> None:   # keep the console quiet except for saves
            pass

    return Handler


def serve(root: Path, out: Path, lang: str = "en", host: str = "127.0.0.1", port: int = 8765) -> None:
    root, out = Path(root), Path(out)
    render_site(root, out, lang)
    httpd = ThreadingHTTPServer((host, port), make_handler(root, out, lang))
    print(f"serving http://{host}:{httpd.server_address[1]}/  (Ctrl-C to stop)", flush=True)
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        httpd.server_close()

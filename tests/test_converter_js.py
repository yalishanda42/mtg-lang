"""The converter page's script, run in node against a minimal fake DOM (skipped without node)."""
import json
import re
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).parent.parent
NODE = shutil.which("node")

SHIM = r"""
class El {
  constructor(tag, id) { this.tag = tag; this.id = id; this.children = []; this.hidden = false; this.className = "";
    this.dataset = {}; this.attrs = {}; this.listeners = {}; this._text = ""; this.value = ""; this.title = ""; this.open = false; }
  set textContent(t) { this.children = []; this._text = String(t); }
  get textContent() { return this._text + this.children.map(c => typeof c === "string" ? c : c.textContent).join(""); }
  append(...xs) { for (const x of xs) this.children.push(typeof x === "string" ? x : x); }
  replaceChildren(...xs) { this.children = []; this._text = ""; this.append(...xs); }
  setAttribute(k, v) { this.attrs[k] = String(v); }
  addEventListener(t, f) { (this.listeners[t] ||= []).push(f); }
  fire(t) { (this.listeners[t] || []).forEach(f => f({})); }
  get options() { return OPTIONS; }
}
const ELS = {};
const OPTIONS = [];
globalThis.document = {
  getElementById: id => (ELS[id] ||= new El("div", id)),
  createElement: tag => new El(tag),
  createTextNode: t => String(t),
  querySelectorAll: sel => sel.includes("data-ct") ? ["ast", "mtgl", "en", "bg"].map(k => { const e = (ELS["tab-" + k] ||= new El("button")); e.dataset.ct = k; return e; }) : [],
};
globalThis.window = { addEventListener: (t, f) => { (globalThis.__win ||= {})[t] = f; } };
globalThis.location = { hash: HASH, protocol: "file:" };
globalThis.fetch = url => Promise.resolve({ ok: true, json: () => Promise.resolve(DATA) });
const UI = UISTR;
"""


def run(script: str, data: dict, hash_: str, ui: dict, after: str) -> str:
    js = (SHIM.replace("HASH", json.dumps(hash_)).replace("DATA;", "") .replace("UISTR", json.dumps(ui))
          + f"\nconst DATA = {json.dumps(data, ensure_ascii=False)};\n" + script
          + "\nsetTimeout(() => {" + after + "}, 20);")
    return subprocess.run([NODE, "-e", js], capture_output=True, text=True, check=True).stdout


@pytest.fixture(scope="module")
def script():
    if not NODE:
        pytest.skip("node not installed")
    src = (ROOT / "mtglang/templates/page.html").read_text(encoding="utf-8")
    m = re.search(r"// ---- converter:.*?\n(\(\(\) => \{.*?\n\}\)\(\);)", src, re.S)
    return m.group(1)


UI = {"conv_loading": "L", "conv_load_failed": "F", "conv_parsed": "{parsed}/{lines}", "conv_gold": "{n}/{lines}",
      "conv_open_card": "open", "conv_error": "not available:", "conv_not_found": "no such card"}


def rec(**kw):
    base = {"name": "Card", "set": "fra", "slug": "card", "lines": 1, "parsed": 1, "n_gold": 1, "unparsed": {},
            "errors": {}, "outputs": {"mtgl": "x", "en": "y", "bg": "z"},
            "ast": {"kind": "num", "value": 0, "sign": "+"}}
    base.update(kw)
    return base


def test_ast_tree_keeps_zero(script):
    data = {"cards": {"fra/card": rec()}, "symbols": []}
    out = run(script, data, "#convert/fra/card", UI, 'console.log(document.getElementById("conv-ast").textContent)')
    assert "value: 0" in out


def test_card_level_error_is_shown(script):
    data = {"cards": {"fra/card": rec(ast=None, outputs={}, errors={"parse": "NoParse: type line word 'X'"})},
            "symbols": []}
    out = run(script, data, "#convert/fra/card", UI,
              'console.log(["conv-ast","conv-en"].map(i => document.getElementById(i).textContent).join("|"))')
    assert out.count("not available: NoParse") == 2


def test_unknown_ref_says_so(script):
    data = {"cards": {}, "symbols": []}
    out = run(script, data, "#convert/fra/nope", UI, 'console.log(document.getElementById("conv-msg").textContent)')
    assert "no such card" in out


def test_picking_same_card_again_reselects(script):
    """After a live conversion the picker still works for the card already in the URL."""
    data = {"cards": {"fra/card": rec(name="Picked")}, "symbols": []}
    after = """
      const q = document.getElementById("conv-q");
      document.getElementById("conv-title").replaceChildren("live result");
      OPTIONS.push({value: "Picked (fra)", dataset: {ref: "fra/card"}});
      q.value = "Picked (fra)"; q.fire("input");
      setTimeout(() => console.log(document.getElementById("conv-title").textContent), 20);"""
    out = run(script, data, "#convert/fra/card", UI, after)
    assert out.startswith("Picked")

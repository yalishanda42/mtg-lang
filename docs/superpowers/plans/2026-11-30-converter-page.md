# Converter page — Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** A `#convert` page in the gallery: a card picker over precomputed conversions (AST tree, MTG-Lang,
English, Bulgarian), plus a live "paste Oracle text" box under `mtglang serve`.

**Architecture:** `convert.convert_card()` returns every output plus AST JSON for one card. `render_site`
writes `convert.json` with one record per card. `serve` adds `POST /api/convert`, which builds a synthetic
Scryfall card and calls the same function. The page fetches the JSON lazily and renders a tree.

**Tech Stack:** Python, jinja2, vanilla JS in `mtglang/templates/page.html`, pytest.

**Spec:** `docs/superpowers/specs/2026-11-30-converter-page-design.md`

## Global Constraints

- One code path: the static data and the live API both go through `convert.convert_card`.
- `index.html` must not inline the conversion data (it's already about 4 MB). It lives in `convert.json`, fetched on first open.
- A card whose conversion or Bulgarian render fails gets an error note in its record and never breaks `render`.
- UI words live in `mtglang/ui_strings.yaml` (en, bg).
- The live box appears only when `/api/ping` answers. Request body limit is `MAX_BODY`, same as `/api/glossary`.

## Review Focus

1. **Card with unparsed lines:** every tab shows `⟦unparsed: …⟧` in place, and the AST tab lists them. Test in Task 1 (`test_convert_card_unparsed`).
2. **Live box with empty, huge or non-JSON input:** 400/413 with a message, never a 500 or traceback. Test in Task 3 (`test_api_convert_bad_input`).
3. **Live text the Bulgarian realizer can't render:** the other outputs still come back, and `bg` holds an error note. Test in Task 1 (`test_convert_card_bg_failure`).
4. **HTML injection via pasted text:** pasted text is rendered with textContent, never innerHTML. Checked in review (JS).
5. **Deep-linking `#convert/<set>/<slug>`** selects that card after the JSON loads. Checked in review (JS).

---

### Task 1: `convert_card` — every output for one card

**Files:** Modify `mtglang/convert.py`. Test: `tests/test_convert.py`.

**Interfaces — produces:** `convert_card(card: ScryCard, g, root: Path, snapshot: dict | None, vocab=None) -> dict`
with keys `name`, `ast` (the to_json of the resolved card, or null), `unparsed` (dict), `lines` (count of Oracle lines),
`parsed` (count), `outputs: {"mtgl": str, "en": str, "bg": str}`, and `errors: {output: message}`.

- [ ] Tests: `test_convert_card_unsummon` (all outputs present, `parsed == lines == 1`, mtgl matches `out_mtgl`);
  `test_convert_card_unparsed` (a card with an unparsed line: each output text contains `⟦unparsed: `);
  `test_convert_card_bg_failure` (monkeypatch `bg.render_card` to raise: `errors["bg"]` is set, `en` still present).
- [ ] Implement; tests pass; commit.

### Task 2: `render` writes `convert.json`; `#convert` page and links

**Files:** Modify `mtglang/render.py`, `mtglang/templates/page.html`, `mtglang/ui_strings.yaml`. Test: `tests/test_render.py`.

- [ ] Tests: `test_render_writes_convert_json` (fixture root: `convert.json` exists, has key `trk/dal-rel-augment-orphan`
  with `outputs.en` containing "Sacrifice a land: Draw a card.", plus a `gold` flag);
  `test_page_has_converter` (page has `<section class="page" id="convert" hidden>`, a nav link `#convert`, a link
  `#convert/trk/dal-rel-augment-orphan` on the card, and does not contain the AST JSON inline).
- [ ] Implement: record = `convert_card(...)` plus `gold` (line-level `same_ast` with the card file, as `n_gold`/`lines`) plus `set` and
  `slug`. Page: search input with a datalist, tabs AST / MTG-Lang / English / Bulgarian, a summary line, a tree
  renderer (details/summary, glyph plus English word for `sym` nodes, resolution fields dimmed), and a live box
  (hidden until `/api/ping`). The MTG-Lang tab paints glyphs with spans titled by meaning, built client-side
  from a small symbol map embedded in the page.
- [ ] Tests pass; commit.

### Task 3: `POST /api/convert` under `serve`

**Files:** Modify `mtglang/serve.py`. Test: `tests/test_serve.py` (new; runs the handler on port 0 in a thread).

- [ ] Tests: `test_api_convert_text` (`{"text": "Draw a card.", "name": "Test", "type_line": "Sorcery"}` → ok, `outputs.mtgl`
  contains the draw glyph, `outputs.en` contains "Draw a card."); `test_api_convert_bad_input` (empty body → 413,
  non-JSON → 400, missing text → 400).
- [ ] Implement: synthetic `ScryCard(slug="live", set_code="", name, layout="normal", faces=[ScryFace(name, "", type_line,
  text, …)])` → `convert_card`. Defaults: name "Card", type_line "Sorcery".
- [ ] Tests pass; full suite; validate; README note; commit; final review; merge and push.

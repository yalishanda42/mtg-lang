# Converter page in the gallery — design (short)

Date: 2026-11-30. Status: draft for approval.

## Intent

The AST is the hub, so people should be able to see it: pick any card and see what the English parser makes
of it (the AST and every output). The user wants to try their own English too. Approach **3** (chosen by the
user): a card picker that works on the public, static site, plus a free-text box that appears only under
`mtglang serve`, the same way the Legend editor is read-only in public and editable locally.

## Approaches

| | Approach | Trade-off | Verdict |
|---|---|---|---|
| 1 | Card picker, precomputed at render time | works on GitHub Pages; no own text | part of 3 |
| 2 | Free text via `/api/convert` | any English; local only | part of 3 |
| **3** | **Both: picker everywhere, text box under `serve`** | matches the Legend's public/local split | **chosen** |

## Design

- **New page `#convert`** in the single-page gallery (nav: Index · Legend · **Converter** · fra · trk).
  - Top: a card search box with a datalist of the 596 card names (sets in brackets).
  - Output tabs: **AST** (collapsible tree: node kind, glyph and word for symbols, named slots; resolved
    fields such as quantity and antecedent shown dimmed), **MTG-Lang** (notation, painted like card rows),
    **English**, **Bulgarian** (old spelling).
  - Unparsed lines show as `⟦unparsed: …⟧` in every tab. A summary line says *n of m lines parsed* and
    whether the AST is identical to the hand-written card (gold), with a link to the card in its set page.
  - Each card page gets a small "converter" link to `#convert/<set>/<slug>`, and the URL keeps the selection.
- **Data:** `mtglang render` writes `convert.json` next to `index.html` (one record per card: AST JSON,
  `unparsed`, notation lines, English and Bulgarian lines, gold flags). The page fetches it the first time
  `#convert` opens, so the 4 MB page doesn't grow. Bulgarian goes through `convert.OUTPUTS["bg"]`, and a card
  the Bulgarian realizer can't render shows a note instead of crashing the build.
- **Live mode (`mtglang serve` only):** a textarea ("paste Oracle text") plus optional name and type line,
  `POST /api/convert {"text", "name", "type_line", "to"}` → `{ok, outputs, ast, unparsed}`. The server builds a
  synthetic Scryfall card and runs the same `parse_card` and output registry. The page probes `/api/ping` as
  the Legend editor does and only then shows the box. Body size limit as for `/api/glossary`.
- **Same code paths:** the static data and the live API both call `convert.py`, adding a function
  `convert_card(card, g, root, snapshot) -> dict` (all outputs plus AST JSON) so neither duplicates logic.
- UI strings in `mtglang/ui_strings.yaml` (en + bg), like the rest of the page.

## Non-goals

- Running the parser in the browser (Pyodide) or hosting a public API.
- Editing or saving conversions back to card files.
- New parser coverage.

## Left to the builder

The tree widget's exact look; how name and type line are entered in live mode; JSON field names.

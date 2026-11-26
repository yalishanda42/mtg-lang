# English parser (Oracle → AST) and card converter — Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Parse a card's English Oracle text into the same unresolved card AST `semparse` builds from a
`.mtgl` file, measure it against the 596 hand translations, and expose it as `mtglang convert`.

**Architecture:** A rule-based, top-down parser package `mtglang/parse_en/`: header → ability shape →
sentences/joins → clauses (verb frames) → noun phrases. English words come from the glossary's `lex.en`
through a reverse index (`EnVocab`). Each rule returns an AST node or raises `NoParse`. `mtglang/evalparse.py`
compares against gold, and `mtglang/convert.py` adds an output registry on top.

**Tech Stack:** Python ≥ 3.12, uv, pytest, existing `mtglang` modules. No new dependencies, no network.

**Spec:** `docs/superpowers/specs/2026-11-26-english-parser-design.md`

## Global Constraints

- No card/line → AST tables, no `if name == …`. The parser never reads `cards/*.mtgl` or a cached AST;
  it sees only the Scryfall card and the glossary.
- English words tied to one symbol or name come from the glossary (`lex.en`, keyword `oracle`, `names.yaml`).
  Multi-word phrase patterns that aren't one symbol's words (e.g. "until end of turn", "for each", "where X
  is") may live in parser code.
- Notation changes only for meaning, through `scripts/migrations/` with spec §12 updated. No new `⟨…⟩`
  named effects just to get a line parsed.
- Keep: `uv run mtglang validate` at 0 errors, `S-ROUNDTRIP`, `tests/eval_en_baseline.json` (`exact`
  ≥ 2415), and `lex` round trip in the glossary editor.
- Determinism: same input → same output.
- Finish line: first build + **at most 3 improvement iterations** (Tasks 6–8), then stop whatever the rate.
- The `⟦unparsed: …⟧` marker lives in the converter, not in the AST.
- Git: local identity (AI / yalishanda@abv.bg); commit after each task; branch `feat/english-parser`.

## Review Focus

1. **Card names containing glossary words** ("Blood Crypt", "Captain's Tutelage"): self-reference and
   name matching must take the longest name match before any symbol word. Test in Task 3
   (`test_name_beats_symbol_words`).
2. **Two-faced (`prepare`) cards and Sagas:** faces and chapter lines must align like `eval-en`'s
   alignment, not shift by one. Test in Task 4 (`test_two_faced_alignment`, `test_saga_chapters`).
3. **Unknown card name in `convert`:** a clear error message and exit code 2, not a traceback. Test in
   Task 5 (`test_convert_unknown_card`).
4. **A line that partly parses:** the whole line counts as `unparsed`, with no half-AST in the output.
   Test in Task 4 (`test_partial_line_is_unparsed`).
5. **Typographic quotes/dashes and reminder text in Oracle** (`’`, `—`, parenthesised reminders): these
   are normalised before parsing, so `it’s` and `it's` parse identically. Test in Task 3
   (`test_normalises_quotes_and_reminders`).

---

### Task 1: English words for the 53 symbols, read by the English renderer

**Files:**
- Modify: `glossary/symbols.yaml` (add `lex.en` to the 53 non-structural symbols that have neither `lex.en`
  nor `oracle`: `◈ ☞ ∀ ◎ ? ∧ ∨ ¬ ⊃ ∵ ✓ ✗ ≈ ⤳ # = ≠ ≤ ≥ × ≢ ⊤ ∅ ⛨ ≣ → ⊹ ≡ ⌃ ⌄ ▷ ◁ ⊢ ⊣ ⇑ ÷ ∃ ⊸ ↻ ∌ > < ⇢ Σ ⁺ ∩ ← ⟜ ⋮ ⦸ ⦶ ⊄ ∞`)
- Modify: `mtglang/glossary.py` (`LEX_KEYS` only if a symbol needs a form no key covers; add the key and
  keep `G-LEX` checking it)
- Modify: `mtglang/validate.py:153` (`check_lex_en` warns for any used non-structural symbol without
  `lex.en`; `oracle` still counts for keywords)
- Modify: `mtglang/realize/en.py` (literals that are one symbol's word, such as `"target"`, `"each"`,
  `"all"`, `"may"`, `"another"`, `"up to"`, `"until"`, `"instead"`, `"as long as"`, `"if you do"`,
  `"if you don't"`, are read via `self.w(sym, key)`)
- Test: `tests/test_lexicon.py`, `tests/test_validate.py`

**Interfaces:**
- Produces: every non-structural symbol has `lex.en`; `Lexicon(g, "en").sym(i)` returns it. The parser
  (Task 3) builds its reverse index from exactly this data.

- [ ] **Step 1: Write failing tests.** `test_every_nonstructural_symbol_has_lex_en`: for every symbol with
  `syntax.kind != "structural"`, `lex.en` or `oracle` is non-empty. `test_target_word_from_glossary`: in
  a copy of the glossary (`fx_copy`-style tmp copy of the real `glossary/`), change `◎`'s `lex.en.word` to
  `"chosen"` and check `realize.en.render_card` on `fra/unsummon`'s AST gives
  `"Return chosen creature to its owner's hand."`
- [ ] **Step 2:** `uv run pytest tests/test_lexicon.py -v`. Expected: both FAIL.
- [ ] **Step 3:** Add the `lex.en` entries, using existing keys: `word` for the main form, `pl`/`s`/`prep`
  for others (e.g. `◎: {word: target}`, `∀: {word: each, pl: all}`, `≤: {word: up to, prep: or less}`,
  `✓: {word: if you do}`, `✗: {word: if you don't}`). Move `en.py`'s single-symbol literals onto
  `self.w(...)`. Phrase patterns stay in code.
- [ ] **Step 4:** `uv run pytest -q && uv run mtglang validate && uv run mtglang eval-en --out /tmp/ee`.
  Expected: all pass, 0 errors, no `G-LEX-EN` warning, exact still ≥ 2415.
- [ ] **Step 5:** Commit `feat(glossary): English words for every non-structural symbol; en realizer reads them`.

### Task 2: Gold comparison and the holdout list

**Files:**
- Create: `mtglang/evalparse.py` (first part)
- Create: `data/parse-holdout.txt`, `scripts/make_parse_holdout.py`
- Test: `tests/test_evalparse.py`

**Interfaces:**
- Produces:
  - `canon(node) -> Any`: like `ast.to_json`, but drops `paren`, `count_after`, `Of.prefix`,
    `Characteristic.prefix`, `And.juxtaposed`, `Keyword.glued`, `Action.before`, `Action.neg_first`,
    `TypeLine.dash`, `SymRef.glyph`, and the resolution fields (`quantity`, `number`, `antecedent`,
    `implicit_subject`). Maps sign `"−"` to `"-"` and turns `args` into a slot-sorted list (written order is
    source detail).
  - `same_ast(a, b) -> bool`: `canon(a) == canon(b)`.
  - `gold_cards(root, sets=None) -> dict[str, A.Card]`: `"<set>/<slug>"` → **unresolved** card AST
    (`build_card` without `resolve_card`). Cards that don't parse are skipped.
  - `load_holdout(root) -> set[str]`: refs in `data/parse-holdout.txt` (`#` comments allowed).

- [ ] **Step 1: Write failing tests.** `test_canon_ignores_spelling`: parse `◈ ✸3 → ◎` and `(◈ ✸3 → ◎)`
  with `SemParser`, and `same_ast` is True. `test_canon_sees_meaning`: `◈ ✸3 → ◎` vs `◈ ✸2 → ◎` is False.
  `test_gold_cards_unresolved`: `gold_cards(ROOT)["fra/unsummon"]` has `NP.quantity is None` everywhere
  (`ast.walk`). `test_holdout_shape`: 60 refs, 30 per set, all exist in `gold_cards`.
- [ ] **Step 2:** `uv run pytest tests/test_evalparse.py -v`. Expected: FAIL (module missing).
- [ ] **Step 3:** Implement the functions above. Write `scripts/make_parse_holdout.py`: sorted refs per set,
  `random.Random(20261126).sample(refs, 30)` per set, written sorted with a header comment. Run it once.
- [ ] **Step 4:** Tests pass.
- [ ] **Step 5:** Commit `feat(evalparse): structural AST comparison, gold ASTs, holdout list`.

### Task 3: Parser core: normalisation, vocabulary index, headers, keyword lines

**Files:**
- Create: `mtglang/parse_en/__init__.py`, `mtglang/parse_en/vocab.py`, `mtglang/parse_en/header.py`,
  `mtglang/parse_en/phrase.py`, `mtglang/parse_en/ability.py`
- Test: `tests/test_parse_en.py`

**Interfaces:**
- Consumes: `Lexicon`, `Glossary`, `ScryCard`/`ScryFace`, `oracle.strip_reminder`, `evalen.normalize`.
- Produces:
  - `class NoParse(Exception)` with `reason: str`.
  - `class EnVocab(g)`: `.match(words: list[str], i: int, kinds: set[str] | None) -> list[Hit]`, longest
    first. `Hit(end: int, ref: SymRef | NameRef, form: str)` (`form` = the `lex.en` key that matched, e.g.
    `"pl"`). It indexes symbol `lex.en` values, keyword `oracle`, `names.yaml` keys plus their `lex.en`, and
    named-effect English. Names beat symbol words at equal length.
  - `tokenize_en(line: str) -> list[str]`: normalised words, punctuation, mana symbols (`{2}{W}`) and P/T
    (`+1/+1`) as single tokens.
  - `class CardCtx`: the face's name, short name, type line and legendary flag (for self-reference).
  - `parse_header(face: ScryFace, g) -> tuple[NameRef, tuple, A.TypeLine, A.Stats | None]` (inverse of
    `realize.en.english_type_line`).
  - `parse_line(line: str, ctx: CardCtx, v: EnVocab) -> A.Node`: one ability, or raises `NoParse`. This
    task covers keyword lines only (`Flying, vigilance`; `Ward {2}`); later tasks extend it.
  - `parse_card(card: ScryCard, g) -> ParsedCard`, where `ParsedCard(card: A.Card, unparsed: dict[str, str])`
    maps `"<face>.<k>"` → English for lines that raised `NoParse`. Unparsed abilities are left out of
    `card.faces[i].abilities`, and their positions are kept in `unparsed`.

- [ ] **Step 1: Write failing tests.** `test_header_dal`: header of `DAL_RAW` (conftest) equals the
  header fields of `gold_cards(ROOT)["trk/dal-rel-augment-orphan"]` by `same_ast`.
  `test_keyword_line`: pick a corpus card whose first line is a keyword list. `parse_line` of it is
  `same_ast` to gold. `test_name_beats_symbol_words`: in `blood-crypt`, `EnVocab.match` at "Blood" returns
  the name first. `test_normalises_quotes_and_reminders`: `tokenize_en("it’s (reminder.)")` equals
  `tokenize_en("it's")`. `test_unparsed_reported`: `parse_card` on a card with a non-keyword line puts it in
  `unparsed`.
- [ ] **Step 2:** Run. Expected: FAIL.
- [ ] **Step 3:** Implement.
- [ ] **Step 4:** Pass.
- [ ] **Step 5:** Commit `feat(parse_en): vocabulary index, headers, keyword lines`.

### Task 4: Ability shapes, sentences, clauses, phrases, then eval-parse with the first number

**Files:**
- Modify: `mtglang/parse_en/ability.py`; create `mtglang/parse_en/sentence.py`
- Modify: `mtglang/evalparse.py` (`evaluate`, `summary`, `write_report`), `mtglang/cli.py` (`eval-parse`)
- Create: `data/eval-parse-accepted.yaml` (empty `categories:`/`accepted:`/`triage:` lists),
  `tests/eval_parse_baseline.json`
- Test: `tests/test_parse_en.py`, `tests/test_evalparse.py`

**Interfaces:**
- Produces:
  - Shapes in `parse_line`: triggered (`When`/`Whenever`/`At` …, `, `split), activated (`cost: effect`,
    trailing `Activate only …` limits), static, modal (`Choose one —` + `•` mode lines, grouped as
    `semparse.group_modes` does), chapter (`I, II —`), labelled (`Ability word — …`), threshold. Effects
    split into sentences (`effects`), clauses become `Action`/`Modify` with verb frames from `lex.en.frame`,
    and NPs come from `phrase.py` (quantifier words → `◎ ∀ ≤n ∃`, heads, `you control`-style filters, self
    → `◈`, pronouns → `☞`).
  - `@dataclass ParseResult(ref, field, oracle, gold_notation, parsed_notation, gold: bool, roundtrip: bool,
    cause: str | None, holdout: bool)`. `ref` uses `eval-en`'s format: `<set>/<slug>#<face>.<k>` or
    `.name/.type/.stats`.
  - `evaluate(root, sets=None) -> list[ParseResult]`. `cause ∈ {None, "unparsed", "wrong", "notation",
    "equivalent:<id>", "accepted"}`; the last three come from `data/eval-parse-accepted.yaml` (same schema
    as `eval-en-accepted.yaml`). Round trip = `realize.en.render_card(resolve_card(parsed))` line ==
    Oracle line under `evalen.normalize`.
  - `summary(results) -> dict` with `gold`, `roundtrip`, per set, `dev`/`holdout`, causes.
  - `write_report(results, out) -> Path`: `out/eval-parse/index.html` + `report.json`.
  - CLI: `mtglang eval-parse [--set S] [--out build]` prints the summary. The holdout prints rates only,
    never lines.

- [ ] **Step 1: Write failing tests**, one per shape, using a dev (non-holdout) card whose line is
  `same_ast` to gold: `test_triggered_line`, `test_activated_line`, `test_static_line`, `test_modal_card`,
  `test_saga_chapters`, `test_two_faced_alignment` (a `prepare` card: face 1's line `"Put a +1/+1 counter on
  target creature. You gain 1 life."` maps to `#1.0`). `test_partial_line_is_unparsed`: a line whose first
  sentence parses but whose second doesn't ends up in `unparsed` and not in `abilities`.
  `test_eval_parse_ratchet`: `summary(evaluate(ROOT))["gold"] >= json(tests/eval_parse_baseline.json)["gold"]`.
- [ ] **Step 2:** Run. Expected: FAIL.
- [ ] **Step 3:** Implement shapes + sentence/clause/phrase coverage until the shape tests pass, then the
  eval, report and CLI.
- [ ] **Step 4:** `uv run mtglang eval-parse`. Write the gold count into `tests/eval_parse_baseline.json`.
  `uv run pytest -q` passes.
- [ ] **Step 5:** Commit `feat(parse_en): ability shapes, sentences and phrases; eval-parse (first number: N gold / 1242)`.

### Task 5: `mtglang convert` with an output registry

**Files:**
- Create: `mtglang/convert.py`; modify `mtglang/cli.py`
- Test: `tests/test_convert.py`

**Interfaces:**
- Consumes: `parse_card`, `ParsedCard`, `unparse.Unparser.face_lines`, `resolve_card`,
  `realize.en.render_card(card, g)`, `realize.bg.render_card(card, g, root)`, `ortho` as `mtglang bg` uses it.
- Produces:
  - `OUTPUTS: dict[str, Callable[[ParsedCard, Glossary, Path, dict], str]]` with `mtgl`, `en`, `bg`, `ast`.
    `register(name)` decorator. Options dict carries `modern: bool`.
  - `find_card(root, query) -> ScryCard`: `<set>/<slug>`, or a case-insensitive exact name, or a unique
    front-face name. Raises `LookupError` with candidate names.
  - Unparsed lines show in place as `⟦unparsed: <English>⟧` in every text output. `ast` lists them under
    `"unparsed"`.
  - CLI: `mtglang convert <card> --to {mtgl,en,bg,ast} [--modern]`. Exit 0, or 2 on `LookupError`.

- [ ] **Step 1: Write failing tests.** `test_convert_mtgl_unsummon`: `--to mtgl` for `"Unsummon"` equals the
  card file text of `fra/unsummon` token-for-token (via `tokenize`). `test_convert_bg_sample`: `--to bg` for
  `fra/unsummon` equals the output of `mtglang bg fra/unsummon`. `test_convert_unparsed_marker`: a card with
  an unparsed line shows `⟦unparsed: ` in `--to en`. `test_convert_unknown_card`: `main(["convert", "No Such
  Card", "--to", "mtgl"]) == 2`, stderr names the problem. `test_registry_extensible`: a function registered
  under `"x"` is reachable via `--to x`.
- [ ] **Step 2:** Run. Expected: FAIL.
- [ ] **Step 3:** Implement.
- [ ] **Step 4:** Pass; `uv run mtglang convert "Blood Crypt" --to bg` prints a card.
- [ ] **Step 5:** Commit `feat: mtglang convert — English → AST → mtgl / en / bg / ast`.

### Tasks 6–8: Improvement iterations 1, 2, 3 (the last three tasks; stop after Task 8)

Each iteration is one task with the same steps:

**Files:** `mtglang/parse_en/*`, `tests/test_parse_en.py`, `tests/eval_parse_baseline.json`,
`data/eval-parse-accepted.yaml`; card files + `scripts/migrations/` + spec §12 only for `notation` causes.

- [ ] **Step 1:** `uv run mtglang eval-parse` on the dev set. Group `unparsed`/`wrong` lines by their first
  failing construct (the `NoParse.reason` prefix, or the first differing `canon` path). Pick the most
  frequent groups, up to the iteration's scope (aim for the top ~5).
- [ ] **Step 2:** For each group, write a failing test from one dev line in it (`test_<construct>`), assert
  `same_ast` with gold, and run it to see it fail.
- [ ] **Step 3:** Generalise the rule (no per-card logic); re-run the test to see it pass.
- [ ] **Step 4:** Triage leftovers in those groups: two valid forms → `equivalent:<id>` category with a
  description; the hand line misstates meaning → `notation`, fixed via migration. Re-run `eval-parse`,
  raise `tests/eval_parse_baseline.json`, then `uv run pytest -q && uv run mtglang validate`.
- [ ] **Step 5:** Commit `feat(parse_en): iteration K — <groups> (gold N → M)`.

**Task 8 additionally:** open the holdout. Record its gold and round-trip rates in the report and README
(the generalisation figure). Write the README `convert` / `eval-parse` sections and spec §16 "Parsing English"
(pipeline, `EnVocab`, causes, holdout, the 3-iteration finish line and final numbers). Run the full test
suite, then merge to main and push (standing permission).

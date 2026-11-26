# English parser (Oracle English → AST) and card converter — design

Date: 2026-11-26. Status: approved (builder-checked).

## 1. Intent

The user wants anyone to be able to read Magic cards in their own language, whether that's a natural
language, a historical spelling or a conlang. The semantic AST (spec §13) is the hub: English goes in,
any language comes out. MTG-Lang notation and old-spelling Bulgarian are two example outputs, not the
point.

The output side already exists: AST → notation (`unparse.py`), AST → plans → English / Bulgarian
(`planner.py`, `realize/`). The input side is missing. All 596 cards were hand-translated into notation.
This project builds **English Oracle text → AST** for the two supported sets (`fra`, `trk`), plus a
converter that uses it: name a card and get it in any supported output.

Extending to other sets comes later, so the parser must generalize. It must not memorize the corpus.

## 2. Goals

1. `mtglang/parse_en/` (name is a suggestion) turns a card's English (name, type line, stats, Oracle
   lines) into a **card AST of the same shape `semparse` produces**: unresolved, so that `unparse` gives
   notation and `resolve` → planner → realizers work unchanged.
2. `mtglang convert <card> --to <output>` (`<card>` is a card name or `<set>/<slug>`, looked up in the
   Scryfall snapshot) prints the card in an output: `mtgl` (notation, i.e. a `.mtgl` file body), `en`
   (round-trip English), `bg` (old spelling; `--modern` as in `mtglang bg`), and `ast` (JSON). Outputs are
   a registry (output name → function from card AST to text), so a new language only has to register a
   realizer.
3. `mtglang eval-parse [--set]` measures the parser per line in two ways:
   - **Gold:** the parsed line's AST equals the hand-written line's AST, compared structurally and ignoring
     fields that only record how the line was spelled, which English can't determine: `paren`,
     `Of.prefix` (`⚑☞` vs `☞⚑`), `NP.count_after`, the `−`/`-` sign, the type-line dash (the AST has no
     source spans). Token-identical notation is reported too, but it isn't the pass criterion.
   - **Round trip:** English → AST → English equals Oracle (with `evalen.normalize`). This check needs no
     hand-written answers, so it is the one that carries over to new sets. Its ceiling is the English
     renderer: from the hand-written ASTs, `eval-en` matches 831 of 1242 ability lines today (66.9%), so the
     report shows round trip against that ceiling (lines where gold passes but round trip fails are renderer
     gaps).

   It reports both rates per set, mismatches grouped by cause, and writes `build/eval-parse/` (HTML +
   JSON) like `eval-en`.
4. **Finish line (chosen by the user): at most 3 improvement iterations.** After the first build (headers,
   keyword lines, eval and report, giving a first number), there are at most three iterations. Each one
   takes the most frequent `unparsed` / `wrong` patterns from the report, fixes them, and re-measures. The
   project stops after the third iteration whatever the rate, and records the numbers in the report and
   README. The leftovers stay visible as `⟦unparsed⟧` and become input for the next project (new sets, or
   a hybrid fallback). A ratchet test keeps the gold count from dropping (like
   `tests/eval_en_baseline.json`).
5. Lines the parser can't handle fail visibly: the converter prints the parsed lines and marks the
   unparsed ones (`⟦unparsed: <English>⟧`). It never guesses silently. The marker is handled in the
   converter, outside the AST (no new node kind), so `--to mtgl` output with unparsed lines is
   deliberately not a valid `.mtgl` file. *(My call.)*
6. **English words live in the glossary.** 53 non-structural symbols (`◎` target, `∀` each, `?` may, `⊃`
   if, `✓`/`✗`, `⤳` instead, `∵` as long as, `≠` another, `≤` up to, `#`, `⊣` until, `∃`, `◈`, `☞`, zone
   positions, time symbols …) have no `lex.en` today; `realize/en.py` hard-codes their words. They get
   `lex.en` (with `G-LEX` checks and glossary-editor round trip), the parser reads them, and `en.py` moves
   onto the same data, so there is one English vocabulary. This also serves the end goal: someone adding a
   language fills in data instead of reading code. *(My call.)*

## 3. Non-goals

- Sets other than `fra`/`trk` (next project). New sets need a snapshot fetch and glossary names, and the
  converter will report which lines fail.
- Reminder text and flavor text. Reminders are stripped first (`oracle.strip_reminder`).
- Any LLM in the pipeline. A Claude fallback for unparsed lines ("hybrid") is a possible later step.
- A plugin system or UI for contributors adding languages. The output registry is the only hook for now.
- Expanding Bulgarian coverage. `--to bg` works as well as `realize/bg.py` does (sample-quality), and gaps
  show as `⟦…⟧`.
- A web or gallery converter (the gallery is static). CLI only.

## 4. Approaches

| | Approach | Trade-off | Verdict |
|---|---|---|---|
| **1** | **Rule-based parser** over Oracle's templated phrasing, using the glossary's `lex.en` words | deterministic, offline, every result traceable to a rule; the same long-tail grind as the English renderer | **chosen by the user** |
| 2 | Claude API produces notation from spec + glossary, checked by `semparse` + `validate` | fast coverage, cheap for new sets; non-deterministic, needs a key and costs money, plausible-but-wrong results threaten strict fidelity | rejected for now |
| 3 | Hybrid: rules first, Claude for leftovers, flagged | best coverage later | possible follow-up on top of 1 |

## 5. Anti-goals (failure even at a 100% match)

- **Memorizing the corpus.** No card/line → AST tables, no `if name == …`, no reading `cards/*.mtgl` or a
  cached AST while parsing. The parser sees only the English and the glossary. Every rule describes a
  phrase pattern that recurs, or plausibly could recur, on other cards.
- **A second vocabulary.** English words come from the glossary (`lex.en`, keyword `oracle`,
  `names.yaml`), the same data the English realizer uses. A new symbol with `lex.en` should get parsed
  without code changes wherever its `syntax` kind is already handled. Phrase patterns that aren't a single
  symbol's words (e.g. "until end of turn", "for each", "where X is") may live in parser code or parser
  data, never per card.
- **Changing notation to suit the parser.** As with the renderer, notation changes only when the eval
  shows a difference in meaning, and then through `scripts/migrations/` with spec §12 updated.
- **Breaking existing guarantees:** validator stays at 0 errors, round-trip (`S-ROUNDTRIP`), `eval-en`
  ratchet, the glossary editor keeps `lex` data.

## 6. Design

### 6.1 Pipeline

```
Scryfall card ─strip reminders─► English lines ─parse_en─► card AST (unresolved)
      ─► unparse → notation         ─► resolve → plan → realize(en|bg|…)
```

- **Realizers in the registry:** `realize/en.render_card(card, g)` and `realize/bg.render_card(card, g,
  root)` take a card AST directly (`render_card_en` / `render_card_bg` read card files, so `convert`
  doesn't use them). The registry gives each output the same `(card, g, root)` call.
- **Alignment** is not a risk: `eval-en` has 0 `align` mismatches across 565 normal, 21 two-faced and 10
  Saga cards.
- **Headers:** name → `name` node (`names.yaml` key); type line → `typeline` (inverse of
  `english_type_line`); mana cost, P/T, loyalty, defense from Scryfall fields. Faces from `card_faces`.
- **Ability lines:** one Oracle line → one ability. Modal abilities span the "Choose …" line plus one line
  per mode, the same alignment `eval-en` uses.
- **Self-reference:** "this creature/Saga/spell/card/token", a legendary card's short name or
  `lex.en.short`, and an instant/sorcery's own name all map to the self reference `◈` (inverse of spec
  §15.3).
- **Pronouns and implicit parts:** "it/they/that creature/its controller" → `☞`-style references exactly
  as the notation writes them. Resolution stays in `resolve.py`; the parser doesn't pick antecedents.
- **Ambiguity:** where English is ambiguous, the parser follows the conventions the hand translations
  used (spec §§3–12). If more than one reading survives, it chooses by explicit, documented preference
  rules. It never chooses by looking up the card.

### 6.2 Evaluation and causes

Alignment matches `eval-en`'s (ability *k* of face *f* ↔ Oracle line *k*). Each line gets one cause:

- `unparsed`: no rule matched (the default failure)
- `wrong`: parsed, but the AST differs from gold
- `notation`: the hand-written line loses or misstates meaning that the English has. Fixed in the card
  file (and noted in the report), not in the parser
- `equivalent`: a different AST with the same meaning (the hand translations used two valid forms; the
  parser always emits one canonical form). Accepted by category in `data/eval-parse-accepted.yaml`, like
  `style:` in `eval-en`, with the report showing each category's size. Card files are **not** rewritten to
  remove such variation, in keeping with "notation changes only for meaning". *(My call.)*
- `accepted`: a one-off, with a reason

The round-trip check is reported alongside, without causes. Lines that fail round trip but pass gold are
English-renderer gaps, already tracked by `eval-en`.

### 6.3 Named effects

The parser may match a line against the English of a `⟨…⟩` entry in `glossary/named_effects.yaml`. It's
glossary data, and new sets add entries the same way. No new named effects may be added just to get a
line parsed (as in the renderer design). *(My call.)*

### 6.4 Holdout

To keep §5 honest, a fixed set of ~60 cards (≈10%, chosen once with a seeded random draw stratified by
set, and listed in `data/parse-holdout.txt`) is held out: `eval-parse` reports its rates separately. While
building rules, the builder works from the other 90% and doesn't look at holdout mismatches line by line.
A large gap between dev and holdout rates means overfitting. Improvement iterations work from the dev
set; after the last iteration, the holdout is opened, its rate recorded in the report as the generalization figure,
and then it joins normal work. *(My call; the user can drop the holdout.)*

## 7. Constraints

- Python, existing stack (uv, lark, pytest). No new heavy dependencies; no network at parse time.
- Card files stay the source of truth for the corpus; the parser is checked against them, not the reverse.
- Determinism: same input → same output.

## 8. Working order

1. First build: headers, keyword lines, the converter skeleton with the output registry, eval + report,
   and `lex.en` for the 53 symbols, giving a first number.
2. Iterations 1–3 (maximum): grow coverage by the most frequent `unparsed` / `wrong` patterns, re-measuring
   each time.
3. Open the holdout and record its rate; README and spec (new section "Parsing English").

## 9. Left to the builder

- Parsing technique: a lark grammar, a hand-written pattern/chunk parser over `lex.en`, or a mix, and the
  module layout.
- Structural AST comparison details (which fields are ignored).
- Report layout; how patterns are organised in code or data.

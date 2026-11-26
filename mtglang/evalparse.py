"""English → AST evaluation: parse every Oracle line and compare with the hand-written card files."""
from __future__ import annotations

from pathlib import Path
from typing import Any

from mtglang import ast as A

# Fields that only record how a line was spelled (English can't determine them) or that resolve fills in.
_SPELLING = {"paren", "count_after", "glued", "juxtaposed", "before", "neg_first", "dash"}
_PREFIX_KINDS = (A.Of, A.Characteristic)
_RESOLUTION = {"quantity", "number", "antecedent", "implicit_subject"}


def canon(node: Any) -> Any:
    """A comparable form of ``node``: meaning only, no spelling details, no resolution fields."""
    if isinstance(node, A.SymRef):
        return ("sym", node.index)
    if isinstance(node, A.Node):
        out: dict[str, Any] = {"kind": node.kind}
        for name, value in A._fields(node):
            if name in _SPELLING or name in _RESOLUTION:
                continue
            if name == "prefix" and isinstance(node, _PREFIX_KINDS):
                continue
            if name == "sign":
                out[name] = "-" if value == "−" else value
            elif name == "conds" and isinstance(node, A.Filter):
                out[name] = sorted((canon(c) for c in value), key=repr)       # a conjunction: order is spelling
            elif name == "args" and isinstance(value, tuple):
                out[name] = sorted(((slot, canon(child)) for slot, child in value), key=repr)
            else:
                out[name] = canon(value)
        return out
    if isinstance(node, tuple):
        return [canon(x) for x in node]
    return node


def same_ast(a: Any, b: Any) -> bool:
    return canon(a) == canon(b)


def gold_cards(root: Path, sets=None) -> dict[str, A.Card]:
    """``<set>/<slug>`` → unresolved card AST built from the hand-written card file (cards that fail are skipped)."""
    from mtglang.astexport import _Ctx
    from mtglang.cardfile import parse_card_file
    from mtglang.semparse import SemSyntaxError, build_card
    ctx = _Ctx(root)
    out: dict[str, A.Card] = {}
    for path in ctx.files():
        code = path.parent.name
        if sets and code not in sets:
            continue
        doc, _ = parse_card_file(path, ctx.lp)
        if doc is None:
            continue
        try:
            out[f"{code}/{path.stem}"] = build_card(doc, ctx.sem)
        except SemSyntaxError:
            continue
    return out


def load_holdout(root: Path) -> set[str]:
    p = Path(root) / "data" / "parse-holdout.txt"
    if not p.exists():
        return set()
    return {l.strip() for l in p.read_text(encoding="utf-8").splitlines() if l.strip() and not l.startswith("#")}


# ---------------------------------------------------------------- per-line evaluation

import json
from dataclasses import asdict, dataclass

import yaml


@dataclass
class ParseResult:
    ref: str                  # <set>/<slug>#<face>.<k> or #<face>.header
    field: str                # ability / header
    oracle: str
    gold_notation: str
    parsed_notation: str
    gold: bool                # parsed AST == hand-written AST (canon)
    roundtrip: bool           # English → AST → English == Oracle
    cause: str | None         # None, unparsed, wrong, notation, equivalent:<id>, accepted
    holdout: bool
    reason: str = ""          # NoParse reason or first differing canon path


def load_accepted(root: Path) -> dict[str, str]:
    """line ref → cause, from data/eval-parse-accepted.yaml (categories → equivalent:<id>, accepted, triage)."""
    p = Path(root) / "data" / "eval-parse-accepted.yaml"
    if not p.exists():
        return {}
    d = yaml.safe_load(p.read_text(encoding="utf-8")) or {}
    out: dict[str, str] = {}
    for c in d.get("categories") or []:
        for line in c.get("lines") or []:
            out[line] = f"equivalent:{c['id']}"
    for a in d.get("accepted") or []:
        out[a["line"]] = "accepted"
    for t in d.get("triage") or []:
        out[t["line"]] = t["cause"]
    return out


def first_diff(a: Any, b: Any, path: str = "") -> str:
    """Path of the first place two canon forms differ."""
    if type(a) is not type(b):
        return path or "."
    if isinstance(a, dict):
        for k in list(a) + [k for k in b if k not in a]:
            if a.get(k) != b.get(k):
                return first_diff(a.get(k), b.get(k), f"{path}.{k}" if path else k)
        return path
    if isinstance(a, list):
        for i, (x, y) in enumerate(zip(a, b)):
            if x != y:
                return first_diff(x, y, f"{path}.{i}")
        return f"{path}.len"
    return path or "."


def evaluate(root: Path, sets=None) -> list[ParseResult]:
    from mtglang.cardfile import parse_card_file
    from mtglang.evalen import normalize
    from mtglang.glossary import load_glossary
    from mtglang.lineparser import LineParser
    from mtglang.oracle import oracle_lines
    from mtglang.parse_en import CardCtx, EnVocab, NoParse, parse_card, parse_header, parse_line_n
    from mtglang.realize.en import render_card
    from mtglang.resolve import resolve_card
    from mtglang.scryfall import load_snapshot
    from mtglang.semparse import SemParser, SemSyntaxError

    root = Path(root)
    g = load_glossary(root / "glossary")
    lp, sem = LineParser(g), SemParser(g)
    snap = load_snapshot(root / "data")
    v = EnVocab(g, snap)
    accepted = load_accepted(root)
    holdout = load_holdout(root)
    out: list[ParseResult] = []
    for path in sorted((root / "cards").glob("*/*.mtgl")):
        code, slug = path.parent.name, path.stem
        if sets and code not in sets:
            continue
        sc = snap.get((code, slug))
        doc, _ = parse_card_file(path, lp)
        if sc is None or doc is None:
            continue
        ref0 = f"{code}/{slug}"
        hold = ref0 in holdout
        pc = parse_card(sc, g, vocab=v)
        rendered = None
        try:
            rendered = render_card(resolve_card(pc.card, g)[0], g)
        except Exception:
            rendered = None
        for fi, sf in enumerate(sc.faces):
            ref = f"{ref0}#{fi}"
            df = doc.faces[fi] if fi < len(doc.faces) else None
            # header
            try:
                got_h = parse_header(sf, v)
                gold_h = (A.NameRef(df.name), (A.Mana(df.mana),) if df.mana else (), sem.parse_type_line(df.type_line),
                          sem.parse_stats(df.stats) if df.stats else None) if df else None
                ok_h = gold_h is not None and same_ast(got_h, gold_h)
                why = "" if ok_h else first_diff(canon(got_h), canon(gold_h))
            except (NoParse, SemSyntaxError) as e:
                ok_h, why = False, str(e)
            out.append(ParseResult(f"{ref}.header", "header", sf.type_line, "", "", ok_h, ok_h,
                                   None if ok_h else accepted.get(f"{ref}.header", "wrong"), hold, why))
            olines = oracle_lines(sf)
            face_complete = not any(k.startswith(f"{fi}.") for k in pc.unparsed)
            rlines = rendered[fi].lines if (rendered and face_complete and fi < len(rendered)) else ()
            ctx = CardCtx.of(sc, fi, v)
            for k, line in enumerate(olines):
                lref = f"{ref}.{k}"
                gold_text = df.abilities[k].text.strip() if df and k < len(df.abilities) else ""
                try:
                    gold_node = sem.parse_ability(gold_text) if gold_text else None
                except SemSyntaxError:
                    gold_node = None
                rt = bool(rlines) and k < len(rlines) and normalize(rlines[k]) == normalize(line)
                try:
                    node, text = parse_line_n(line, ctx, v)
                except NoParse as e:
                    cause = accepted.get(lref, "unparsed")
                    out.append(ParseResult(lref, "ability", line, gold_text, "", False, rt, cause, hold, e.reason))
                    continue
                ok = gold_node is not None and same_ast(node, gold_node)
                why = "" if ok else first_diff(canon(node), canon(gold_node))
                cause = None if ok else accepted.get(lref, "wrong")
                out.append(ParseResult(lref, "ability", line, gold_text, text, ok, rt, cause, hold, why))
    return out


def summary(results) -> dict:
    ab = [r for r in results if r.field == "ability"]
    dev = [r for r in ab if not r.holdout]
    hold = [r for r in ab if r.holdout]
    by_set: dict[str, list[int]] = {}
    causes: dict[str, int] = {}
    for r in ab:
        s = by_set.setdefault(r.ref.split("/")[0], [0, 0])
        s[1] += 1
        s[0] += r.gold
        if not r.gold:
            causes[r.cause or "wrong"] = causes.get(r.cause or "wrong", 0) + 1
    hd = [r for r in results if r.field == "header"]
    return {"lines": len(ab), "gold": sum(r.gold for r in ab), "roundtrip": sum(r.roundtrip for r in ab),
            "headers": [sum(r.gold for r in hd), len(hd)],
            "dev": [sum(r.gold for r in dev), len(dev)], "holdout": [sum(r.gold for r in hold), len(hold)],
            "holdout_roundtrip": sum(r.roundtrip for r in hold),
            "by_set": by_set, "by_cause": dict(sorted(causes.items(), key=lambda kv: -kv[1]))}


def _group(r: ParseResult) -> str:
    """Failure group: the NoParse reason's kind, or the first differing canon path."""
    if r.cause == "unparsed":
        return r.reason.split(" ")[0] + " " + (r.reason.split(" ", 1)[1][:40] if " " in r.reason else "")
    return r.reason


def write_report(results, out: Path) -> Path:
    import html
    out = Path(out) / "eval-parse"
    out.mkdir(parents=True, exist_ok=True)
    s = summary(results)
    (out / "report.json").write_text(json.dumps({"summary": s, "lines": [asdict(r) for r in results]},
                                                ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    rows = []
    for r in results:
        if r.gold or r.field != "ability" or r.holdout:
            continue
        rows.append(f"<tr><td>{html.escape(r.ref)}</td><td>{html.escape(r.cause or '')}</td>"
                    f"<td>{html.escape(r.oracle)}</td><td>{html.escape(r.gold_notation)}</td>"
                    f"<td>{html.escape(r.parsed_notation)}</td><td>{html.escape(r.reason)}</td></tr>")
    page = out / "index.html"
    d, h = s["dev"], s["holdout"]
    page.write_text(
        "<!doctype html><meta charset=utf-8><title>English → AST eval</title>"
        "<style>body{font-family:sans-serif}td{border-top:1px solid #ccc;vertical-align:top;padding:4px}</style>"
        f"<h1>English → AST</h1><p>gold {s['gold']}/{s['lines']} · round trip {s['roundtrip']}/{s['lines']} · "
        f"dev {d[0]}/{d[1]} · holdout {h[0]}/{h[1]} (lines not shown) · headers {s['headers'][0]}/{s['headers'][1]}</p>"
        f"<p>causes: {html.escape(json.dumps(s['by_cause']))}</p>"
        "<table><tr><th>line</th><th>cause</th><th>Oracle</th><th>hand-written</th><th>parsed</th><th>why</th></tr>"
        + "".join(rows) + "</table>", encoding="utf-8")
    return page

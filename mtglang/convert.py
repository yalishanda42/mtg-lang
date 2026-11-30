"""Convert a Scryfall card: English Oracle text → AST (``parse_en``) → any registered output.

An output is a function ``(ParsedCard, Glossary, root, options) -> str``; a new language registers one with
``@register("<name>")``. Lines the parser can't read appear in place as ``⟦unparsed: <English>⟧``.
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Callable

from mtglang.glossary import Glossary
from mtglang.parse_en import ParsedCard

OUTPUTS: dict[str, Callable[[ParsedCard, Glossary, Path, dict], str]] = {}


def register(name: str):
    def deco(fn):
        OUTPUTS[name] = fn
        return fn
    return deco


def unparsed_marker(english: str) -> str:
    return f"⟦unparsed: {english}⟧"


def find_card(root: Path, query: str, snapshot: dict | None = None):
    """``<set>/<slug>``, an exact card name (any case) or a unique front-face name. Raises LookupError."""
    from mtglang.scryfall import load_snapshot
    snap = snapshot if snapshot is not None else load_snapshot(Path(root) / "data")
    if "/" in query and tuple(query.split("/", 1)) in snap:
        return snap[tuple(query.split("/", 1))]
    q = query.strip().lower()
    exact = [c for c in snap.values() if c.name.lower() == q]
    if exact:
        return exact[0]
    faces = [c for c in snap.values() if any(f.name.lower() == q for f in c.faces)]
    if len(faces) == 1:
        return faces[0]
    near = sorted({c.name for c in snap.values() if q in c.name.lower()})[:8]
    hint = f"; did you mean: {', '.join(near)}" if near else ""
    raise LookupError(f"no card named {query!r}{hint}")


def _interleave(pc: ParsedCard, fi: int, n_lines: int, rendered: list[str]) -> list[str]:
    """One output line per Oracle line: the next rendered line, or the unparsed marker."""
    out, it = [], iter(rendered)
    for k in range(n_lines):
        key = f"{fi}.{k}"
        out.append(unparsed_marker(pc.unparsed[key]) if key in pc.unparsed else next(it, ""))
    return out


def _n_lines(pc: ParsedCard, fi: int) -> int:
    keys = [k for k in list(pc.unparsed) + list(pc.notation) if k.startswith(f"{fi}.")]
    return 1 + max((int(k.split(".")[1]) for k in keys), default=-1)


def _faces_text(pc: ParsedCard, faces) -> str:
    blocks = []
    for fi, f in enumerate(faces):
        lines = [f.name, f.type_line] + ([f.stats] if f.stats else [])
        lines += _interleave(pc, fi, _n_lines(pc, fi), list(f.lines))
        blocks.append("\n".join(lines))
    return "\n//\n".join(blocks)


@register("mtgl")
def out_mtgl(pc: ParsedCard, g: Glossary, root: Path, opts: dict) -> str:
    from mtglang.unparse import Unparser
    u = Unparser(g)
    blocks = []
    for fi, f in enumerate(pc.card.faces):
        head = [u.join([u.node(f.name), "".join(u.node(c) for c in f.cost)]), u.node(f.types)]
        if f.stats is not None:
            head.append(u.node(f.stats))
        body = []
        for k in range(_n_lines(pc, fi)):
            key = f"{fi}.{k}"
            body.append(unparsed_marker(pc.unparsed[key]) if key in pc.unparsed else pc.notation[key])
        blocks.append("\n".join(head + [""] + body))
    return "\n//\n".join(blocks)


@register("en")
def out_en(pc: ParsedCard, g: Glossary, root: Path, opts: dict) -> str:
    from mtglang.realize.en import render_card
    from mtglang.resolve import resolve_card
    return _faces_text(pc, render_card(resolve_card(pc.card, g)[0], g))


@register("bg")
def out_bg(pc: ParsedCard, g: Glossary, root: Path, opts: dict) -> str:
    from mtglang.realize.bg import render_card
    from mtglang.resolve import resolve_card
    faces = render_card(resolve_card(pc.card, g)[0], g, Path(root))
    text = _faces_text(pc, [f.old for f in faces])
    if opts.get("modern"):
        text += "\n\n" + _faces_text(pc, faces)
    return text


@register("ast")
def out_ast(pc: ParsedCard, g: Glossary, root: Path, opts: dict) -> str:
    from mtglang.ast import to_json
    return json.dumps({"card": to_json(pc.card), "unparsed": pc.unparsed}, ensure_ascii=False, indent=1)


def convert_card(card, g: Glossary, root: Path, snapshot: dict | None = None, vocab=None) -> dict:
    """Every text output plus the resolved AST for one card — the converter page's record (static and live)."""
    from mtglang.ast import to_json
    from mtglang.parse_en import parse_card
    from mtglang.resolve import resolve_card
    pc = parse_card(card, g, snapshot, vocab=vocab)
    n_lines = sum(_n_lines(pc, fi) for fi in range(len(pc.card.faces)))
    rec = {"name": card.name, "ast": None, "unparsed": pc.unparsed, "lines": n_lines,
           "parsed": n_lines - len(pc.unparsed), "outputs": {}, "errors": {}}
    try:
        rec["ast"] = to_json(resolve_card(pc.card, g)[0])
    except Exception as e:              # a resolver failure leaves the text outputs
        rec["errors"]["ast"] = f"{type(e).__name__}: {e}"
    for name in ("mtgl", "en", "bg"):
        try:
            rec["outputs"][name] = OUTPUTS[name](pc, g, Path(root), {})
        except Exception as e:          # one output failing never hides the others
            rec["errors"][name] = f"{type(e).__name__}: {e}"
    return rec


def convert(root: Path, query: str, to: str, opts: dict | None = None) -> str:
    from mtglang.glossary import load_glossary
    from mtglang.parse_en import parse_card
    from mtglang.scryfall import load_snapshot
    if to not in OUTPUTS:
        raise KeyError(f"unknown output {to!r} (have: {', '.join(sorted(OUTPUTS))})")
    root = Path(root)
    snap = load_snapshot(root / "data")
    card = find_card(root, query, snap)
    g = load_glossary(root / "glossary")
    return OUTPUTS[to](parse_card(card, g, snap), g, root, opts or {})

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

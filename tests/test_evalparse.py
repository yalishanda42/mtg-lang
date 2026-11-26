"""English → AST evaluation: structural comparison, gold ASTs, holdout."""
from functools import lru_cache
from pathlib import Path

from mtglang import ast as A
from mtglang.glossary import load_glossary
from mtglang.semparse import SemParser

ROOT = Path(__file__).parent.parent


@lru_cache(maxsize=None)
def sem():
    return SemParser(load_glossary(ROOT / "glossary"))


@lru_cache(maxsize=None)
def gold():
    from mtglang.evalparse import gold_cards
    return gold_cards(ROOT)


def test_canon_ignores_spelling():
    from mtglang.evalparse import same_ast
    assert same_ast(sem().parse_ability("◈ ✸3 → ◎"), sem().parse_ability("(◈ ✸3 → ◎)"))


def test_canon_sees_meaning():
    from mtglang.evalparse import same_ast
    assert not same_ast(sem().parse_ability("◈ ✸3 → ◎"), sem().parse_ability("◈ ✸2 → ◎"))


def test_gold_cards_unresolved():
    card = gold()["fra/unsummon"]
    nps = [n for _, n in A.walk(card) if isinstance(n, A.NP)]
    assert nps and all(n.quantity is None for n in nps)


def test_holdout_shape():
    from mtglang.evalparse import load_holdout
    h = load_holdout(ROOT)
    assert len(h) == 60
    assert sum(r.startswith("fra/") for r in h) == 30 and sum(r.startswith("trk/") for r in h) == 30
    assert h <= set(gold())


def test_canon_filter_order_is_spelling():
    from mtglang.evalparse import same_ast
    assert same_ast(sem().parse_ability("✖ ◎▣[¬⛰ ⚑○]"), sem().parse_ability("✖ ◎▣[⚑○ ¬⛰]"))

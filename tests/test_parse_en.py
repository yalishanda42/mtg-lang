"""English Oracle text → AST parser."""
from functools import lru_cache
from pathlib import Path

from conftest import DAL_RAW
from mtglang.glossary import load_glossary
from mtglang.scryfall import load_snapshot, parse_card

ROOT = Path(__file__).parent.parent


@lru_cache(maxsize=None)
def g():
    return load_glossary(ROOT / "glossary")


@lru_cache(maxsize=None)
def gold():
    from mtglang.evalparse import gold_cards
    return gold_cards(ROOT)


@lru_cache(maxsize=None)
def snap():
    return load_snapshot(ROOT / "data")


@lru_cache(maxsize=None)
def vocab():
    from mtglang.parse_en import EnVocab
    return EnVocab(g(), snap())


def card(ref):
    code, slug = ref.split("/")
    return snap()[(code, slug)]


def parsed_line(ref, face=0, k=0):
    """Parse ability k of a snapshot card's face; returns (parsed node, gold node)."""
    from mtglang.oracle import oracle_lines
    from mtglang.parse_en import CardCtx, parse_line
    c = card(ref)
    f = c.faces[face]
    line = oracle_lines(f)[k]
    return parse_line(line, CardCtx.of(c, face), vocab()), gold()[ref].faces[face].abilities[k]


def assert_line(ref, face=0, k=0):
    from mtglang.evalparse import canon
    got, want = parsed_line(ref, face, k)
    assert canon(got) == canon(want)


# ---------------------------------------------------------------- Task 3

def test_header_dal():
    from mtglang.evalparse import same_ast
    from mtglang.parse_en import parse_header
    name, cost, types, stats = parse_header(parse_card(DAL_RAW).faces[0], vocab())
    want = gold()["trk/dal-rel-augment-orphan"].faces[0]
    assert same_ast((name, cost, types, stats), (want.name, want.cost, want.types, want.stats))


def test_keyword_line():
    assert_line("fra/kwia-vigorbloom", k=0)         # Flying, vigilance, lifelink, ward {2}


def test_keyword_with_filter():
    assert_line("fra/awaken-the-inferno", k=1)      # Basic landcycling {2}


def test_name_beats_symbol_words():
    from mtglang import ast as A
    hits = vocab().match("Blood Crypt enters".split(), 0)
    assert isinstance(hits[0].ref, A.NameRef) and hits[0].ref.key == "Blood Crypt"


def test_normalises_quotes_and_reminders():
    from mtglang.parse_en import tokenize_en
    assert tokenize_en("it’s (This is reminder text.)") == tokenize_en("it's")


def test_unparsed_reported():
    from mtglang.parse_en import NoParse, parse_card as parse_en_card
    pc = parse_en_card(card("fra/apex-witchstalker"), g(), snap())
    assert all(isinstance(v, str) for v in pc.unparsed.values())
    assert "0.2" not in pc.unparsed and "0.0" not in pc.unparsed   # keyword lines parsed
    assert issubclass(NoParse, Exception)


# ---------------------------------------------------------------- Task 4

def test_triggered_line():
    assert_line("fra/vinelasher-adept", k=1)        # When this creature enters, put three +1/+1 counters on …


def test_activated_line():
    assert_line("trk/dal-rel-augment-orphan", k=1)  # {3}, Sacrifice a land: Draw a card.


def test_static_line():
    assert_line("trk/tricorder", k=0)               # Equipped creature gets +1/+1.


def _parsed(ref):
    from mtglang.parse_en import parse_card as parse_en_card
    return parse_en_card(card(ref), g(), snap(), vocab())


def test_modal_card():
    from mtglang.evalparse import canon
    pc = _parsed("fra/fatehold-charm")
    assert not pc.unparsed, pc.unparsed
    assert canon(pc.card.faces[0].abilities) == canon(gold()["fra/fatehold-charm"].faces[0].abilities)


def test_saga_chapters():
    from mtglang.evalparse import canon
    pc = _parsed("trk/those-old-scientists")
    want = gold()["trk/those-old-scientists"].faces[0].abilities
    assert canon(pc.card.faces[0].abilities[0]) == canon(want[0])          # I — Draw two cards, then discard two cards.


def test_two_faced_alignment():
    from mtglang.evalparse import canon
    pc = _parsed("fra/vigorbloom-vanguard-seed-suture")
    assert "1.0" in pc.notation and "1.0" not in pc.unparsed
    assert canon(pc.card.faces[1].abilities[0]) == canon(gold()["fra/vigorbloom-vanguard-seed-suture"].faces[1].abilities[0])


def test_partial_line_is_unparsed():
    from mtglang.parse_en import CardCtx, NoParse, parse_line
    import pytest
    ctx = CardCtx.of(card("fra/unsummon"), 0, vocab())
    with pytest.raises(NoParse):
        parse_line("Draw a card. Frobnicate the zorgle.", ctx, vocab())


def test_eval_parse_ratchet():
    import json
    from mtglang.evalparse import evaluate, summary
    base = json.loads((ROOT / "tests" / "eval_parse_baseline.json").read_text())
    assert summary(evaluate(ROOT))["gold"] >= base["gold"]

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

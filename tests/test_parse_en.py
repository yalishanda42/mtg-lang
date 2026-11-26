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
    from mtglang.cardfile import parse_card_file
    from mtglang.lineparser import LineParser
    from mtglang.semparse import SemParser
    doc, _ = parse_card_file(ROOT / "cards" / f"{ref}.mtgl", LineParser(g()))
    want = SemParser(g()).parse_ability(doc.faces[face].abilities[k].text)      # line k, not grouped modes
    return parse_line(line, CardCtx.of(c, face, vocab()), vocab()), want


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


# ---------------------------------------------------------------- iteration 1

def test_trigger_enters_or_dies():
    assert_line("fra/apex-witchstalker", k=1)       # When this creature enters or dies, you gain 2 life.


def test_trigger_choose_one():
    assert_line("fra/archive-arbiter", k=1)         # When this creature enters, choose one —


def test_quoted_loyalty_grant():
    assert_line("fra/way-of-the-wildspeaker", k=1)  # Planeswalkers you control have "[−4]: Create …"


def test_emblem():
    assert_line("fra/ajani-resolute", k=3)          # −10: You get an emblem with "Creatures you control get +2/+2."


def test_cast_noncreature_trigger():
    assert_line("trk/tal-shiar-analyst", k=1)       # Whenever you cast a noncreature spell, …


def test_face_dilemma_trigger():
    assert_line("trk/seven-of-nine", k=0)           # Whenever you face a dilemma, draw a card.


def test_self_or_another_trigger():
    assert_line("fra/mabel-valley-hero", k=0)       # Whenever Mabel or another creature you control enters, …


def test_isnt_prepared_condition():
    assert_line("fra/paradox-shaper-omit-variables", k=0)   # … if this creature isn't prepared, it becomes prepared.


def test_control_n_or_more_condition():
    assert_line("fra/deserted-beach", k=0)          # This land enters tapped unless you control two or more other lands.


def test_top_of_library():
    assert_line("trk/silicate-surveyor", k=1)       # When this creature enters, exile the top card of your library. …


def test_shared_subject_life():
    assert_line("trk/relentless-drednok", k=1)      # …: You draw a card and lose 1 life.


def test_it_after_self_event():
    assert_line("fra/warriors-blades", k=0)         # When this Equipment enters, it deals 3 damage to any target and …


def test_attacking_or_blocking():
    assert_line("fra/gideons-memorial", k=2)        # … target attacking or blocking creature.


def test_is_a_subtype():
    assert_line("fra/koth-the-geomancer", k=1)      # … If that land is a Mountain, add {R}.


def test_basic_land_or_planet():
    assert_line("trk/final-frontier", k=0)          # Search your library for a basic land card or Planet card, …


def test_basic_plains():
    assert_line("trk/oberth-class-starship", k=0)   # … search your library for a basic Plains card, …


def test_draw_trigger():
    assert_line("trk/data-new-life", k=0)           # Whenever you draw a card, …


def test_item_filter_in_or():
    assert_line("fra/puppet-crafting", k=0)         # Enchant artifact or non-Aura enchantment


# ---------------------------------------------------------------- iteration 2

def test_replacement_would():
    assert_line("fra/garruk-veiled-butcher", k=0)   # If a creature an opponent controls would die, exile it instead.


def test_condition_instead():
    assert_line("trk/eject-the-warp-core", k=1)     # … If this spell was kicked, that creature gets -6/-6 … instead.


def test_condition_counters_on_self():
    assert_line("trk/peace-in-our-time", k=1)       # … if this enchantment has twelve or more peace counters on it, …


def test_condition_didnt_cast():
    assert_line("fra/edgar-moonlit-sovereign", k=1)  # … if you didn't cast a spell this turn, …


def test_condition_wasnt_attacking():
    assert_line("fra/prophesied-end", k=0)          # Destroy target creature. If it wasn't attacking, its controller draws a card.


def test_condition_drawn_n_cards():
    assert_line("fra/lyra-tolarian-archangel", k=1)  # … if you've drawn three or more cards this turn, …


def test_reflexive_when_you_do():
    assert_line("fra/tether-technician", k=1)       # … you may discard a card. When you do, this creature deals 2 damage …


def test_triggers_only_once():
    assert_line("trk/grand-nagus-zek", k=1)         # … This ability triggers only once each turn.


def test_during_your_turn():
    assert_line("fra/skilled-battlecarver", k=0)    # During your turn, this creature has first strike.


def test_as_long_as():
    assert_line("fra/mind-meanderer", k=1)          # This creature has vigilance as long as you control a Jace planeswalker.


def test_costs_less_if():
    assert_line("fra/traxos-academy-guardian", k=0)  # This spell costs {2} less to cast if you've cast a noncreature spell …


def test_spend_mana_only():
    assert_line("fra/chandra-chill-of-compliance", k=1)  # +1: Add {U}. Spend this mana only to cast a noncreature spell.


def test_delayed_end_step():
    assert_line("trk/lrell-fierce-visionary", k=0)  # … Sacrifice it at the beginning of the next end step.


def test_choose_target_sentence():
    from mtglang.parse_en import CardCtx
    from mtglang.parse_en.ability import LineTranslator
    t = LineTranslator(CardCtx.of(card("fra/unsummon"), 0, vocab()), vocab())
    t.pending = []
    assert t.sentence("Choose target creature") == f"{vocab().O('choose')} {vocab().O('target')}{vocab().W('creature')}"


# ---------------------------------------------------------------- iteration 3

def test_tapped_token():
    assert_line("trk/sela-tal-shiar-paradox", k=1)  # … create a tapped 2/2 black Romulan creature token.


def test_named_land_token_with_ability():
    assert_line("trk/saurian-explorer", k=1)        # {6}: Create a tapped Planet land token named New Planet with "…"


def test_legendary_named_token():
    assert_line("trk/captain-jonathan-archer", k=0)  # … create Porthos, a legendary 1/1 green Dog creature token.


def test_types_among_value():
    assert_line("trk/captain-jonathan-archer", k=1)  # … where X is the number of creature types among non-Borg creatures …


def test_unless_clause_condition():
    assert_line("fra/icy-reception", k=1)           # … unless its controller pays {3}.


def test_opponent_loyalty_event():
    assert_line("fra/gideon-the-oathless", k=2)     # Whenever an opponent activates a loyalty ability, …


def test_additional_cost():
    assert_line("fra/silence-the-echo", k=0)        # As an additional cost to cast this spell, sacrifice … or pay {3}.


def test_ability_costs_less():
    assert_line("trk/suus-mahna-practitioner", k=0)  # … This ability costs {X} less to activate, where X is …


def test_once_during_each_turn():
    assert_line("trk/zefram-cochrane-warp-pioneer", k=1)  # Once during each of your turns, you may cast …


# ---------------------------------------------------------------- final review

def test_parser_reads_symbol_words_from_glossary(tmp_path):
    """One English vocabulary: renaming ◎'s word in the glossary changes what the parser accepts."""
    import re
    import shutil
    from mtglang.evalparse import canon
    from mtglang.parse_en import CardCtx, EnVocab, parse_line
    shutil.copytree(ROOT / "glossary", tmp_path / "glossary")
    p = tmp_path / "glossary" / "symbols.yaml"
    s = p.read_text()
    line = next(l for l in s.splitlines() if l.startswith("- {glyph: ◎,"))
    p.write_text(s.replace(line, re.sub(r"lex: \{en: \{word: target\b", "lex: {en: {word: chosen", line)))
    g2 = load_glossary(tmp_path / "glossary")
    v2 = EnVocab(g2, snap())
    ctx = CardCtx.of(card("fra/unsummon"), 0, v2)
    got = parse_line("Return chosen creature to its owner's hand.", ctx, v2)
    _, want = parsed_line("fra/unsummon")
    assert canon(got) == canon(want)


def test_own_multiword_name_is_self():
    assert_line("fra/cast-away-doubt", k=0)          # Draw two cards. Cast Away Doubt deals 2 damage to each player.

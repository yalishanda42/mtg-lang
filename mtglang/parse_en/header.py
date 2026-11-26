"""Card headers (name, mana cost, type line, stats) and the per-face context for self-reference."""
from __future__ import annotations

from dataclasses import dataclass

from mtglang import ast as A
from mtglang.parse_en.vocab import EnVocab, NoParse
from mtglang.semparse import SemParser, SemSyntaxError


@dataclass(frozen=True)
class CardCtx:
    name: str                       # the face's name
    card_name: str                  # the whole card's name (both faces)
    short: str | None               # a legendary card's short name ("Arni"), or lex.en.short
    type_line: str
    legendary: bool
    subtypes: tuple[str, ...] = ()

    @classmethod
    def of(cls, card, face: int = 0, vocab: EnVocab | None = None) -> "CardCtx":
        f = card.faces[face]
        left, _, right = f.type_line.partition(" — ")
        legendary = "Legendary" in left.split()
        short = None
        if vocab is not None:
            n = vocab.g.names.get(f.name)
            short = ((n.lex.get("en") or {}).get("short") if n else None)
        if short is None and legendary:
            short = f.name.split(",")[0].strip()
        subs = tuple(vocab.split_subtypes(right)) if (vocab and right) else tuple(right.split())
        return cls(f.name, card.name, short, f.type_line, legendary, subs)

    def self_names(self) -> list[str]:
        """English forms that name this card itself (longest first)."""
        out = [self.name, self.card_name]
        if self.short:
            out.append(self.short)
        if "Planeswalker" in self.type_line.split(" — ")[0]:
            out += list(self.subtypes)
        if self.legendary:
            first = self.name.split()[0].rstrip(",")
            out.append(first)
        return sorted({o for o in out if o}, key=len, reverse=True)


def parse_header(face, vocab: EnVocab):
    """``(NameRef, cost tuple, TypeLine, Stats | None)`` of a Scryfall face."""
    sem = SemParser(vocab.g)
    name = A.NameRef(face.name)
    cost = (A.Mana(face.mana_cost),) if face.mana_cost else ()
    left, dash, right = face.type_line.partition(" — ")
    parts = []
    for w in left.split():
        glyph = vocab.sym(w, kinds={"type", "object"})
        if glyph is None:
            if w not in vocab.g.names:
                raise NoParse(f"type line word {w!r}")
            glyph = f"«{w}»"
        parts.append(glyph)
    text = "".join(parts)
    if dash:
        text += " — " + " ".join(f"«{s}»" for s in vocab.split_subtypes(right))
    try:
        types = sem.parse_type_line(text)
        stats = None
        if face.power is not None and face.toughness is not None:
            stats = sem.parse_stats(f"{face.power}/{face.toughness}")
        elif face.loyalty is not None:
            stats = sem.parse_stats(f"{vocab.R('loyalty')}{face.loyalty}")
        elif face.defense is not None:
            stats = sem.parse_stats(f"{vocab.R('defense')}{face.defense}")
    except SemSyntaxError as e:
        raise NoParse(f"header: {e}") from None
    return name, cost, types, stats

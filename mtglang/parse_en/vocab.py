"""English words → glossary references, built from the glossary's ``lex.en``, keyword ``oracle`` and names."""
from __future__ import annotations

import re
from dataclasses import dataclass

from mtglang import ast as A
from mtglang.glossary import Glossary
from mtglang.oracle import strip_reminder

_QUOTES = str.maketrans({"’": "'", "‘": "'", "“": '"', "”": '"'})
_TOKEN = re.compile(r"(?:\{[^}]+\})+|[+\-−]?[\dX*]+/[+\-−]?[\dX*]+|[\w'’.-]+|[^\s\w]")


class NoParse(Exception):
    def __init__(self, reason: str):
        super().__init__(reason)
        self.reason = reason


def normalize_en(text: str) -> str:
    """Reminder text stripped, typographic quotes unified, whitespace collapsed."""
    return re.sub(r"\s+", " ", strip_reminder(text).translate(_QUOTES)).strip()


def tokenize_en(text: str) -> list[str]:
    return _TOKEN.findall(normalize_en(text))


@dataclass(frozen=True)
class Hit:
    end: int                      # index after the last matched word
    ref: A.SymRef | A.NameRef
    form: str                     # the lex.en key that matched ("noun", "pl", "verb", "oracle", "name" …)


_TYPE_LINE_KINDS = ("type", "object")


class EnVocab:
    """Reverse index of the glossary's English words. Names win over symbol words at equal length."""

    def __init__(self, g: Glossary, snapshot: dict | None = None):
        self.g = g
        self.forms: dict[tuple[str, ...], list[tuple[int, str]]] = {}
        self.ops: dict[str, int] = {}
        for i, s in enumerate(g.symbols):
            if s.syntax.get("op"):
                self.ops.setdefault(s.syntax["op"], i)
            for key, word in (s.lex.get("en") or {}).items():
                if key in ("frame",) or not isinstance(word, str):
                    continue
                self._add(word, i, key)
            if s.oracle:
                self._add(s.oracle, i, "oracle")
        self.verb_first = {k[0] for k, hits in self.forms.items()
                           if any(f in ("verb", "s") and g.symbols[i].syntax.get("kind") == "verb" for i, f in hits)}
        self.names: dict[tuple[str, ...], str] = {}
        for key, n in g.names.items():
            self.names[tuple(key.split())] = key
            for form in ("pl", "short"):
                w = (n.lex.get("en") or {}).get(form)
                if w:
                    self.names[tuple(w.split())] = key
        self.max_len = max([len(k) for k in self.forms] + [len(k) for k in self.names] + [1])
        # subtype → the card type it belongs to (from Scryfall type lines; no card files involved)
        self.subtype_of: dict[str, str] = {}
        for card in (snapshot or {}).values():
            for f in card.faces:
                left, _, right = f.type_line.partition(" — ")
                if not right:
                    continue
                kinds = left.split()
                kind = next((k for k in ("Creature", "Land", "Planeswalker", "Artifact", "Enchantment", "Battle")
                             if k in kinds), None)
                if kind is None:
                    continue
                for sub in self.split_subtypes(right):
                    self.subtype_of.setdefault(sub, kind)
        for basic in ("Plains", "Island", "Swamp", "Mountain", "Forest"):
            self.subtype_of.setdefault(basic, "Land")

    def _add(self, phrase: str, i: int, key: str) -> None:
        self.forms.setdefault(tuple(phrase.lower().split()), []).append((i, key))

    # ------------------------------------------------------------ lookups
    def split_subtypes(self, text: str) -> list[str]:
        words, out, i = text.split(), [], 0
        while i < len(words):
            for n in range(min(len(words) - i, 4), 0, -1):
                cand = " ".join(words[i:i + n])
                if n == 1 or cand in self.g.names:
                    out.append(cand)
                    i += n
                    break
        return out

    def match(self, words: list[str], i: int, kinds: set[str] | None = None) -> list[Hit]:
        """Every entry whose words start at ``words[i]``, longest first; at equal length names come first."""
        out: list[Hit] = []
        for n in range(min(self.max_len, len(words) - i), 0, -1):
            chunk = tuple(words[i:i + n])
            key = self.names.get(chunk)
            if key is not None and kinds is None:
                out.append(Hit(i + n, A.NameRef(key), "name"))
            for idx, form in self.forms.get(tuple(w.lower() for w in chunk), ()):
                s = self.g.symbols[idx]
                if kinds is None or s.syntax.get("kind") in kinds:
                    out.append(Hit(i + n, A.SymRef(idx, s.glyph), form))
        return out

    def sym(self, phrase: str, kinds: set[str] | None = None, forms: set[str] | None = None) -> str | None:
        """Glyph of the symbol whose English word is ``phrase`` (case-insensitive), or None."""
        for idx, form in self.forms.get(tuple(phrase.lower().split()), ()):
            s = self.g.symbols[idx]
            if (kinds is None or s.syntax.get("kind") in kinds) and (forms is None or form in forms):
                return s.glyph
        return None

    def W(self, phrase: str, kinds: set[str] | None = None, forms: set[str] | None = None) -> str:
        """Like ``sym`` but raises NoParse — for words the parser relies on."""
        g = self.sym(phrase, kinds, forms)
        if g is None:
            raise NoParse(f"no glossary word {phrase!r}")
        return g

    def O(self, op: str) -> str:
        """Glyph of the symbol whose syntax op is ``op``."""
        return self.g.symbols[self.ops[op]].glyph

    def sym_glyph_kind(self, glyph: str) -> str | None:
        s = self.g.lookup.get(glyph)
        return s.syntax.get("kind") if s is not None else None

    def R(self, role: str) -> str:
        return self.g.role(role).glyph

    def name(self, text: str) -> str | None:
        return self.names.get(tuple(text.split()))

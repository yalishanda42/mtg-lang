"""Noun phrases: quantifiers, counts, type heads, subtypes and filters → notation."""
from __future__ import annotations

import re

from mtglang.parse_en.vocab import NoParse

NUM = {"a": 1, "an": 1, "one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7, "eight": 8,
       "nine": 9, "ten": 10, "eleven": 11, "twelve": 12, "thirteen": 13, "twenty-five": 25, "fifteen": 15}
COLORS = {"white": "W", "blue": "U", "black": "B", "red": "R", "green": "G"}
CARD_TYPE_WORDS = {"Creature": "creature", "Land": "land", "Planeswalker": "planeswalker",
                   "Artifact": "artifact", "Enchantment": "enchantment"}
PRONOUNS = {"it", "them", "they", "he", "she", "him", "her"}


def split_top(s: str, sep: str) -> list[str]:
    """Split on ``sep`` outside quotes and brackets."""
    out, depth, q, start, i = [], 0, False, 0, 0
    while i < len(s):
        c = s[i]
        if c == '"':
            q = not q
        elif not q and c in "([{":
            depth += 1
        elif not q and c in ")]}":
            depth -= 1
        elif not q and depth == 0 and s.startswith(sep, i):
            out.append(s[start:i])
            start = i + len(sep)
            i = start
            continue
        i += 1
    out.append(s[start:])
    return out


def num(word: str) -> str | None:
    w = word.lower()
    if w in NUM:
        return str(NUM[w])
    if re.fullmatch(r"\d+|X", word):
        return word
    return None


def or_join(items: list[str], op: str) -> str:
    return items[0] if len(items) == 1 else "(" + f" {op} ".join(items) + ")"


def split_list(s: str, conj: str = "or") -> list[str]:
    """'a, b, or c' / 'a or b' / 'a and/or b' → items (connector discarded); quoted text stays whole."""
    s = s.replace(" and/or ", " or ")
    out = []
    for chunk in split_top(s, ", "):
        chunk = re.sub(rf"^(?:or|and) ", "", chunk.strip())
        for piece in split_top(chunk, f" {conj} "):
            if piece.strip():
                out.append(piece.strip())
    return out


class PhraseMixin:
    """Needs ``self.v`` (EnVocab) and ``self.ctx`` (CardCtx)."""

    last_self: bool = False

    # ------------------------------------------------------------ small pieces
    def G(self, word: str, kinds=None, forms=None) -> str:
        return self.v.W(word, kinds, forms)

    def is_self(self, s: str) -> bool:
        s = s.strip()
        if s in self.ctx.self_names():
            return True
        m = re.fullmatch(r"this (\w+(?: \w+)?)", s, re.I)
        if m:
            w = m.group(1)
            return (w.lower() in ("card", "spell", "token", "emblem", "permanent", "ability")
                    or self.v.sym(w, kinds={"type", "object"}) is not None or w in self.v.g.names)
        return False

    def color(self, word: str) -> str | None:
        w = word.lower()
        if w in COLORS:
            return f"{self.G('color')}{{{COLORS[w]}}}"
        if w == "colorless":
            return f"{self.G('color')}{self.v.O('none')}"
        return None

    def subtype_head(self, name: str, bare: bool) -> str:
        if bare:
            return f"«{name}»"
        kind = self.v.subtype_of.get(name)
        if kind in ("Creature", "Land", "Planeswalker"):
            return self.G(CARD_TYPE_WORDS[kind], kinds={"type"}) + f"«{name}»"
        return f"«{name}»"

    def type_word(self, w: str) -> str | None:
        """A single type / object word (singular or plural) → glyph, or a subtype name → «Name»."""
        g = self.v.sym(w, kinds={"type", "object"})
        if g is not None:
            return g
        key = self.v.name(w) or (self.v.name(w[:-1]) if w.endswith("s") else None) \
            or (self.v.name(w[:-2]) if w.endswith("es") else None)
        if key is not None and (self.v.g.names[key].cls == "subtype" or key in self.v.subtype_of):
            return f"«{key}»"
        return None

    # ------------------------------------------------------------ heads
    def heads(self, s: str, bare: bool = False) -> tuple[str, list[str]]:
        """'artifact creature card' / 'creature or planeswalker' / 'Klingon' → (heads notation, extra filters).

        ``bare``: subtypes stay bare (a predicate: "is a Mountain" → ∈ «Mountain»)."""
        words = s.split()
        if not words:
            raise NoParse("empty head")
        obj = None
        lg = self.v.sym(words[-1], kinds={"object"})
        if lg is not None and len(words) > 1 and lg != self.G("permanent"):
            obj, words = lg, words[:-1]
        filters: list[str] = []
        body = " ".join(words)
        body = re.sub(r"\b(non[-\w]+), (?=non)", r"\1 ", body)          # "noncreature, nonland permanent"
        m = re.fullmatch(r"(\w+) or (\w+) (.+)", body)
        if m and self.color(m.group(1)) and self.color(m.group(2)):    # "black or green creature or planeswalker"
            filters.append(or_join([self.color(m.group(1)), self.color(m.group(2))], self.v.O("or")))
            body = m.group(3)
        items = split_list(body) if (" or " in body or "," in body) else [body]
        multi = len(items) > 1
        if obj is not None and multi and any(it.lower() == "legendary" for it in items):
            # "creature or legendary spell": a choice of characteristics of one object → a filter
            alts = [self.G("legendary") if it.lower() == "legendary" else self.type_word(it) for it in items]
            if None in alts:
                raise NoParse(f"head list {body!r}")
            return obj, filters + [or_join(alts, self.v.O("or"))]
        out = []
        for it in items:
            iw = it.split()
            if obj is not None and len(iw) > 1 and self.v.sym(iw[-1], kinds={"object"}) == obj:
                iw = iw[:-1]                                          # "land card or Planet card"
            parts, legendary, basic, item_f = [], False, False, []
            for w in iw:
                lw = w.lower()
                if lw == "legendary":
                    legendary = True
                    continue
                if lw == "basic":
                    basic = True
                    continue
                if lw.startswith("non"):
                    rest = w[4:] if w[3:4] == "-" else w[3:]
                    t = self.type_word(rest)
                    if t is None:
                        raise NoParse(f"non-{rest}")
                    item_f.append(self.v.O("not") + t)
                    continue
                c = self.color(lw)
                if c is not None:
                    item_f.append(c)
                    continue
                t = self.type_word(w)
                if t is None:
                    raise NoParse(f"head word {w!r}")
                if t.startswith("«"):
                    name = t[1:-1]
                    if basic and self.v.subtype_of.get(name) == "Land":
                        t = self.G("land", kinds={"type"}) + t
                    else:
                        t = self.subtype_head(name, bare=bare or obj is not None or len(iw) > 1 or multi)
                parts.append(t)
            if legendary:
                parts.append(self.G("legendary"))
            if not parts and not (obj is not None and not multi):
                raise NoParse(f"no head in {it!r}")
            parts = [x for x in parts if not x.startswith("«")] + [x for x in parts if x.startswith("«")]
            core = "".join(parts)                                     # types, then subtypes: ⚝«Jace»
            if basic and multi:
                core = self.G("basic") + core
            elif basic:
                filters.append(self.G("basic"))
            if multi and item_f:
                core += f"[{' '.join(item_f)}]"                       # "non-Aura enchantment" binds to its item
            else:
                filters += item_f
            out.append(core)
        h = or_join(out, self.v.O("or"))
        return (obj or "") + h, filters

    # ------------------------------------------------------------ filters after the head
    def post_filters(self, s: str) -> list[str]:
        s = s.strip()
        out: list[str] = []
        while s:
            s = s.strip().lstrip(",").strip()
            if not s:
                break
            m = self._post_one(s)
            if m is None:
                raise NoParse(f"filter {s!r}")
            f, s = m
            if f:
                out.append(f)
        return out

    def _post_one(self, s: str):
        O, G = self.v.O, self.G
        T = re.escape(self.v.word("target"))
        GE, LE = re.escape(self.v.word("at_least", "prep")), re.escape(self.v.word("at_most", "prep"))
        EQ = self.v.W("equal to", kinds={"comparison"})
        rules = [
            (r"you control", lambda m: G("control", forms={"verb"}) + G("you")),
            (r"you don't control", lambda m: O("not") + G("control", forms={"verb"}) + G("you")),
            (r"(?:an opponent controls|your opponents control|opponents control)",
             lambda m: G("control", forms={"verb"}) + G("opponent")),
            (rf"{T} (player|opponent) controls", lambda m: G("control", forms={"verb"}) + O("target") + G(m.group(1))),
            (r"(?:that player|they) controls?", lambda m: G("control", forms={"verb"}) + O("that")),
            (r"you own", lambda m: G("own", forms={"verb"}) + G("you")),
            (r"from the top of your library", lambda m: G("top") + G("library") + G("you")),
            (r"(?:from|in) your (graveyard|hand|library)", lambda m: G(m.group(1)) + G("you")),
            (r"(?:from|in) (?:a|all) (graveyards?)", lambda m: G("graveyard")),
            (r"in graveyards", lambda m: G("graveyard")),
            (rf"with (power|toughness|mana value) (\d+|X) ({GE}|{LE})",
             lambda m: f"{G(m.group(1))} {O('at_least') if re.fullmatch(GE, m.group(3)) else O('at_most')} {m.group(2)}"),
            (r"with (power|toughness|mana value) (?:less than or equal to|equal to) (.+?)(?=$| with | from )",
             lambda m: f"{G(m.group(1))} {O('at_most') if 'less' in m.group(0) else EQ} {self.value(m.group(2))}"),
            (r"with (?:a|one or more) \+1/\+1 counters? on (?:it|them)", lambda m: G("counter") + "+1/+1"),
            (r"with (?:a counter|counters) on (?:it|them)", lambda m: G("counter")),
            (r"that's (\w+) or (\w+)", lambda m: or_join([self.color(m.group(1)) or "", self.color(m.group(2)) or ""],
                                                      O("or"))),
            (r"that entered this turn", lambda m: G("enter") + G("turn")),
            (r"that attacked this turn", lambda m: G("attack") + G("turn")),
            (r"of their choice", lambda m: ""),
            (r"with (\w+(?: \w+)?)", lambda m: self.keyword_glyph(m.group(1))),
        ]
        for pat, fn in rules:
            m = re.match(pat + r"(?=$|[ ,])", s)
            if m:
                try:
                    f = fn(m)
                except NoParse:
                    continue
                if f is None:
                    continue
                return f, s[m.end():]
        return None

    def keyword_glyph(self, w: str) -> str | None:
        return self.v.sym(w, kinds={"keyword"}, forms={"oracle"})

    # ------------------------------------------------------------ whole noun phrases
    def np(self, s: str, role: str = "object") -> str:
        """English noun phrase → notation phrase (raises NoParse)."""
        s = s.strip()
        O, G = self.v.O, self.G
        low = s.lower()
        if self.is_self(s):
            self.last_self = True
            return O("self")
        m = re.fullmatch(r"(this card|.+?) from your graveyard", s)
        if m and self.is_self(m.group(1)):
            self.last_self = True
            return f"{O('self')}[{G('graveyard')}{G('you')}]"
        if low in PRONOUNS or re.fullmatch(r"(that|those) (card|creature|permanent|spell|player|land|cards|creatures"
                                           r"|tokens|token|artifact|opponent|lands)s?", low):
            return O("self") if (self.last_self and low in PRONOUNS) else O("that")
        if low == "you":
            return G("you")
        m = re.fullmatch(r"(its|their|that (?:creature|permanent|spell|card)'s) (controller|owner)s?", low)
        if m:
            rel = G("controller", forms={"noun"}) if m.group(2) == "controller" else G("owner", forms={"noun"})
            return O("that") + rel
        m = re.fullmatch(r"the top (?:(\w+) )?cards? of (your|their|target player's|each player's) library", s)
        if m:
            n = num(m.group(1)) if m.group(1) else "1"
            who = {"your": G("you"), "their": O("that"), "target player's": O("target") + G("player"),
                   "each player's": O("each") + G("player")}[m.group(2)]
            self.last_self = False
            return f"{G('top')}{n}{G('library')}{who}"
        m = re.fullmatch(r"(\w+) or more (.+)", s)
        if m and num(m.group(1)):
            return f"{O('at_least')}{num(m.group(1))}{self.np(m.group(2))}"
        if low == f"any {self.v.word('target').lower()}":
            self.last_self = False
            return O("target")
        self.last_self = False
        words = s.split()
        pre, filters = "", []
        i = 0
        lw = [w.lower() for w in words]
        V = self.v
        T = V.word("target").lower()                        # one vocabulary: quantifier words from lex.en
        EACH, ALL = V.word("each").lower(), V.word("each", "pl").lower()
        UPTO = V.word("at_most").lower().split()
        ANOTHER, OTHER = V.word("other").lower(), V.word("other", "adj").lower()
        n_up = len(UPTO)
        # quantifiers
        if lw[:4] == [EACH, "of", "one", "or"] and len(lw) > 6 and lw[5] == T:
            pre, i = f"{O('each')}(1 {O('or')} {num(lw[4])}){O('target')}", 6
        elif lw[:2] == ["one", "or"] and len(lw) > 3 and lw[3] == T:
            pre, i = f"(1 {O('or')} {num(lw[2])}){O('target')}", 4
        elif lw[:n_up] == UPTO and len(lw) > n_up and num(lw[n_up]):
            pre, i = f"{O('at_most')}{num(lw[n_up])}", n_up + 1
            if i < len(lw) and lw[i] in (OTHER, ANOTHER):
                filters.append(O("other") + O("self"))
                i += 1
            if i < len(lw) and lw[i] == T:
                pre += O("target")
                i += 1
        elif lw[0] == ANOTHER and len(lw) > 1 and lw[1] == T:
            pre, i = O("target"), 2
            filters.append(O("other") + O("self"))
        elif lw[0] == T:
            pre, i = O("target"), 1
        elif lw[0] in (EACH, ALL) and len(lw) > 1:
            pre, i = O("each"), 1
            if lw[1] in (OTHER,):
                filters.append(O("other") + O("self"))
                i = 2
        elif lw[0] in ("a", "an", "one") and len(lw) > 1:
            i = 1
            if lw[1] in (OTHER, ANOTHER):
                filters.append(O("other") + O("self"))
                i = 2
        elif lw[0] == ANOTHER and len(lw) > 1:
            i = 1
            filters.append(O("other") + O("self"))
        elif lw[0] == OTHER and len(lw) > 1:
            i = 1
            filters.append(O("other") + O("self"))
        elif num(words[0]) and len(lw) > 1:
            pre, i = num(words[0]), 1
            if i < len(lw) and lw[i] == T:
                pre += O("target")
                i += 1
        if i < len(lw) and lw[i] in (OTHER,) and not filters:
            filters.append(O("other") + O("self"))
            i += 1
        # players
        rest = " ".join(words[i:])
        pl = self.player(rest)
        if pl is not None:
            return pre + pl
        # premodifiers: states
        states = []
        while True:
            m = re.match(r"(enchanted|equipped) ", rest, re.I)
            if m:
                states.append(self.v.W(m.group(1), kinds={"keyword"}, forms={"adj"}) + O("self"))
                rest = rest[m.end():]
                continue
            m = re.match(r"(attacking or blocking|attacking|blocking|untapped|tapped) ", rest)
            if not m:
                break
            st = {"attacking": G("attacking", forms={"adj"}), "blocking": G("blocking", forms={"adj"}),
                  "untapped": O("not") + G("tap"), "tapped": G("tap")}
            if m.group(1) == "attacking or blocking":
                states.append(f"({G('attack')} {O('or')} {G('block')})")
            else:
                states.append(st[m.group(1)])
            rest = rest[m.end():]
        # split head from post-filters at the first filter keyword
        m = re.search(r" (?=(you control|you don't control|an opponent controls|your opponents control|"
                      r"opponents control|target player controls|target opponent controls|that player controls|"
                      r"they control|you own|from |in |with |that's |that entered|that attacked|of their choice))",
                      rest)
        head, post = (rest[:m.start()], rest[m.start() + 1:]) if m else (rest, "")
        h, hf = self.heads(head)
        pf = self.post_filters(post)
        conds = [f for f in hf if f.startswith(O("not")) and not f.startswith(O("not") + "«")]
        conds += [f for f in pf if f.startswith(G("graveyard")) or f.startswith(G("hand")) or f.startswith(G("library"))]
        conds += [f for f in pf if f.startswith(G("control", forms={"verb"})) or f.startswith(G("own", forms={"verb"}))]
        conds += filters + states
        conds += [f for f in pf if f not in conds]
        conds += [f for f in hf if f not in conds]
        if any(f == self.G("basic") for f in conds):
            conds = [f for f in conds if f != self.G("basic")]
            h = h  # basic is written as a filter on the type: [⊡⛰]
            obj = h[0] if h and self.v.sym_glyph_kind(h[0]) == "object" else ""
            core = h[len(obj):]
            return f"{pre}{obj}[{self.G('basic')}{core}{(' ' + ' '.join(conds)) if conds else ''}]"
        if len(conds) == 1 and conds[0].startswith("(") and conds[0].endswith(")"):
            conds = [conds[0][1:-1]]
        return pre + h + (f"[{' '.join(conds)}]" if conds else "")

    def player(self, s: str) -> str | None:
        O, G = self.v.O, self.G
        low = s.lower()
        table = {"you": G("you"), "opponent": G("opponent"), "opponents": G("opponent"), "player": G("player"),
                 "players": G("player"), "your opponents": G("opponent")}
        return table.get(low)

    # ------------------------------------------------------------ values
    def value(self, s: str) -> str:
        s = s.strip()
        n = num(s)
        if n is not None and s.lower() not in ("a", "an"):
            return n
        NUMBER_OF = re.escape(self.v.word("count"))
        m = re.fullmatch(rf"{NUMBER_OF} (creature|card|basic land|planeswalker|land) types among (.+)", s)
        if m:
            pre = {"card": self.G("card"), "basic land": self.G("basic")}.get(m.group(1), "")
            return f"{self.v.O('count')}{self.v.O('types')}{pre} {self.np(m.group(2))}"
        m = re.fullmatch(r"the (greatest|total) (power|toughness|mana value) among (.+)", s)
        if m:
            agg = self.v.W(m.group(1), kinds={"prefix"}, forms={"adj"})
            return f"{agg}{self.G(m.group(2))} {self.np(m.group(3))}"
        m = re.fullmatch(rf"{NUMBER_OF} (.+)", s)
        if m:
            inner = m.group(1)
            dm = re.fullmatch(r"differently named (.+)", inner)
            if dm:
                return f"{self.v.O('count')}{self.v.O('distinct')} {self.np(dm.group(1))}"
            return f"{self.v.O('count')}{self.np(inner)}"
        m = re.fullmatch(r"(its|that creature's|this creature's) (power|toughness|loyalty)", s)
        if m:
            ref = self.v.O("that") if m.group(1) != "this creature's" else self.v.O("self")
            return ref + self.G(m.group(2))
        m = re.fullmatch(r"(.+?)'s? (power|toughness)", s)
        if m and self.is_self(m.group(1)):
            return self.v.O("self") + self.G(m.group(2))
        raise NoParse(f"value {s!r}")

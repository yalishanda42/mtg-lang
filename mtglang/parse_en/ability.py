"""Ability shapes (keyword lines, triggered, activated, static, modal, chapters, labels) and whole cards."""
from __future__ import annotations

import re
from dataclasses import dataclass, field

from mtglang import ast as A
from mtglang.parse_en.header import CardCtx, parse_header
from mtglang.parse_en.phrase import PhraseMixin, num, split_list, split_top
from mtglang.parse_en.sentence import MANA, SentenceMixin
from mtglang.parse_en.vocab import EnVocab, NoParse, normalize_en
from mtglang.semparse import SemParser, SemSyntaxError

ROMAN = {"I": 1, "II": 2, "III": 3, "IV": 4, "V": 5, "VI": 6}


class LineTranslator(PhraseMixin, SentenceMixin):
    """One Oracle line → MTG-Lang notation (the AST comes from semparse over that notation)."""

    def __init__(self, ctx: CardCtx, v: EnVocab):
        self.ctx, self.v = ctx, v
        self.pending = []
        self.last_self = False

    # ------------------------------------------------------------ shapes
    def line(self, s: str) -> str:
        s = normalize_en(s)
        O, R = self.v.O, self.v.R
        m = re.fullmatch(r"• (.+)", s)
        if m:
            return f"{R('mode_bullet')} {self.line(m.group(1))}"
        m = re.fullmatch(r"(\d+)\+ \| (.+)", s)
        if m:
            return f"{m.group(1)}+ {R('threshold_sep')} {self.line(m.group(2))}"
        m = re.fullmatch(r"((?:I|II|III|IV|V|VI)(?:, (?:I|II|III|IV|V|VI))*) — (.+)", s)
        if m:
            nums = ",".join(str(ROMAN[x]) for x in m.group(1).split(", "))
            return f"{R('chapter')}{nums} {R('label_sep')} {self.line(m.group(2))}"
        m = re.fullmatch(r"Choose (one|two|three) —", s)
        if m:
            return f"{self.G('choose', forms={'verb'})}{num(m.group(1))}"
        m = re.fullmatch(r"([^—:\"]+?) — (.+)", s)
        if m and not re.fullmatch(MANA, m.group(1)):
            label = self.label(m.group(1))
            if label is not None:
                return f"{label} {R('label_sep')} {self.line(m.group(2))}"
        kw = self.keyword_line(s)
        if kw is not None:
            return kw
        m = re.fullmatch(r"\[?([+\-−]?\d+|[+\-−]X)\]?: (.+)", s)
        if m:
            return f"{m.group(1)} {R('cost_sep')} {self.effects(m.group(2))}"
        parts = split_top(s, ": ")
        if len(parts) > 1 and not s.startswith(("When", "Whenever", "At ")):
            cost = self.costs(parts[0])
            return f"{cost} {R('cost_sep')} {self.effects(': '.join(parts[1:]))}"
        m = re.fullmatch(r"(When|Whenever|At) (.+)", s)
        if m:
            return self.triggered(m.group(1), m.group(2))
        m = re.fullmatch(r"As (.+?) enters, (.+)", s)
        if m and self.is_self(m.group(1)):
            self.last_self = True
            return f"{O('self')}{self.G('enter')} {O('replace')} {self.effects(m.group(2))}"
        return self.effects(s)

    def label(self, s: str) -> str | None:
        g = self.v.sym(s, kinds={"ability_word", "keyword"}, forms={"oracle"})
        if g is not None:
            return g
        if s in self.v.g.names:
            return f"«{s}»"
        return None

    # ------------------------------------------------------------ keyword lines
    def keyword_line(self, s: str) -> str | None:
        items = split_top(s.rstrip("."), ", ")
        out = []
        for it in items:
            k = self.keyword_item(it.strip())
            if k is None:
                return None
            out.append(k)
        return ", ".join(out)

    def keyword_item(self, s: str) -> str | None:
        words = s.split()
        for n in range(len(words), 0, -1):
            head = " ".join(words[:n])
            g = self.v.sym(head, kinds={"keyword"}, forms={"oracle"})
            if g is None:
                m = re.fullmatch(r"(\w+?)cycling", words[n - 1], re.I)
                if m and n <= 2:
                    cyc = self.v.sym("Cycling", kinds={"keyword"}, forms={"oracle"})
                    pre = " ".join(words[:n - 1] + [m.group(1)])
                    try:
                        h, f = self.heads(pre)
                    except NoParse:
                        return None
                    rest = " ".join(words[n:])
                    return f"{cyc}[{''.join(f)}{h}] {rest}".strip() if re.fullmatch(MANA, rest) else None
                continue
            rest = " ".join(words[n:])
            if not rest:
                return g
            if re.fullmatch(MANA, rest):
                return g + rest
            if rest.startswith("—"):
                try:
                    return f"{g}({self.costs(rest[1:].strip().rstrip('.'))})"
                except NoParse:
                    return None
            if rest.startswith("for "):
                try:
                    return f"{g}[{self.kind_phrase(rest[4:])}]"
                except NoParse:
                    return None
            try:
                return f"{g} {self.kind_phrase(rest)}"
            except NoParse:
                return None
        return None

    # ------------------------------------------------------------ costs
    def costs(self, s: str) -> str:
        out = []
        for c in split_top(s, ", "):
            c = c.strip()
            if re.fullmatch(MANA, c):
                out.append(c)
                continue
            m = re.fullmatch(r"Sacrifice (.+)", c)
            if m:
                out.append(self.G("sacrifice", forms={"verb"}) + self.np(m.group(1)))
                continue
            m = re.fullmatch(r"Discard (a|an|one|two) card", c)
            if m:
                out.append(self.G("discard", forms={"verb"}) + num(m.group(1)))
                continue
            m = re.fullmatch(r"Discard (.+)", c)
            if m:
                out.append(self.G("discard", forms={"verb"}) + self.np(m.group(1)))
                continue
            m = re.fullmatch(r"Exile (.+)", c)
            if m:
                out.append(f"{self.np(m.group(1))} {self.G('put', forms={'verb'})} {self.G('exile', kinds={'zone'})}")
                continue
            m = re.fullmatch(r"Tap (\w+) untapped (.+)", c)
            if m and num(m.group(1)):
                np_ = self.np(m.group(2))
                np_ = self._add_filter(np_, self.v.O("not") + self.G("tap"))
                out.append(f"{self.G('tap', forms={'verb'})}{num(m.group(1))}{np_}")
                continue
            m = re.fullmatch(r"Pay (\w+) life", c)
            if m and num(m.group(1)):
                out.append(f"{self.G('pay', forms={'verb'})}{self.G('life')}{num(m.group(1))}")
                continue
            m = re.fullmatch(r"Put (.+?) (on the bottom of your library)", c)
            if m:
                out.append(f"{self.np(m.group(1))} {self.G('put', forms={'verb'})} {self.destination(m.group(2))}")
                continue
            raise NoParse(f"cost {c!r}")
        return ", ".join(out)

    # ------------------------------------------------------------ triggers
    def triggered(self, word: str, s: str) -> str:
        O, R = self.v.O, self.v.R
        if word == "At":
            begin = self.v.word("begin")                      # "at the beginning of"
            m = re.fullmatch(rf"{re.escape(begin.split(' ', 1)[1])} (.+?), (.+)", s)
            if not m:
                raise NoParse("at the beginning")
            event, rest = self.beginning(m.group(1)), m.group(2)
        else:
            # find the comma that ends the event: try each, left to right
            event = rest = None
            for i in [k.start() for k in re.finditer(", ", s)]:
                try:
                    event = self.event(s[:i])
                except NoParse:
                    continue
                rest = s[i + 2:]
                break
            if event is None:
                raise NoParse(f"trigger event in {s!r}")
        conds = ""
        m = re.fullmatch(r"if (.+?), (.+)", rest)
        if m:
            try:
                conds = f" {O('and')} {self.condition(m.group(1))}"
                rest = m.group(2)
            except NoParse:
                pass
        return f"{event}{conds} {R('implies')} {self.effects(rest)}"

    def beginning(self, s: str) -> str:
        O, G = self.v.O, self.G
        begin = O("begin")
        m = re.fullmatch(r"(your |each |the |each player's |each opponent's |)(upkeep|end step|draw step|first main phase"
                         r"|combat on your turn)", s)
        steps = {"upkeep": G("upkeep"), "end step": G("end step"), "combat on your turn": G("combat") + G("turn") + G("you"),
                 "first main phase": G("main phase") + "1"}
        if m:
            who, step = m.group(1).strip(), m.group(2)
            if step == "draw step":
                g = G("draw", forms={"verb"})
                return f"{begin}{g} {O('each')}{G('turn')}{G('opponent') if 'opponent' in who else G('player')}"
            core = steps[step]
            if who == "your" and step != "combat on your turn":
                core += G("turn") + G("you")
            return begin + core
        m = re.fullmatch(r"combat on each player's turn", s)
        if m:
            return begin + G("combat") + G("turn") + G("player")
        raise NoParse(f"beginning of {s!r}")

    def event(self, s: str) -> str:
        O, G = self.v.O, self.G
        # several events: "this creature enters or dies"
        m = re.fullmatch(r"(.+?) ((?:enters|dies|attacks|deals combat damage to a player)"
                         r"(?: or (?:enters|dies|attacks|deals combat damage to a player))+)", s)
        if m:
            verbs = m.group(2).split(" or ")
            return "(" + f" {O('or')} ".join(self.event(f"{m.group(1)} {v_}") for v_ in verbs) + ")"
        m = re.fullmatch(r"(.+?) (enters|enter|dies|die|attacks|attack|becomes tapped)( untapped| tapped)?", s)
        if m:
            verb = {"enters": G("enter"), "enter": G("enter"), "dies": G("die"), "die": G("die"),
                    "attacks": G("attack", forms={"verb"}), "attack": G("attack", forms={"verb"}),
                    "becomes tapped": G("tap")}[m.group(2)]
            subj = self.event_subject(m.group(1))
            st = ""
            if m.group(3) == " untapped":
                st = f"[{O('not')}{G('tap')}]"
            elif m.group(3) == " tapped":
                st = f"[{G('tap')}]"
            return subj + verb + st
        m = re.fullmatch(r"one or more (.+?) leave (your graveyard)", s)
        if m:
            np_ = self._add_filter(self.np(m.group(1)), G("graveyard") + G("you"))
            return f"{O('at_least')}1{np_}{G('leave the battlefield', forms={'verb'})}"
        m = re.fullmatch(r"you gain life", s)
        if m:
            return f"{G('you')} {G('life')}+"
        m = re.fullmatch(r"(you|an opponent|a player) draws? a card", s)
        if m:
            return f"{self.np(m.group(1))} {G('draw', forms={'verb'})}"
        m = re.fullmatch(r"(.+?) deals combat damage to (a player|an opponent|you)", s)
        if m:
            return f"{self.np(m.group(1))} {G('damage')}{G('combat')} {G('put', forms={'verb'})} {self.np(m.group(2))}"
        m = re.fullmatch(r"(you|an opponent|a player) activates? a loyalty ability", s)
        if m:
            return f"{self.np(m.group(1))} {G('activate', forms={'verb'})}{G('loyalty')}"
        m = re.fullmatch(r"(you|an opponent|a player) (\w+) or (\w+)", s)
        if m:
            a = self.v.sym(m.group(2), kinds={"verb"}, forms={"verb", "s"})
            b = self.v.sym(m.group(3), kinds={"verb"}, forms={"verb", "s"})
            if a and b:
                return f"{self.np(m.group(1))} ({a} {O('or')} {b})"
        m = re.fullmatch(r"(you|an opponent|a player) (attack|attacks)", s)
        if m:
            return f"{self.np(m.group(1))} {G('attack', forms={'verb'})}"
        # general: subject + verb phrase ("you cast a noncreature spell", "you face a dilemma")
        words = s.split(" ")
        for i in range(1, len(words)):
            try:
                subj = self.np(" ".join(words[:i]), role="subject")
                return f"{subj} {self.vp(' '.join(words[i:]), third=True, subject=subj)}"
            except NoParse:
                continue
        raise NoParse(f"event {s!r}")

    def event_subject(self, s: str) -> str:
        """'Mabel or another creature you control' → (◈ ∨ ♞[⚑● ≠◈])."""
        m = re.fullmatch(r"(.+?) or (another .+)", s)
        if m and self.is_self(m.group(1)):
            self.last_self = True
            other = self.np(m.group(2), role="subject")
            self.last_self = False
            return f"({self.v.O('self')} {self.v.O('or')} {other})"
        return self.np(s, role="subject")

    # ------------------------------------------------------------ quoted abilities
    def quoted(self, s: str) -> str:
        sub = LineTranslator(self.ctx, self.v)
        sub.quoted_holder = True
        return sub.line(s)


@dataclass
class ParsedCard:
    card: A.Card
    unparsed: dict[str, str] = field(default_factory=dict)     # "<face>.<k>" → English line
    notation: dict[str, str] = field(default_factory=dict)     # "<face>.<k>" → notation the parser wrote


def parse_line(line: str, ctx: CardCtx, v: EnVocab) -> A.Node:
    """One Oracle line → one ability node (unresolved, as semparse builds it). Raises NoParse."""
    node, _ = parse_line_n(line, ctx, v)
    return node


def parse_line_n(line: str, ctx: CardCtx, v: EnVocab) -> tuple[A.Node, str]:
    text = LineTranslator(ctx, v).line(line)
    try:
        return SemParser(v.g).parse_ability(text), text
    except SemSyntaxError as e:
        raise NoParse(f"notation {text!r}: {e}") from None
    except Exception as e:              # a semparse bug on odd input never stops a corpus run
        raise NoParse(f"notation {text!r}: {type(e).__name__}: {e}") from None


def parse_card(card, g, snapshot: dict | None = None, vocab: EnVocab | None = None) -> ParsedCard:
    from mtglang.oracle import oracle_lines
    from mtglang.semparse import group_modes
    v = vocab or EnVocab(g, snapshot)
    faces, unparsed, notation = [], {}, {}
    for fi, f in enumerate(card.faces):
        ctx = CardCtx.of(card, fi, v)
        name, cost, types, stats = parse_header(f, v)
        abilities = []
        for k, line in enumerate(oracle_lines(f)):
            try:
                node, text = parse_line_n(line, ctx, v)
            except NoParse:
                unparsed[f"{fi}.{k}"] = line
                continue
            abilities.append(node)
            notation[f"{fi}.{k}"] = text
        try:
            grouped = tuple(group_modes(abilities, g))
        except Exception:
            grouped = tuple(abilities)
        faces.append(A.Face(name, cost, types, stats, grouped))
    return ParsedCard(A.Card(tuple(faces)), unparsed, notation)

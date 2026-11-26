"""Sentences, joins, conditions and clauses (verb phrases) → notation."""
from __future__ import annotations

import re

from mtglang.parse_en.phrase import COLORS, num, split_list, split_top
from mtglang.parse_en.vocab import NoParse

PT = r"[+\-−]?[\dX]+/[+\-−]?[\dX]+"
MANA = r"(?:\{[^}]+\})+"

# Trailing time phrases: English → (op/word lookups done at call time)
TIMES = [
    (r" until end of turn$", lambda s: s.G("until end of turn")),
    (r" until the end of your next turn$", lambda s: s.G("until end of turn") + s.v.O("next") + s.G("turn") + s.G("you")),
    (r" until your next turn$", lambda s: f"{s.v.O('until')}{s.v.O('next')}{s.G('turn')}{s.G('you')}"),
    (r" this turn$", lambda s: s.G("turn")),
]


class SentenceMixin:
    pending: list[str]

    # ------------------------------------------------------------ effects (several sentences)
    def effects(self, text: str) -> str:
        """Sentences separated by '. ' → notation sentences joined by ' ; '."""
        text = text.strip()
        if text.endswith("."):
            text = text[:-1]
        text = re.sub(r'\."(?= [A-Z])', '".', text)            # 'with "… color." Activate …' → two sentences
        parts = [p.strip() for p in split_top(text, ". ") if p.strip()]
        out: list[str] = []
        for p in parts:
            self.pending = []
            m = re.fullmatch(rf"{re.escape(self.v.word('restrict'))} (.+?)\.?", p, re.I)
            if m and out:                         # a restriction on the mana just added: same sentence
                out[-1] += f" {self.v.O('restrict')} {self.vp(m.group(1), third=False)}"
                continue
            out.append(self.sentence(p))
            out += self.pending
        return " ; ".join(o for o in out if o)

    def sentence(self, s: str) -> str:
        s = s.strip().rstrip(".")
        O = self.v.O
        m = re.fullmatch(r"[Cc]hoose (one|two|three) ?—?", s)
        if m:
            return f"{self.G('choose', forms={'verb'})}{num(m.group(1))}"
        m = re.fullmatch(r"Then (.+)", s)
        if m:
            s = m.group(1)
            s = s[0].upper() + s[1:]
        m = re.fullmatch(r"(.+), where X is (.+)", s)
        if m:
            body = self.sentence(m.group(1))
            self.pending.insert(0, f"X {O('bind')} {self.value(m.group(2))}")
            return body
        m = re.fullmatch(r"When you do, (.+)", s)
        if m:
            return f"({O('did')} {self.v.R('implies')} {self.chain(m.group(1))})"
        m = re.fullmatch(r"This ability triggers only once each turn", s)
        if m:
            return f"{O('at_most')}1{self.G('turn')}"
        m = re.fullmatch(r"[Cc]hoose a color", s)
        if m:
            return self.G("choose", forms={"verb"}) + self.G("color")
        m = re.fullmatch(r"[Cc]hoose a creature type", s)
        if m:
            return f"{self.G('choose', forms={'verb'})} {O('types')}{self.G('creature')}"
        m = re.fullmatch(r"During your turn, (.+)", s)
        if m:
            return f"{self.chain(m.group(1))} {O('while')} {self.G('turn')}{self.G('you')}"
        m = re.fullmatch(rf"(.+) {re.escape(self.v.word('while'))} (.+)", s)
        if m:
            try:
                return f"{self.chain(m.group(1))} {O('while')} {self.condition(m.group(2))}"
            except NoParse:
                pass
        m = re.fullmatch(r"(.+?) costs? (\{[^}]+\}) (less|more) to cast if (.+)", s)
        if m and self.is_self(m.group(1)):
            g = self.G("cost less" if m.group(3) == "less" else "cost more", forms={"verb"})
            return f"{self.condition(m.group(4))} {O('if')} {O('self')} {g}{m.group(2)}"
        m = re.fullmatch(rf"(.+) {re.escape(self.v.word('begin'))} the {re.escape(self.v.word('next'))} end step", s)
        if m:
            return f"({O('begin')}{O('next')}{self.G('end step')} {self.v.R('implies')} {self.chain(m.group(1))})"
        m = re.fullmatch(r"As an additional cost to cast this spell, (.+)", s)
        if m:
            alts = [a.strip() for a in re.split(r" or (?=pay |sacrifice |discard |exile |behold |tap )", m.group(1))]
            out = []
            for a in alts:
                pm = re.fullmatch(r"pay (\{[^}]+\}+)", a)
                out.append(pm.group(1) if pm else self.vp(a, third=False))
            return f"{self.G('additional cost')} " + f" {O('or')} ".join(out)
        m = re.fullmatch(r"This ability costs (\{[^}]+\}) (less|more) to activate", s)
        if m:
            g = self.G("cost less" if m.group(2) == "less" else "cost more", forms={"verb"})
            return f"{self.G('activate', forms={'verb'})} {g}{m.group(1)}"
        m = re.fullmatch(r"Once during each of your turns, (.+)", s)
        if m:
            return f"{self.chain(m.group(1))} {O('at_most')}1{self.G('turn')}{self.G('you')}"
        m = re.fullmatch(r"Activate only (.+)", s)
        if m:
            return self.limits(m.group(1))
        instead = self.v.g.symbols[self.v.ops["replace"]].lex["en"]["word"]
        did = re.escape(self.v.word("did")).replace("you", "(?:you|they)")
        didnt = re.escape(self.v.word("didnt")).replace("you", "(?:you|they)").replace("don't", "(?:don't|can't|didn't)")
        m = re.fullmatch(rf"{did}, (.+)", s, re.I)
        if m:
            return f"{O('did')} {O('if')} {self.chain(m.group(1))}"
        m = re.fullmatch(rf"{didnt}, (.+)", s, re.I)
        if m:
            return f"{O('didnt')} {O('if')} {self.chain(m.group(1))}"
        m = re.fullmatch(rf"If (.+?) would (.+?), (.+) {instead}", s)
        if m:
            try:
                return f"{self.would(m.group(1), m.group(2))} {O('replace')} {self.chain(m.group(3))}"
            except NoParse:
                pass
        m = re.fullmatch(r"If (.+?), (.+)", s)
        if m:
            try:
                cond = self.condition(m.group(1))
                then = m.group(2)
                lead = ""
                if then.endswith(" " + instead):
                    then, lead = then[:-len(instead) - 1], O("replace") + " "
                elif then.startswith(instead + " "):
                    then, lead = then[len(instead) + 1:], O("replace") + " "
                return f"{cond} {O('if')} {lead}{self.chain(then)}"
            except NoParse:
                pass
        m = re.fullmatch(r"For each (.+?), (.+)", s)
        if m:
            return f"({O('each')}{self.np(m.group(1))}) {self.chain(m.group(2))}"
        m = re.fullmatch(r"Until end of turn, (.+)", s)
        if m:
            return f"({self.chain(m.group(1))}) {self.G('until end of turn')}"
        m = re.fullmatch(r"Until your next turn, (.+)", s)
        if m:
            return f"({self.chain(m.group(1))}) {O('until')}{O('next')}{self.G('turn')}{self.G('you')}"
        m = re.fullmatch(r"Until the end of your next turn, (.+)", s)
        if m:
            return f"{self.chain(m.group(1))} {self.G('until end of turn')}{O('next')}{self.G('turn')}{self.G('you')}"
        m = re.fullmatch(r"(.+) unless (.+)", s)
        if m:
            return f"{self.chain(m.group(1))} {O('not')}{O('if')} {self.condition(m.group(2))}"
        return self.chain(s)

    def limits(self, s: str) -> str:
        O = self.v.O
        out = []
        for part in re.split(r" and ", s):
            part = part.strip()
            if part in ("as a sorcery", "only as a sorcery"):
                out.append(O("only") + self.G("sorcery"))
            elif part in ("once each turn", "only once each turn"):
                out.append(f"{O('only')} {O('at_most')}1{self.G('turn')}")
            elif part == "during your turn":
                out.append(O("only") + self.G("turn") + self.G("you"))
            elif part.startswith("if "):
                out.append(f"{O('only')}({self.condition(part[3:])})")
            else:
                raise NoParse(f"limit {part!r}")
        return f" {O('and')} ".join(out)

    # ------------------------------------------------------------ chains: ', then' / ' and '
    def chain(self, s: str) -> str:
        O = self.v.O
        parts = [p for p in re.split(r", then | and then ", s)]
        if len(parts) > 1:
            return " ; ".join(self.chain(p) for p in parts)
        # "search ..., reveal it, put it into your hand" : comma lists of imperative clauses
        commas = split_top(s, ", ")
        if len(commas) > 1 and all(self._starts_imperative(c) for c in commas[1:]):
            return " ; ".join(self.clause(c) for c in commas)
        try:
            return self.clause(s)
        except NoParse as first:
            # X and Y — try each split on ' and ' (left to right)
            idx = [m.start() for m in re.finditer(r" and ", s)]
            for i in idx:
                a, b = s[:i], s[i + 5:]
                try:
                    left = self.clause(a)
                except NoParse:
                    continue
                try:
                    right = self.clause(b, shared=True)
                except NoParse:
                    continue
                return f"{left} {O('and')} {right}"
            raise first

    def _starts_imperative(self, s: str) -> bool:
        w = s.split()[0].lower() if s.split() else ""
        return w in ("then",) or self.v.sym(w, kinds={"verb", "zone"}, forms={"verb"}) is not None \
            or w in ("return", "put", "reveal", "shuffle", "exile", "create", "draw", "discard", "search")

    # ------------------------------------------------------------ conditions
    def condition(self, s: str) -> str:
        O, G = self.v.O, self.G
        s = s.strip()
        m = re.fullmatch(r"you control (\w+) or more (.+)", s)
        if m and num(m.group(1)):
            np_ = self._add_filter(self.np(m.group(2)), G("control", forms={"verb"}) + G("you"))
            return f"{O('count')}{np_} {O('at_least')} {num(m.group(1))}"
        m = re.fullmatch(r"(.+?) (isn't|is) (prepared|tapped|untapped|attacking)", s)
        if m:
            st = {"prepared": G("prepared", forms={"ed"}), "tapped": G("tap"), "untapped": O("not") + G("tap"),
                  "attacking": G("attacking", forms={"adj"})}[m.group(3)]
            neg = O("not") if m.group(2) == "isn't" else ""
            return f"{neg}{self.np(m.group(1), role='subject')}{st}"
        m = re.fullmatch(r"(.+?) has (\w+) or more (\w+) counters on (?:it|her|him)", s)
        if m and num(m.group(2)):
            who = self.np(m.group(1), role="subject")
            return f"{O('count')}{self.counter(m.group(3))}[{who}] {O('at_least')} {num(m.group(2))}"
        m = re.fullmatch(r"there are (\w+) or more (.+?) counters on (.+)", s)
        if m and num(m.group(1)):
            return f"{O('count')}{self.counter(m.group(2))}[{self.np(m.group(3))}] {O('at_least')} {num(m.group(1))}"
        m = re.fullmatch(r"there are (\w+) or more (cards?) in (your|their) (graveyard|hand|library)", s)
        if m and num(m.group(1)):
            who = G("you") if m.group(3) == "your" else O("that")
            return f"{O('count')}{G('card')}[{G(m.group(4))}{who}] {O('at_least')} {num(m.group(1))}"
        m = re.fullmatch(r"you have no cards in (?:your )?(hand|graveyard|library)", s)
        if m:
            return f"{O('count')}{G('card')}[{G(m.group(1))}{G('you')}] {self.v.W('equal to', kinds={'comparison'})} 0"
        m = re.fullmatch(r"your life total is (\w+) or (less|greater)", s)
        if m and num(m.group(1)):
            cmp_ = O("at_most") if m.group(2) == "less" else O("at_least")
            return f"{G('life')}{G('you')} {cmp_} {num(m.group(1))}"
        m = re.fullmatch(r"(it|that creature|that permanent|.+?) (wasn't|was) (attacking|blocking)", s)
        if m:
            st = G("attacking", forms={"adj"}) if m.group(3) == "attacking" else G("blocking", forms={"adj"})
            neg = O("not") if m.group(2) == "wasn't" else ""
            return f"{neg}{self.np(m.group(1), role='subject')}{st}"
        m = re.fullmatch(r"(it|.+?) (isn't|is not) an? (.+)", s)
        if m:
            who = self.np(m.group(1), role="subject")
            return f"{O('not')}({who} {self.v.W('be', forms={'verb'})} {self.kind_phrase(m.group(3))})"
        m = re.fullmatch(r"you don't control (.+)", s)
        if m:
            np_ = self._add_filter(self.np(m.group(1)), G("control", forms={"verb"}) + G("you"))
            return f"{O('not')}{O('exists')}{np_}"
        m = re.fullmatch(r"you've (drawn|cast) (\w+) or more (.+?) this turn", s)
        if m and num(m.group(2)):
            verb = G("draw", forms={"verb"}) if m.group(1) == "drawn" else G("cast", forms={"verb"})
            obj = "" if m.group(1) == "drawn" else self.np(m.group(3))
            return f"{O('count')}{verb}{G('you')}{obj} {G('turn')} {O('at_least')} {num(m.group(2))}"
        m = re.fullmatch(r"you didn't (.+) this turn", s)
        if m:
            return f"{O('not')}({G('you')} {self.past_event(m.group(1))} {G('turn')})"
        m = re.fullmatch(r"you (gained life|faced a dilemma|.+?ed) this turn", s)
        if m:
            return f"{G('you')} {self.past_event(m.group(1))} {G('turn')}"
        m = re.fullmatch(r"this spell was cast from (?:a|your) graveyard", s)
        if m:
            return f"{O('self')} {G('cast', forms={'verb'})}[{G('graveyard')}]"
        m = re.fullmatch(r"you cast (it|him|her)", s)
        if m:
            return f"{G('you')} {G('cast', forms={'verb'})}{O('self')}"
        GE, LE = self.v.word("at_least", "prep"), self.v.word("at_most", "prep")
        CMP = f"({re.escape(GE)}|{re.escape(LE)})"
        m = re.fullmatch(rf"(.+?)'s? (power|toughness|mana value) (?:is|was) (\w+) {CMP}", s)
        if m and num(m.group(3)):
            who = O("that") if m.group(1).lower() in ("that permanent", "that creature", "its", "it") else \
                self.np(m.group(1), role="subject")
            cmp_ = O("at_least") if m.group(4) == GE else O("at_most")
            return f"{who}{G(m.group(2))} {cmp_} {num(m.group(3))}"
        m = re.fullmatch(rf"(her|his|its) (power|toughness) is (\w+) {CMP}", s)
        if m and num(m.group(3)):
            cmp_ = O("at_least") if m.group(4) == GE else O("at_most")
            who = O("self") if self.last_self else O("that")
            return f"{who}{G(m.group(2))} {cmp_} {num(m.group(3))}"
        m = re.fullmatch(r"you control (.+)", s)
        if m:
            np_ = self.np(m.group(1))
            return O("exists") + self._add_filter(np_, G("control", forms={"verb"}) + G("you"))
        try:
            return self.clause(s)                 # "its controller pays {3}"
        except NoParse:
            pass
        m = re.fullmatch(r"this spell was kicked", s)
        if m:
            return O("self") + self.G("kicker", forms={"oracle"})
        m = re.fullmatch(r"(it|that land|that creature|that permanent|it's|that card)(?: is|'s) an? (.+)", s)
        if m:
            return f"{O('that')} {self.v.W('be', forms={'verb'})} {self.kind_phrase(m.group(2))}"
        m = re.fullmatch(r"(.+?) is an? (.+)", s)
        if m and self.is_self(m.group(1)):
            self.last_self = True
            return f"{O('self')} {self.v.W('be', forms={'verb'})} {self.kind_phrase(m.group(2))}"
        m = re.fullmatch(r"(a|an|two or more|three or more|(\w+) or more) (.+?) died this turn", s)
        if m:
            body = self.np(m.group(3)) + G("die") + G("turn")
            if m.group(1) in ("a", "an"):
                return O("exists") + body
            return f"{O('count')}{body} {O('at_least')} {num(m.group(1).split()[0])}"
        m = re.fullmatch(r"X is (\d+) or more", s)
        if m:
            return f"X {O('at_least')} {m.group(1)}"
        m = re.fullmatch(r"you've (.+) this turn", s)
        if m:
            return f"{G('you')} {self.past_event(m.group(1))} {G('turn')}"
        m = re.fullmatch(r"you (?:gained life|didn't cast a spell) this turn", s)
        raise NoParse(f"condition {s!r}")

    def would(self, subj: str, verb: str) -> str:
        """The event of a replacement: 'a creature an opponent controls' + 'die' → ♞[⚑○]☠."""
        O, G = self.v.O, self.G
        time = ""
        if verb.endswith(" this turn"):
            verb, time = verb[:-10], " " + G("turn")
        events = {"die": G("die"), "be destroyed": G("destroy", forms={"verb"})}
        if verb not in events:
            raise NoParse(f"would {verb!r}")
        return self.np(subj, role="subject") + events[verb] + time

    def past_event(self, s: str) -> str:
        O, G = self.v.O, self.G
        if s in ("gained life", "gain life"):
            return f"{G('life')}+"
        if s in ("faced a dilemma", "face a dilemma"):
            return G("face a dilemma", forms={"ed", "verb"})
        m = re.fullmatch(r"(?:cast|casts) (.+)", s)
        if m:
            return f"{G('cast', forms={'verb'})} {self.np(m.group(1))}"
        m = re.fullmatch(r"cast (.+)", s)
        if m:
            return f"{G('cast')} {self.np(m.group(1))}"
        m = re.fullmatch(r"(\w+) or (\w+)", s)
        if m:
            a = self.v.sym(m.group(1), kinds={"verb"}, forms={"ed", "pp"})
            b = self.v.sym(m.group(2), kinds={"verb"}, forms={"ed", "pp"})
            if a and b:
                return f"({a} {O('or')} {b})"
        raise NoParse(f"past event {s!r}")

    def kind_phrase(self, s: str) -> str:
        h, f = self.heads(s, bare=True)
        return h + (f"[{' '.join(f)}]" if f else "")

    def _add_filter(self, np_: str, f: str) -> str:
        """Add a filter condition; control/owner/zone conditions go first (``[≠◈ ⚑●]`` would read ≠ (◈⚑) ●)."""
        if np_.endswith("]"):
            i = np_.rindex("[")
            return f"{np_[:i]}[{f} {np_[i + 1:-1]}]"
        return np_ + f"[{f}]"

    # ------------------------------------------------------------ clauses
    def clause(self, s: str, shared: bool = False) -> str:
        ls = self.last_self
        try:
            return self._clause_t(s, shared)
        except NoParse:
            self.last_self = ls                 # a failed attempt never changes what "it" refers to
            raise

    def _clause_t(self, s: str, shared: bool) -> str:
        s = s.strip()
        O, G = self.v.O, self.G
        for pat, fn in TIMES:
            m = re.search(pat, s)
            if m:
                try:
                    return self._clause(s[:m.start()], shared) + " " + fn(self)
                except NoParse:
                    break
        return self._clause(s, shared)

    def _clause(self, s: str, shared: bool) -> str:
        O, G = self.v.O, self.G
        m = re.fullmatch(rf"you {re.escape(self.v.word('may'))} (.+)", s, re.I)
        if m:
            return f"{G('you')} {O('may')} {self.vp(m.group(1), third=False)}"
        # imperative / shared-subject verb phrase
        low = s[:1].lower() + s[1:]
        ls = self.last_self
        try:
            return self.vp(low, third=shared, subject="shared" if shared else None)
        except NoParse as e:
            first = e
        # subject + verb phrase: split before a finite verb
        words = s.split(" ")
        for i in range(1, len(words)):
            w = words[i].lower()
            if not self._finite(w):
                continue
            subj, rest = " ".join(words[:i]), " ".join(words[i:])
            self.last_self = ls
            try:
                subj_n = self.subject(subj)
            except NoParse:
                continue
            try:
                vp = self.vp(rest, third=True, subject=subj_n)
            except NoParse:
                continue
            return f"{subj_n} {vp}".strip() if not vp.startswith("\0") else vp[1:]
        raise first

    def subject(self, s: str) -> str:
        return self.np(s, role="subject")

    def _finite(self, w: str) -> bool:
        if w in ("can't", "doesn't", "don't", "may", "is", "are", "has", "have", "get", "gets", "gain", "gains",
                 "deal", "deals", "lose", "loses", "become", "becomes", "enter", "enters", "cost", "costs", "each",
                 "draw", "draws", "assigns", "aren't", "isn't", "puts", "put", "reveals", "looks", "fights",
                 "sacrifices", "discards", "exiles", "creates", "untaps", "shuffles"):
            return True
        return w in self.v.verb_first

    # ------------------------------------------------------------ verb phrases
    def vp(self, s: str, third: bool, subject: str | None = None) -> str:
        last = None
        ls = self.last_self
        for rule in self._vp_rules(s.strip(), third, subject):
            saved = list(self.pending)
            try:
                out = rule()
                if out is None:
                    raise NoParse("rule declined")
                return out
            except NoParse as e:
                self.pending[:] = saved
                self.last_self = ls
                last = e
        raise NoParse(f"verb phrase {s.strip()!r}")

    def _vp_rules(self, s: str, third: bool, subject: str | None):
        O, G = self.v.O, self.G
        s = s.strip()
        V = r"(?:{})"

        def verb(base: str, s3: str | None = None) -> str:
            s3 = s3 or (base + "s")
            return f"(?:{s3}|{base})"

        # P/T change, keyword grant
        m = re.fullmatch(rf"{verb('get')} ({PT})(?: and {verb('gain', 'gains')}| and {verb('have', 'has')})? ?(.*)", s)
        if m:
            def _r():
                out = self.pt(m.group(1))
                if m.group(2):
                    out += f" {O('and')} " + self.grant(m.group(2))
                elif s.split(" ", 2)[-1] != m.group(1):
                    raise NoParse("get +x/+x tail")
                return out
            yield _r
        m = re.fullmatch(rf"{verb('get')} ({PT}) for each (.+)", s)
        if m:
            def _r():
                return f"{self.pt(m.group(1))} {O('times')} {O('count')}{self.np(m.group(2))}"
            yield _r
        m = re.fullmatch(rf"(?:{verb('gain')}|{verb('have', 'has')}) (.+)", s)
        if m:
            def _r():
                return self.grant(m.group(1))
            yield _r
        m = re.fullmatch(rf"{verb('have', 'has')} base power and toughness ({PT})", s)
        if m:
            def _r():
                return f"{self.G('base power and toughness')}{m.group(1)}"
            yield _r
        m = re.fullmatch(rf"{verb('lose', 'loses')} all abilities", s)
        if m:
            def _r():
                return f"{self.G('lose', forms={'verb'})}{O('each')}"
            yield _r
        # damage
        m = re.fullmatch(rf"{verb('deal')} (\w+) damage to (.+)", s)
        if m and num(m.group(1)):
            def _r():
                return f"{G('damage')}{num(m.group(1))} {G('put', forms={'verb'})} {self.np(m.group(2))}"
            yield _r
        m = re.fullmatch(rf"{verb('deal')} damage equal to (.+?) to (.+)", s)
        if m:
            def _r():
                return f"{G('damage')}{self.value(m.group(1))} {G('put', forms={'verb'})} {self.np(m.group(2))}"
            yield _r
        # life
        m = re.fullmatch(rf"({verb('gain')}|{verb('lose', 'loses')}) (\w+) life", s)
        if m and num(m.group(2)):
            def _r():
                sign = "+" if m.group(1).startswith("gain") else "-"
                return f"{G('life')}{sign}{num(m.group(2))}" if subject else f"{G('you')} {G('life')}{sign}{num(m.group(2))}"
            yield _r
        m = re.fullmatch(rf"({verb('gain')}|{verb('lose', 'loses')}) life equal to (.+)", s)
        if m:
            def _r():
                sign = "+" if m.group(1).startswith("gain") else "-"
                self.pending.append(f"X {O('bind')} {self.value(m.group(2))}")
                return f"{G('life')}{sign}X" if subject else f"{G('you')} {G('life')}{sign}X"
            yield _r
        # amount verbs: draw / discard / mill / surveil / scry / empower
        m = re.fullmatch(r"(\w+(?: \w+)?) (a|an|one|two|three|four|five|six|seven|eight|X|\d+) (cards?)", s)
        if m:
            def _r():
                g = self._verb_glyph(m.group(1), third)
                if g is not None:
                    return f"{g}{num(m.group(2))}"
            yield _r
        m = re.fullmatch(r"(\w+(?: \w+)?) (X|\d+)", s)
        if m:
            def _r():
                g = self._verb_glyph(m.group(1), third)
                if g is not None and self.v.g.lookup[g].syntax.get("args") == ["amount"]:
                    return f"{g}{m.group(2)}"
            yield _r
        m = re.fullmatch(r"(draw|draws) cards equal to (.+)", s)
        if m:
            def _r():
                self.pending.append(f"X {O('bind')} {self.value(m.group(2))}")
                return f"{G('draw', forms={'verb'})}X"
            yield _r
        m = re.fullmatch(r"(draw|draws) a card for each (.+)", s)
        if m:
            def _r():
                return f"{G('draw', forms={'verb'})} {O('count')}{self.np(m.group(2))}"
            yield _r
        m = re.fullmatch(r"(discard|discards) (your|their) hand", s)
        if m:
            def _r():
                return f"{G('discard', forms={'verb'})}{G('hand')}{G('you') if m.group(2) == 'your' else ''}"
            yield _r
        # zero-argument verbs
        g = self._verb_glyph(s, third)
        if g is not None and (not self.v.g.lookup[g].syntax.get("args") or " " in s):   # "win the game"
            def _r():
                return g
            yield _r
        if s.lower() in ("shuffle", "shuffles"):
            def _r():
                return G("shuffle", forms={"verb"})
            yield _r
        # create tokens
        m = re.fullmatch(rf'{verb("get")} an emblem with "(.+)"', s)
        if m:
            def _r():
                return (f"{G('create', forms={'verb'})} {G('emblem')} {G('gain', forms={'verb'})} "
                        f"({self.quoted(m.group(1))})")
            yield _r
        m = re.fullmatch(rf"{verb('create')} (.+)", s)
        if m:
            def _r():
                return self.create(m.group(1))
            yield _r
        # put counters
        m = re.fullmatch(r"(?:put|puts) (a|an|one|two|three|four|X|\d+) (.+?) counters? on (.+)", s)
        if m:
            def _r():
                n = num(m.group(1))
                return f"{'' if n == '1' else n}{self.counter(m.group(2))} {G('put', forms={'verb'})} {self.np(m.group(3))}"
            yield _r
        m = re.fullmatch(r"(?:put|puts) (.+?) (onto the battlefield.*|into (?:your|their|its owner's) (?:hand|graveyard).*"
                         r"|on (?:top|the bottom) of (?:your|their|its owner's) library)", s)
        if m:
            def _r():
                obj = self.np(m.group(1))
                return f"{obj} {G('put', forms={'verb'})} {self.destination(m.group(2))}"
            yield _r
        # return / exile / destroy / sacrifice / tap / untap / counter / fight
        m = re.fullmatch(r"return (.+?) (to (?:the battlefield|its owner's hand|your hand|their owner's hand).*)", s)
        if m:
            def _r():
                return f"{self.np(m.group(1))} {G('put', forms={'verb'})} {self.destination(m.group(2))}"
            yield _r
        m = re.fullmatch(r"(\w+) (.+)", s)
        if m:
            def _r():
                g = self._verb_glyph(m.group(1), third)
                if g is None or self.v.g.lookup[g].syntax.get("args") not in (["amount", "object"], ["object"]):
                    return None
                if self.v.g.lookup[g].syntax.get("op") in ("transfer",):
                    return None
                return f"{g} {self.np(m.group(2))}"
            yield _r
        m = re.fullmatch(rf"{verb('exile')} (.+)", s)
        if m:
            def _r():
                return f"{self.np(m.group(1))} {G('put', forms={'verb'})} {G('exile', kinds={'zone'})}"
            yield _r
        for word in ("destroy", "sacrifice", "tap", "untap", "counter", "fight", "copy", "assimilate", "behold",
                     "reveal", "look at", "discard"):
            m = re.fullmatch(rf"{verb(word, 'looks at' if word == 'look at' else None)} (.+)", s)
            if m:
                def _r(word=word, m=m):
                    glyph = self.G(word, kinds={"verb"}, forms={"verb"})
                    if word == "discard" and re.fullmatch(r"(a|an|one|\w+) cards?", m.group(1)):
                        raise NoParse("discard n cards")
                    return f"{glyph} {self.np(m.group(1))}"
                yield _r
        m = re.fullmatch(r"gain control of (.+)", s)
        if m:
            def _r():
                return f"{G('you') if not subject else ''} {G('gain control of', forms={'verb'})} {self.np(m.group(1))}".strip()
            yield _r
        m = re.fullmatch(rf"{verb('add')} (.+)", s)
        if m:
            def _r():
                return self.add_mana(m.group(1))
            yield _r
        m = re.fullmatch(r"search (your|their) library for (.+)", s)
        if m:
            def _r():
                who = G("you") if m.group(1) == "your" else O("that")
                return f"{G('search', forms={'verb'})}{G('library')}{who} {self.np(m.group(2))}"
            yield _r
        m = re.fullmatch(rf"{verb('pay')} ({MANA})", s)
        if m:
            def _r():
                return f"{G('pay', forms={'verb'})}{m.group(1)}"
            yield _r
        m = re.fullmatch(rf"{verb('pay')} (\w+) life", s)
        if m and num(m.group(1)):
            def _r():
                return f"{G('pay', forms={'verb'})}{G('life')}{num(m.group(1))}"
            yield _r
        # restrictions
        m = re.fullmatch(r"can't block", s)
        if m:
            def _r():
                return O("not") + G("block", forms={"verb"})
            yield _r
        m = re.fullmatch(r"can't attack( alone)?", s)
        if m:
            def _r():
                return O("not") + G("attack", forms={"verb"}) + (G("alone") if m.group(1) else "")
            yield _r
        m = re.fullmatch(r"can't be blocked(?: by (.+))?", s)
        if m:
            def _r():
                out = O("not") + G("block", forms={"verb"}) + O("passive")
                return out + (f" {self.np(m.group(1))}" if m.group(1) else "")
            yield _r
        m = re.fullmatch(r"can't be countered", s)
        if m:
            def _r():
                return O("not") + G("counter", kinds={"verb"}, forms={"verb"})
            yield _r
        m = re.fullmatch(rf"{verb('enter')} (tapped|prepared|untapped)", s)
        if m:
            def _r():
                st = {"tapped": G("tap"), "prepared": G("prepared", forms={"ed"}), "untapped": O("not") + G("tap")}
                return G("enter") + st[m.group(1)]
            yield _r
        m = re.fullmatch(rf"{verb('enter')} with (a|an|one|two|three|X|\d+) (?:additional )?(.+?) counters? on (?:it|them|her|him)", s)
        if m:
            def _r():
                n = num(m.group(1))
                return f"{G('enter')}{'' if n == '1' else n}{self.counter(m.group(2))}"
            yield _r
        m = re.fullmatch(rf"{verb('become')} prepared", s)
        if m:
            def _r():
                return G("prepared", forms={"ed"})
            yield _r
        m = re.fullmatch(rf"{verb('become')} a copy of (.+)", s)
        if m:
            def _r():
                return f"{G('copy', forms={'verb'})} {self.np(m.group(1))}"
            yield _r
        m = re.fullmatch(rf"{verb('cost')} ({MANA}) (less|more) to cast", s)
        if m:
            def _r():
                g = G("cost less" if m.group(2) == "less" else "cost more", forms={"verb"})
                return f"{g}{m.group(1)}"
            yield _r

    def _verb_glyph(self, w: str, third: bool) -> str | None:
        return self.v.sym(w, kinds={"verb"}, forms={"s"} if third else {"verb"}) \
            or self.v.sym(w, kinds={"verb"}, forms={"verb", "s"})

    def pt(self, s: str) -> str:
        return s.replace("−", "-")

    def grant(self, s: str) -> str:
        """'flying', 'first strike and deathtouch', 'trample, hexproof, or haste' → ∋K ∧ ∋K2."""
        O, G = self.v.O, self.G
        has = G("gain", forms={"verb"})
        items = split_list(s, conj="and")
        out = []
        for it in items:
            if it.startswith('"') and it.endswith('"'):
                out.append(f"{has} ({self.quoted(it[1:-1])})")
                continue
            k = self.keyword_glyph(it)
            if k is None:
                raise NoParse(f"keyword {it!r}")
            out.append(has + k)
        return f" {O('and')} ".join(out)

    def counter(self, s: str) -> str:
        """'+1/+1' / 'stun' / 'charge' → ⊞+1/+1 / ⊞✲."""
        G = self.G
        s = s.strip()
        if re.fullmatch(PT, s):
            return G("counter") + s
        k = self.v.sym(s, kinds={"counter_kind"})
        if k is None:
            k = self.v.sym(s, kinds={"stat"})
        if k is None:
            raise NoParse(f"counter kind {s!r}")
        return G("counter") + k

    def destination(self, s: str) -> str:
        O, G = self.v.O, self.G
        s = s.strip()
        extra = []
        m = re.fullmatch(r"(.+?) with (a|an|one|two|three|\w+) (?:additional )?(.+?) counters? on (?:it|them|her|him)", s)
        if m:
            n = num(m.group(2))
            extra.append(f"{'' if n == '1' else n}{self.counter(m.group(3))}")
            s = m.group(1)
        m = re.fullmatch(r"(.+?) under (its owner's|your) control", s)
        if m:
            extra.insert(0, G("controller", forms={"noun"}) + (G("own", forms={"verb"}) if "owner" in m.group(2) else G("you")))
            s = m.group(1)
        tapped = ""
        if s.endswith(" tapped"):
            tapped, s = G("tap"), s[:-7]
        table = {
            "onto the battlefield": G("battlefield"), "to the battlefield": G("battlefield"),
            "to its owner's hand": G("hand") + G("own", forms={"verb"}),
            "to their owner's hand": G("hand") + G("own", forms={"verb"}),
            "to your hand": G("hand") + G("you"), "into your hand": G("hand") + G("you"),
            "into their hand": G("hand"), "into its owner's hand": G("hand") + G("own", forms={"verb"}),
            "into your graveyard": G("graveyard") + G("you"), "into their graveyard": G("graveyard"),
            "on top of your library": G("top") + G("library") + G("you"),
            "on the bottom of your library": G("bottom") + G("library") + G("you"),
            "on top of their library": G("top") + G("library"),
            "on top of its owner's library": G("top") + G("library") + G("own", forms={"verb"}),
        }
        if s not in table:
            raise NoParse(f"destination {s!r}")
        return " ".join([table[s] + tapped] + extra)

    def add_mana(self, s: str) -> str:
        O, G = self.v.O, self.G
        add = G("add", forms={"verb"})
        if re.fullmatch(MANA, s):
            return add + s
        m = re.fullmatch(rf"({MANA}) or ({MANA})", s)
        if m:
            return f"{add} {m.group(1)} {O('or')} {m.group(2)}"
        m = re.fullmatch(r"(one|two|three) mana of any color", s)
        if m:
            n = num(m.group(1))
            return add + ("" if n == "1" else n) + G("mana of any color")
        m = re.fullmatch(r"(one|two|three) mana of any one color", s)
        if m:
            n = num(m.group(1))
            return f"{add} {'' if n == '1' else n}{G('mana of any color')}"
        m = re.fullmatch(r"one mana of the chosen color", s)
        if m:
            return add + G("color") + O("that")
        raise NoParse(f"mana {s!r}")

    def create(self, s: str) -> str:
        """'a 1/1 red Officer creature token' / 'two tapped … tokens named Cadet with …' / 'Porthos, a legendary …'."""
        O, G = self.v.O, self.G
        make = G("create", forms={"verb"})
        tok = G("token")
        each = ""
        m = re.fullmatch(r"(.+?) for each (.+)", s)
        if m and not m.group(1).endswith('"'):
            s, each = m.group(1), f" {O('times')} {O('count')}{self.count_phrase(m.group(2))}"
        lead_name = None
        m = re.fullmatch(r"([A-Z][^,]+), (a .+)", s)
        if m and self.v.name(m.group(1)) is not None:              # "Porthos, a legendary 1/1 green Dog …"
            lead_name, s = m.group(1), m.group(2)
        m = re.fullmatch(r"(a|an|one|two|three|four|five|ten|X|\d+) (tapped )?(.+?) tokens?(?: named (.+?))?"
                         r"(?: with (.+))?", s)
        if not m:
            m2 = re.fullmatch(r"a token that's a copy of (.+?)(?:, except it has (.+))?", s)
            if m2:
                out = f"{make} {tok}[{G('copy', forms={'verb'})}{self.np(m2.group(1))}]"
                if m2.group(2):
                    out += " " + self.grant_with(m2.group(2))
                return out + each
            raise NoParse(f"token {s!r}")
        n = num(m.group(1))
        desc = m.group(3).split()
        parts, types = [], []
        for w in desc:
            if w.lower() == "legendary":
                parts.insert(0, G("legendary"))
            elif re.fullmatch(PT, w):
                parts.append(w)
            elif self.color(w):
                parts.append(self.color(w))
            elif self.v.sym(w, kinds={"type"}):
                types.append(self.v.sym(w, kinds={"type"}))
            elif self.v.name(w) is not None:
                parts.append(f"«{self.v.name(w)}»")
            else:
                raise NoParse(f"token word {w!r}")
        body = parts + (["".join(types)] if types else [])
        if len(body) == 1 and body[0].startswith("«"):
            core = f"{tok}{body[0]}"
        else:
            core = f"{tok}[{' '.join(body)}]"
        out = f"{make}{'' if n == '1' else n} {core}"
        name = m.group(4) or lead_name
        if name:
            out += f" «{name}»"
        if m.group(2):
            out += G("tap")
        if m.group(5):
            out += " " + self.grant_with(m.group(5))
        return out + each

    def count_phrase(self, s: str) -> str:
        """'dilemma you've faced this turn' → ⋔● ◷; otherwise a noun phrase."""
        m = re.fullmatch(r"dilemma you've faced this turn", s)
        if m:
            return f"{self.G('face a dilemma', forms={'verb'})}{self.G('you')} {self.G('turn')}"
        return self.np(s)

    def grant_with(self, s: str) -> str:
        """'flying' / 'haste and "quoted ability"' after a token."""
        O, G = self.v.O, self.G
        has = G("gain", forms={"verb"})
        items = split_list(s, conj="and")
        out = []
        for it in items:
            it = it.strip()
            if it.startswith('"') and it.endswith('"'):
                out.append(f"{has} ({self.quoted(it[1:-1])})")
            else:
                k = self.keyword_glyph(it)
                if k is None:
                    raise NoParse(f"keyword {it!r}")
                out.append(has + k)
        return f" {O('and')} ".join(out)

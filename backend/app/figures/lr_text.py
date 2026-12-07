"""Logical-reasoning text items built by code, in the forms of the 2025/2026 BITSAT papers.

Coding-decoding, analogies, series, missing-number tables, syllogisms, blood relations, alphabet tests, dictionary
order, mathematical operations, ranking, directions, clocks and calendars, painted cubes and classification.

Each item is drawn from a library of rules and parameters, so:
- the key is right by construction;
- consecutive papers do not see the same item, because the space of rules x parameters x words is large;
- difficulty is the complexity of the rule. An easy item applies one operation; a hard one composes two (a
  reversal and a shift, two interleaved series, three premises, a coded relation chain).

Where one worked example could also fit a different rule of the library, a second example is added or the item is
drawn again, so exactly one option is defensible. Distractors are the answers of near-miss rules (a shift off by
one, a forgotten reversal, a skipped clue).
"""
from __future__ import annotations

import itertools
import random
from datetime import date, timedelta
from fractions import Fraction
from functools import lru_cache

from .base import FigureItem

ABC = "ABCDEFGHIJKLMNOPQRSTUVWXYZ"


def _L(i: int) -> str:
    return ABC[i % 26]


def _I(c: str) -> int:
    return ABC.index(c)


def _ord(n: int) -> str:
    return f"{n}{'th' if 10 <= n % 100 <= 20 else {1: 'st', 2: 'nd', 3: 'rd'}.get(n % 10, 'th')}"


def _places(k: int) -> str:
    return f"{abs(k)} place{'s' if abs(k) != 1 else ''} {'forward' if k > 0 else 'back'}"


def _finish(rng: random.Random, topic: str, qtype: str, sub: str, stem: str, correct: str, distractors: list[str],
            solution: str) -> FigureItem:
    opts = [correct] + distractors[:3]
    assert len(opts) == 4 and len(set(opts)) == 4, (sub, opts)
    order = list(range(4))
    rng.shuffle(order)
    options = [opts[i] for i in order]
    return FigureItem(topic=topic, qtype=qtype, stem=stem, options=options, answer=order.index(0), solution=solution,
                      subtopic=sub)


def _pick3(rng: random.Random, correct, preferred: list, fallback: list) -> list:
    """Three distinct distractors, all different from the key: near-miss answers first, then the fallback pool."""
    out: list = []
    for pool in (preferred, fallback):
        pool = list(pool)
        if pool is fallback:
            rng.shuffle(pool)
        for c in pool:
            if c != correct and c not in out and c is not None:
                out.append(c)
            if len(out) == 3:
                return out
    return out


WORDS = """ACTION ANSWER BRIDGE BUTTER CAMERA CANDLE CARBON CASTLE CIRCLE CLIMATE COFFEE CORNER COTTON DANGER DESERT
DINNER DOCTOR DRAGON ENERGY ENGINE FAMILY FINGER FLOWER FOREST FREEDOM GARDEN GOLDEN GUITAR HAMMER HARBOUR HEALTH
HUNTER ISLAND JACKET JUNGLE KITCHEN LADDER LEADER LETTER LIQUID MARKET MASTER METHOD MIRROR MOBILE MOTHER NATION
NUMBER OBJECT ORANGE OXYGEN PALACE PARENT PENCIL PEOPLE PLANET POCKET POLICE POWDER PRINCE RABBIT REASON RECORD
RIBBON ROCKET SAFETY SCHOOL SECOND SIGNAL SILVER SPIRIT SPRING STREAM STRING SUMMER SYSTEM TABLET TEMPLE THREAD
TICKET TIMBER TONGUE TRAVEL VALLEY VELVET VESSEL WINDOW WINTER WISDOM WONDER YELLOW BASKET BOTTLE CHERRY DOLLAR
EMPIRE FABRIC GALAXY HELMET INSECT KERNEL LAPTOP MAGNET NECTAR OYSTER PEPPER RESCUE SADDLE TALENT VOYAGE WALNUT
BRAIN CHAIR CLOUD DREAM EARTH FIELD GLASS HEART HOUSE LIGHT MONEY MUSIC NIGHT OCEAN PAPER PLANT RIVER SCALE SHIRT
SMILE SOUND SPACE STONE STORM SUGAR TABLE TIGER TOWER TRAIN WATER WORLD YOUTH BREAD CABLE DANCE EAGLE FRAME GRAPE
HONEY JUICE KNIFE LEMON MANGO NOBLE OPERA PEARL QUEEN ROBOT SALAD THUMB UNCLE VOICE WHEAT BLANKET CAPTAIN CHAPTER
COUNTRY CRYSTAL DIAMOND EXAMPLE FASHION HISTORY JOURNEY LIBRARY MACHINE MORNING PICTURE PROBLEM SCIENCE STUDENT
TEACHER THUNDER VILLAGE WEATHER""".split()

SHORT = """CAT DOG SUN MAP PEN CUP BAT HAT BOX FOX JAR KEY NET OWL PIG RAT SKY TOY VAN WEB ANT BEE COW EGG FAN HEN INK
JAM KIT LID MUD NUT OAK PAN RUG SAW TEA WAX BUS CAR GEM HUT ICE JOB LAP MAT OIL POT RED SEA TIN BOOK COIN DESK FISH
GOLD HILL IRON KING LAMP MILK NEST PARK ROSE SHIP TREE WIND BELL CAKE DRUM FROG GIFT HAND JUMP KITE LEAF MOON""".split()

MALE = "Rohan Arjun Nirmal Vikram Suresh Karan Aditya Manoj Rakesh Deepak Sameer Tarun Gaurav Harish Nikhil Pranav".split()
FEMALE = "Meera Kavya Ananya Pooja Ritu Sneha Divya Neha Shalini Asha Priya Lata Swati Tanvi Rekha Isha".split()


# --------------------------------------------------------------------------- letter codes (rule library)
def _perm(name: str, w: str) -> str:
    n = len(w)
    if name == "id":
        return w
    if name == "rev":
        return w[::-1]
    if name == "halves":  # reverse each half; the middle letter of an odd word stays
        h = n // 2
        return w[:h][::-1] + (w[h] if n % 2 else "") + w[n - h:][::-1]
    if name == "pairs":  # interchange adjacent letters; the last letter of an odd word stays
        out = list(w)
        for i in range(0, n - 1, 2):
            out[i], out[i + 1] = out[i + 1], out[i]
        return "".join(out)
    raise ValueError(name)


_PERM_DESC = {"id": "", "rev": "write the word in reverse order", "halves": "reverse each half of the word",
              "pairs": "interchange each pair of adjacent letters"}
_PERM_COST = {"id": 0, "rev": 1, "halves": 2, "pairs": 2}


def _map(m: tuple, w: str) -> str:
    kind = m[0]
    out = []
    for i, c in enumerate(w):
        x = _I(c)
        if kind == "shift":
            y = x + m[1]
        elif kind == "opp":
            y = 25 - x + m[1]
        elif kind == "alt":
            y = x + (m[1] if i % 2 == 0 else m[2])
        else:  # pos: the i-th letter moves a + d*i places
            y = x + m[1] + m[2] * i
        out.append(_L(y))
    return "".join(out)


def _map_desc(m: tuple) -> str:
    kind = m[0]
    if kind == "shift":
        return f"move each letter {_places(m[1])}" if m[1] else ""
    if kind == "opp":
        base = "replace each letter by its opposite letter (A-Z, B-Y, C-X, ...)"
        return base + (f" and then move it {_places(m[1])}" if m[1] else "")
    if kind == "alt":
        return (f"move the 1st, 3rd, 5th, ... letters {_places(m[1])} and the 2nd, 4th, ... letters {_places(m[2])}")
    steps = ", ".join(f"{m[1] + m[2] * i:+d}" for i in range(4))
    return f"move the letters by {steps}, ... places in turn"


def _map_cost(m: tuple) -> int:
    kind = m[0]
    if kind == "shift":
        return 0 if abs(m[1]) <= 3 else 1
    if kind == "opp":
        return 1 if m[1] == 0 else 2
    if kind == "alt":
        return 2
    return 2 if abs(m[2]) == 1 else 3


@lru_cache(maxsize=1)
def _maps() -> list[tuple]:
    out = [("shift", k) for k in range(-6, 7)]
    out += [("opp", k) for k in range(-3, 4)]
    out += [("alt", a, b) for a in range(-3, 4) for b in range(-3, 4) if a != b]
    out += [("pos", a, d) for a in range(-3, 4) for d in (-2, -1, 1, 2)]
    return out


@lru_cache(maxsize=1)
def _code_rules() -> list[tuple[str, tuple]]:
    return [(p, m) for p in _PERM_DESC for m in _maps() if not (p == "id" and m == ("shift", 0))]


def _apply(rule: tuple[str, tuple], w: str) -> str:
    return _map(rule[1], _perm(rule[0], w))


def _rule_cost(rule) -> int:
    return _PERM_COST[rule[0]] + _map_cost(rule[1])


def _bucket(cost: int) -> str:
    return "easy" if cost <= 1 else "medium" if cost == 2 else "hard"


def _rule_text(rule, w: str) -> str:
    p, m = rule
    parts = [d for d in (_PERM_DESC[p], _map_desc(m)) if d]
    mid = _perm(p, w)
    if p != "id" and _map_desc(m):
        return f"{' and then '.join(parts).capitalize()}: {w} → {mid} → {_apply(rule, w)}."
    return f"{parts[0].capitalize()}: {w} → {_apply(rule, w)}."


def letter_coding(rng: random.Random, difficulty: str) -> FigureItem:
    rules = [r for r in _code_rules() if _bucket(_rule_cost(r)) == difficulty
             and not (r[1][0] == "shift" and abs(r[1][1]) > 4)]
    for _ in range(400):
        rule = rng.choice(rules)
        n = rng.choice([5, 6, 6, 7]) if rule[0] != "halves" else rng.choice([6, 6, 7])
        words = [w for w in WORDS if len(w) == n]
        w1, target = rng.sample(words, 2)
        ans = _apply(rule, target)
        examples = [w1]
        cons = [r for r in _code_rules() if _apply(r, w1) == _apply(rule, w1)]
        if len({_apply(r, target) for r in cons}) > 1:
            w2 = rng.choice([w for w in words if w not in (w1, target)])
            cons = [r for r in cons if _apply(r, w2) == _apply(rule, w2)]
            if len({_apply(r, target) for r in cons}) > 1:
                continue
            examples.append(w2)
        near = []
        p, m = rule
        for mm in _maps():
            if mm[0] == m[0] and mm != m and sum(abs(a - b) for a, b in zip(mm[1:], m[1:])) == 1 \
                    and not (p == "id" and mm == ("shift", 0)):
                near.append(_apply((p, mm), target))
        for pp in _PERM_DESC:
            if pp != p and not (pp == "id" and m == ("shift", 0)):
                near.append(_apply((pp, m), target))
        rng.shuffle(near)
        one_off = []
        for _ in range(6):
            i = rng.randrange(n)
            one_off.append(ans[:i] + _L(_I(ans[i]) + rng.choice([-1, 1])) + ans[i + 1:])
        dis = _pick3(rng, ans, near[:2] + one_off[:1], near + one_off)
        if len(dis) < 3:
            continue
        codes = [_apply(rule, w) for w in examples]
        if len(examples) == 2:
            stem = (f"In a certain code language, {examples[0]} is written as {codes[0]} and {examples[1]} is written "
                    f"as {codes[1]}. How is {target} written in that code language?")
        else:
            stem = rng.choice([
                f"In a certain code language, {w1} is written as {codes[0]}. How is {target} written in that code "
                "language?",
                f"If {w1} is coded as {codes[0]}, then how will {target} be coded in the same code?",
                f"{w1} : {codes[0]} :: {target} : ?",
            ])
        sol = _rule_text(rule, w1) + f" Similarly, {target} → {ans}."
        return _finish(rng, "Coding-decoding", "coding_decoding", f"letter_coding:{p}+{m[0]}", stem, ans, dis, sol)
    raise RuntimeError("letter_coding: no item")


# --------------------------------------------------------------------------- number codes
def _pos(c):
    return _I(c) + 1


_NUM_RULES = {  # name: (function, description, cost)
    "pos": (lambda w: "".join(str(_pos(c)) for c in w), "each letter is written as its position in the alphabet "
            "(A = 1, B = 2, ..., Z = 26)", 0),
    "pos_rev_order": (lambda w: "".join(str(_pos(c)) for c in reversed(w)), "the alphabet positions of the letters "
                      "are written in reverse order", 1),
    "opp_pos": (lambda w: "".join(str(27 - _pos(c)) for c in w), "each letter is written as its position counted "
                "from Z (Z = 1, Y = 2, ..., A = 26)", 1),
    "pos_plus1": (lambda w: "".join(str(_pos(c) + 1) for c in w), "each letter is written as its alphabet position "
                  "plus 1", 1),
    "pos_sq": (lambda w: "".join(str(_pos(c) ** 2) for c in w), "each letter is written as the square of its "
               "alphabet position", 2),
    "sum": (lambda w: str(sum(map(_pos, w))), "the code is the sum of the alphabet positions of the letters", 1),
    "sum_len": (lambda w: str(sum(map(_pos, w)) + len(w)), "the code is the sum of the alphabet positions plus the "
                "number of letters", 2),
    "sum_x2": (lambda w: str(2 * sum(map(_pos, w))), "the code is twice the sum of the alphabet positions", 2),
    "opp_sum": (lambda w: str(sum(27 - _pos(c) for c in w)), "the code is the sum of the positions counted from Z "
                "(Z = 1, ..., A = 26)", 2),
    "sum_sq_len": (lambda w: str(sum(map(_pos, w)) * len(w)), "the code is the sum of the alphabet positions "
                   "multiplied by the number of letters", 3),
}
_SUM_RULES = {"sum", "sum_len", "sum_x2", "opp_sum", "sum_sq_len"}


def number_coding(rng: random.Random, difficulty: str) -> FigureItem:
    want = {"easy": (0, 1), "medium": (1, 2), "hard": (2, 3)}[difficulty]
    names = [n for n, (_, _, c) in _NUM_RULES.items() if want[0] <= c <= want[1]]
    for _ in range(300):
        name = rng.choice(names)
        fn, desc, _ = _NUM_RULES[name]
        pool = [w for w in SHORT if len(w) == 3] if name not in _SUM_RULES else SHORT
        if name not in _SUM_RULES and rng.random() < 0.5:
            pool = ["".join(rng.sample(ABC, 3)) for _ in range(30)]  # letter groups like AKP
        w1, w2, target = rng.sample(pool, 3)
        ans = fn(target)
        examples = [w1]
        cons = [n for n, (f, _, _) in _NUM_RULES.items() if f(w1) == fn(w1)]
        if len({_NUM_RULES[n][0](target) for n in cons}) > 1 or name in _SUM_RULES:
            examples.append(w2)
            cons = [n for n in cons if _NUM_RULES[n][0](w2) == fn(w2)]
            if len({_NUM_RULES[n][0](target) for n in cons}) > 1:
                continue
        near = [f(target) for n, (f, _, _) in _NUM_RULES.items() if n != name and (n in _SUM_RULES) == (name in _SUM_RULES)]
        digits = []
        for _ in range(6):
            i = rng.randrange(len(ans))
            digits.append(ans[:i] + str((int(ans[i]) + rng.choice([1, 9])) % 10) + ans[i + 1:])
        if name in _SUM_RULES:
            digits = [str(int(ans) + d) for d in (1, -1, 2, -2, 3)]
        dis = _pick3(rng, ans, near[:2] + digits[:1], near + digits)
        dis = [d for d in dis if not d.startswith("0")]
        if len(dis) < 3:
            continue
        codes = [fn(w) for w in examples]
        if len(examples) == 2:
            stem = rng.choice([
                f"If {examples[0]} is coded as {codes[0]} and {examples[1]} as {codes[1]}, then how is {target} coded?",
                f"In a certain code, {examples[0]} = {codes[0]} and {examples[1]} = {codes[1]}. What is the code for "
                f"{target}?",
            ])
        else:
            stem = rng.choice([f"{w1} : {codes[0]} :: {target} : ?",
                               f"If {w1} is written as {codes[0]} in a certain code, how is {target} written in that "
                               "code?"])
        sol = f"Here {desc}: {w1} → {codes[0]}. So {target} → {ans}."
        return _finish(rng, "Coding-decoding", "coding_decoding", f"number_coding:{name}", stem, ans, dis, sol)
    raise RuntimeError("number_coding: no item")


def substitution_code(rng: random.Random, difficulty: str) -> FigureItem:
    """SISTER 535301, UNCLE 84670 ...: letters map to digits; on medium/hard the codes are written in reverse."""
    reverse = difficulty != "easy"
    pool = [w for w in WORDS + SHORT if 3 <= len(w) <= 6]
    for _ in range(3000):
        target = rng.choice([w for w in pool if 4 <= len(w) <= 6])
        k = 2 if difficulty == "easy" else 3
        exs = rng.sample([w for w in pool if w != target and set(w) & set(target)], k)
        letters = sorted(set("".join(exs)))
        if not set(target) <= set(letters) or len(letters) > 10:
            continue
        if difficulty == "hard" and any(set(target) <= set(e) for e in exs):
            continue
        digits = rng.sample("0123456789", len(letters))
        code = dict(zip(letters, digits))
        enc = lambda w: "".join(code[c] for c in w)[::-1] if reverse else "".join(code[c] for c in w)
        codes = [enc(w) for w in exs]
        ans = enc(target)
        forward = None
        if reverse:  # reading the codes forwards must contradict itself, so the reversal can be detected
            fwd: dict[str, str] = {}
            ok = True
            for w, c in zip(exs, codes):
                for a, b in zip(w, c):
                    if fwd.setdefault(a, b) != b:
                        ok = False
            if ok and len(set(fwd.values())) == len(fwd):
                continue
            forward = "".join(code[c] for c in target)
        swaps = []
        for i in range(len(ans) - 1):
            if ans[i] != ans[i + 1]:
                swaps.append(ans[:i] + ans[i + 1] + ans[i] + ans[i + 2:])
        other = [ans[:i] + d + ans[i + 1:] for i in range(len(ans)) for d in digits if d != ans[i]]
        rng.shuffle(swaps)
        rng.shuffle(other)
        dis = _pick3(rng, ans, ([forward] if forward else []) + swaps[:1] + other[:1], swaps + other)
        if len(dis) < 3:
            continue
        given = ", ".join(f"{w} is written as {c}" for w, c in zip(exs[:-1], codes[:-1])) + \
            f" and {exs[-1]} as {codes[-1]}"
        stem = f"In a certain code, {given}. How is {target} written in that code?"
        sol = ("Comparing the words letter by letter, " + ("each word's code is written in reverse order; " if reverse
               else "") + ", ".join(f"{c} = {code[c]}" for c in dict.fromkeys(target)) + f". So {target} → {ans}.")
        return _finish(rng, "Coding-decoding", "coding_decoding",
                       f"substitution_code:{'reversed' if reverse else 'direct'}", stem, ans, dis, sol)
    raise RuntimeError("substitution_code: no item")


# --------------------------------------------------------------------------- analogies
_PERM6 = {
    "rev": lambda w: w[::-1],
    "halves": lambda w: w[:3][::-1] + w[3:][::-1],
    "swap_halves": lambda w: w[3:] + w[:3],
    "pairs": lambda w: w[1] + w[0] + w[3] + w[2] + w[5] + w[4],
    "rot2": lambda w: w[2:] + w[:2],
    "ends": lambda w: w[5] + w[1:5] + w[0],
    "mid_rev": lambda w: w[0] + w[4] + w[3] + w[2] + w[1] + w[5],
}

_NUM_FN = {
    "n^2+n": lambda n: n * n + n, "n^2-n": lambda n: n * n - n, "n^3+1": lambda n: n ** 3 + 1,
    "n^3-1": lambda n: n ** 3 - 1, "n^2+1": lambda n: n * n + 1, "n^2-1": lambda n: n * n - 1,
    "2n^2": lambda n: 2 * n * n, "n^3-n": lambda n: n ** 3 - n, "(n+1)^2": lambda n: (n + 1) ** 2,
    "n^3+n": lambda n: n ** 3 + n, "n^2+2n": lambda n: n * n + 2 * n, "3n+1": lambda n: 3 * n + 1,
    "n^3": lambda n: n ** 3, "n^2": lambda n: n * n, "2n+3": lambda n: 2 * n + 3, "(n-1)^2": lambda n: (n - 1) ** 2,
}
_NUM_FN_TEXT = {"n^2+n": "$n^2 + n$", "n^2-n": "$n^2 - n$", "n^3+1": "$n^3 + 1$", "n^3-1": "$n^3 - 1$",
                "n^2+1": "$n^2 + 1$", "n^2-1": "$n^2 - 1$", "2n^2": "$2n^2$", "n^3-n": "$n^3 - n$",
                "(n+1)^2": "$(n+1)^2$", "n^3+n": "$n^3 + n$", "n^2+2n": "$n^2 + 2n$", "3n+1": "$3n + 1$",
                "n^3": "$n^3$", "n^2": "$n^2$", "2n+3": "$2n + 3$", "(n-1)^2": "$(n-1)^2$"}
_NUM_FN_COST = {"n^2": 0, "n^3": 0, "2n+3": 0, "3n+1": 0, "n^2+1": 1, "n^2-1": 1, "(n+1)^2": 1, "(n-1)^2": 1,
                "2n^2": 1, "n^2+n": 2, "n^2-n": 2, "n^3+1": 2, "n^3-1": 2, "n^2+2n": 2, "n^3-n": 3, "n^3+n": 3}


def analogy(rng: random.Random, difficulty: str) -> FigureItem:
    forms = {"easy": ["cluster", "number", "letters_num"], "medium": ["perm", "cluster", "number", "letters_num"],
             "hard": ["perm_shift", "cluster", "number"]}[difficulty]
    form = rng.choice(forms)
    for _ in range(400):
        if form in ("perm", "perm_shift"):
            name = rng.choice(list(_PERM6))
            words = [w for w in WORDS if len(w) == 6]
            w1, w2 = rng.sample(words, 2)
            shift = rng.choice([-2, -1, 1, 2]) if form == "perm_shift" else 0
            f = lambda w, nm=name: _map(("shift", shift), _PERM6[nm](w))
            ans = f(w2)
            cons = {(n, s) for n in _PERM6 for s in (0, -2, -1, 1, 2) if _map(("shift", s), _PERM6[n](w1)) == f(w1)}
            if len({_map(("shift", s), _PERM6[n](w2)) for n, s in cons}) > 1:
                continue
            near = [_map(("shift", shift), _PERM6[n](w2)) for n in _PERM6 if n != name]
            rng.shuffle(near)
            if shift:
                near = [_map(("shift", -shift), _PERM6[name](w2)), _PERM6[name](w2)] + near
            dis = _pick3(rng, ans, near, near)
            if len(dis) < 3:
                continue
            stem = f"{w1} : {f(w1)} :: {w2} : ?"
            how = {"rev": "the word is written in reverse order", "halves": "each half of the word is reversed",
                   "swap_halves": "the two halves of the word are interchanged",
                   "pairs": "each pair of adjacent letters is interchanged",
                   "rot2": "the first two letters are moved to the end", "ends": "the first and last letters are "
                   "interchanged", "mid_rev": "the middle four letters are reversed"}[name]
            sol = f"In {w1} → {f(w1)}, {how}" + (f" and each letter is then moved {_places(shift)}" if shift else "") + \
                  f". Applying the same to {w2} gives {ans}."
            return _finish(rng, "Analogy", "analogy", f"analogy:{form}:{name}", stem, ans, dis, sol)
        if form == "cluster":
            gaps = [rng.randint(1, 4) for _ in range(3)]
            if difficulty == "easy":
                gaps = [gaps[0]] * 3
            m = rng.choice([mm for mm in _maps() if _bucket(_map_cost(mm)) == difficulty and mm != ("shift", 0)]
                           if difficulty != "easy" else [("shift", k) for k in (-3, -2, -1, 1, 2, 3)] + [("opp", 0)])

            def cluster(s):
                out, x = [s], s
                for g in gaps:
                    x += g
                    out.append(x)
                return "".join(_L(v) for v in out)
            s1, s2 = rng.sample(range(0, 26 - sum(gaps)), 2)
            a, c = cluster(s1), cluster(s2)
            b, ans = _map(m, a), _map(m, c)
            cons = [mm for mm in _maps() if _map(mm, a) == b]
            if len({_map(mm, c) for mm in cons}) > 1:
                continue
            near = [_map(mm, c) for mm in _maps() if mm[0] == m[0] and mm != m
                    and sum(abs(x - y) for x, y in zip(mm[1:], m[1:])) == 1]
            near.append(_map(m, c[::-1]))
            rng.shuffle(near)
            one = [ans[:i] + _L(_I(ans[i]) + 1) + ans[i + 1:] for i in range(4)]
            dis = _pick3(rng, ans, near[:2] + one[:1], near + one)
            if len(dis) < 3:
                continue
            stem = f"{a} : {b} :: {c} : ?"
            sol = f"{a} → {b}: {_map_desc(m) or 'same letters'}. So {c} → {ans}."
            return _finish(rng, "Analogy", "analogy", f"analogy:cluster:{m[0]}", stem, ans, dis, sol)
        if form == "letters_num":
            names = [n for n in _NUM_RULES if n not in _SUM_RULES and _NUM_RULES[n][2] <= (1 if difficulty == "easy" else 2)]
            name = rng.choice(names)
            fn, desc, _ = _NUM_RULES[name]
            g1, g2 = ("".join(rng.sample(ABC, 3)) for _ in range(2))
            cons = [n for n, (f, _, _) in _NUM_RULES.items() if f(g1) == fn(g1)]
            if len({_NUM_RULES[n][0](g2) for n in cons}) > 1:
                continue
            ans = fn(g2)
            near = [f(g2) for n, (f, _, _) in _NUM_RULES.items() if n != name and n not in _SUM_RULES]
            dis = _pick3(rng, ans, near, [ans[::-1], ans[1:] + ans[0]])
            if len(dis) < 3:
                continue
            stem = f"{g1} : {fn(g1)} :: {g2} : ?"
            sol = f"Here {desc}: {g1} → {fn(g1)}. So {g2} → {ans}."
            return _finish(rng, "Analogy", "analogy", f"analogy:letters_num:{name}", stem, ans, dis, sol)
        # number analogy
        want = {"easy": (0, 1), "medium": (1, 2), "hard": (2, 3)}[difficulty]
        name = rng.choice([n for n, c in _NUM_FN_COST.items() if want[0] <= c <= want[1]])
        fn = _NUM_FN[name]
        a, c = rng.sample(range(2, 13 if "3" not in name else 10), 2)
        cons = [n for n, f in _NUM_FN.items() if f(a) == fn(a)]
        two = False
        if len({_NUM_FN[n](c) for n in cons}) > 1:
            b2 = rng.choice([x for x in range(2, 10) if x not in (a, c)])
            cons = [n for n in cons if _NUM_FN[n](b2) == fn(b2)]
            if len({_NUM_FN[n](c) for n in cons}) > 1:
                continue
            two = b2
        ans = str(fn(c))
        near = [str(f(c)) for n, f in _NUM_FN.items() if n != name and f(c) > 0]
        near.sort(key=lambda v: abs(int(v) - int(ans)))
        dis = _pick3(rng, ans, near[:3], [str(int(ans) + d) for d in (1, -1, 2, -2, 10)])
        if len(dis) < 3:
            continue
        stem = (f"{a} : {fn(a)} :: {two} : {fn(two)} :: {c} : ?" if two else
                rng.choice([f"{a} : {fn(a)} :: {c} : ?", f"{a} is related to {fn(a)} in the same way as {c} is "
                            "related to ?"]))
        sol = f"Each number n is paired with {_NUM_FN_TEXT[name]}: {a} → {fn(a)}. So {c} → {ans}."
        return _finish(rng, "Analogy", "analogy", f"analogy:number:{name}", stem, ans, dis, sol)
    raise RuntimeError("analogy: no item")


# --------------------------------------------------------------------------- number series
_PRIMES = [2, 3, 5, 7, 11, 13, 17, 19, 23, 29, 31, 37, 41, 43]


def _series_family(rng: random.Random, difficulty: str) -> tuple[list[int], str, str]:
    """(7 terms, family name, description of the rule)."""
    fams = {
        "easy": ["add_inc", "mul_add", "sq_plus"],
        "medium": ["mul3_add", "cube_plus", "alt_ops", "diff_gp", "prime_sq", "add_inc2"],
        "hard": ["interleave", "mul_inc", "diff_sq", "diff_primes", "fib_c", "alt_ops_inc"],
    }[difficulty]
    fam = rng.choice(fams)
    t: list[int] = []
    if fam == "add_inc":
        a, d, e = rng.randint(2, 20), rng.randint(1, 6), rng.randint(1, 4)
        t = [a]
        for i in range(6):
            t.append(t[-1] + d + e * i)
        return t, fam, f"the differences increase by {e}: +{d}, +{d + e}, +{d + 2 * e}, ..."
    if fam == "add_inc2":
        a, d = rng.randint(1, 15), rng.randint(1, 4)
        t = [a]
        for i in range(6):
            t.append(t[-1] + (i + 1) * (i + 2) // 2 * d)
        return t, fam, f"the differences are {d} × (1, 3, 6, 10, ...), the triangular numbers"
    if fam == "mul_add":
        a, c = rng.randint(1, 6), rng.choice([-1, 1, 2, 3])
        t = [a]
        for _ in range(6):
            t.append(t[-1] * 2 + c)
        return t, fam, f"each term is ×2 {'+' if c > 0 else '−'} {abs(c)}"
    if fam == "sq_plus":
        n0, c = rng.randint(2, 6), rng.choice([-1, 1, 2, -2, 3])
        t = [(n0 + i) ** 2 + c for i in range(7)]
        return t, fam, f"the terms are $n^2 {'+' if c > 0 else '-'} {abs(c)}$ for n = {n0}, {n0 + 1}, ..."
    if fam == "mul3_add":
        a, c = rng.randint(1, 4), rng.choice([-2, -1, 1, 2])
        t = [a]
        for _ in range(6):
            t.append(t[-1] * 3 + c)
        return t, fam, f"each term is ×3 {'+' if c > 0 else '−'} {abs(c)}"
    if fam == "cube_plus":
        n0, kind = rng.randint(1, 4), rng.choice(["+n", "-n", "+1", "-1"])
        f = {"+n": lambda n: n ** 3 + n, "-n": lambda n: n ** 3 - n, "+1": lambda n: n ** 3 + 1,
             "-1": lambda n: n ** 3 - 1}[kind]
        t = [f(n0 + i) for i in range(7)]
        return t, fam, f"the terms are $n^3 {kind[0]} {kind[1]}$ for n = {n0}, {n0 + 1}, ..."
    if fam in ("alt_ops", "alt_ops_inc"):
        a, m, c = rng.randint(2, 9), rng.choice([2, 3]), rng.randint(1, 9)
        t = [a]
        for i in range(6):
            inc = (i // 2) if fam == "alt_ops_inc" else 0
            t.append(t[-1] * m if i % 2 == 0 else t[-1] + c + inc)
        desc = f"the operations alternate: ×{m}, +{c}" + (", with the added number growing by 1 each time"
                                                        if fam == "alt_ops_inc" else "")
        return t, fam, desc
    if fam == "diff_gp":
        a, d, r = rng.randint(1, 20), rng.randint(1, 4), rng.choice([2, 3])
        t = [a]
        for i in range(6):
            t.append(t[-1] + d * r ** i)
        return t, fam, f"the differences {d}, {d * r}, {d * r * r}, ... are multiplied by {r} each time"
    if fam == "prime_sq":
        i0, c = rng.randint(0, 3), rng.choice([0, 1, -1, 2])
        t = [_PRIMES[i0 + i] ** 2 + c for i in range(7)]
        return t, fam, "the terms are squares of consecutive prime numbers" + (f" {'+' if c > 0 else '−'} {abs(c)}" if c else "")
    if fam == "interleave":
        a, d, b, r = rng.randint(1, 20), rng.randint(2, 7), rng.randint(1, 5), rng.choice([2, 3])
        s1 = [a + d * i for i in range(4)]
        s2 = [b * r ** i for i in range(4)]
        t = [s1[0], s2[0], s1[1], s2[1], s1[2], s2[2], s1[3]]
        return t, fam, f"two series alternate: {s1[0]}, {s1[1]}, {s1[2]}, ... (+{d}) and {s2[0]}, {s2[1]}, {s2[2]}, ... (×{r})"
    if fam == "mul_inc":
        a = rng.randint(1, 5)
        add = rng.choice([True, False])
        t = [a]
        for k in range(1, 7):
            t.append(t[-1] * k + (k if add else -k))
        return t, fam, f"the k-th step is ×k {'+' if add else '−'} k: ×1{'+' if add else '−'}1, ×2{'+' if add else '−'}2, ×3{'+' if add else '−'}3, ..."
    if fam == "diff_sq":
        a, cube = rng.randint(1, 20), rng.random() < 0.35
        k0 = rng.randint(1, 3)
        t = [a]
        for i in range(6):
            t.append(t[-1] + (k0 + i) ** (3 if cube else 2))
        return t, fam, f"the differences are consecutive {'cubes' if cube else 'squares'} starting at {k0}"
    if fam == "diff_primes":
        a, i0 = rng.randint(1, 30), rng.randint(0, 3)
        t = [a]
        for i in range(6):
            t.append(t[-1] + _PRIMES[i0 + i])
        return t, fam, "the differences are consecutive prime numbers"
    # fib_c
    a, b, c = rng.randint(1, 5), rng.randint(2, 7), rng.choice([0, 1, -1, 2])
    t = [a, b]
    for _ in range(5):
        t.append(t[-1] + t[-2] + c)
    return t, fam, "each term is the sum of the previous two" + (f" {'+' if c > 0 else '−'} {abs(c)}" if c else "")


def number_series(rng: random.Random, difficulty: str) -> FigureItem:
    for _ in range(200):
        t, fam, desc = _series_family(rng, difficulty)
        if len(set(t)) < 7 or max(t) > 9999 or min(t) < 0:
            continue
        form = rng.choice({"easy": ["next", "next", "missing"], "medium": ["next", "missing", "wrong"],
                           "hard": ["next", "missing", "wrong"]}[difficulty])
        if form == "wrong":
            shown = t[:7]
            i = rng.randint(2, 5)
            bad = shown[i] + rng.choice([-2, -1, 1, 2, 3, -3])
            if bad in shown or bad <= 0:
                continue
            shown = shown[:i] + [bad] + shown[i + 1:]
            others = [x for j, x in enumerate(shown) if j not in (0, i)]
            rng.shuffle(others)
            ans = str(bad)
            dis = [str(x) for x in others[:3]]
            stem = rng.choice(["Find the wrong number in the series: ", "Which number is wrong in the following series? "]) + \
                ", ".join(map(str, shown))
            sol = f"Here {desc}: {', '.join(map(str, t))}. So {bad} should be {t[i]}."
            return _finish(rng, "Series", "number_series", f"number_series:wrong:{fam}", stem, ans, dis, sol)
        if form == "missing":
            i = rng.randint(2, 4)
            shown = [str(x) if j != i else "?" for j, x in enumerate(t[:6])]
            correct = t[i]
        else:
            shown = list(map(str, t[:6]))
            correct = t[6]
        prev = t[5] if form == "next" else t[i - 1]
        before = t[4] if form == "next" else t[i - 2]
        naive = prev + (prev - before)
        cands = [naive, correct + 1, correct - 1, correct + 2, correct - 2, correct + (prev - before) // 2,
                 correct + 10, correct - 10]
        cands = [str(c) for c in cands if c > 0]
        dis = _pick3(rng, str(correct), cands[:1], cands[1:])
        if len(dis) < 3:
            continue
        lead = "Find the missing number in the series: " if form == "missing" else rng.choice([
            "Find the next number in the series: ", "What comes next in the series? ",
            "Choose the number that will come next: "])
        stem = lead + ", ".join(shown) + (", ?" if form == "next" else "")
        sol = f"Here {desc}: {', '.join(map(str, t[:7]))}. The {'missing' if form == 'missing' else 'next'} term is {correct}."
        return _finish(rng, "Series", "number_series", f"number_series:{form}:{fam}", stem, str(correct), dis, sol)
    raise RuntimeError("number_series: no item")


# --------------------------------------------------------------------------- letter series
def _periodic(s: str, p: int) -> bool:
    return all(s[i] == s[i % p] for i in range(len(s)))


def _gap_pattern_fits(s: str) -> bool:
    """True if s is a repeated block (any period up to 8), a block alternating with its mirror, or a block that
    rotates by one letter each repetition."""
    n = len(s)
    for p in range(1, 9):
        if p <= n // 2 and _periodic(s, p):
            return True
        if 2 * p <= n and all(s[i] == (s[i % (2 * p)] if (i // p) % 2 == 0 else s[(p - 1 - i % p)]) for i in range(n)) \
                and n >= 3 * p:
            return True
        blocks = [s[i:i + p] for i in range(0, n - p + 1, p)]
        if len(blocks) >= 3 and p >= 2 and all(blocks[i + 1] == blocks[i][1:] + blocks[i][0] for i in range(len(blocks) - 1)):
            return True
    return False


def letter_series(rng: random.Random, difficulty: str) -> FigureItem:
    form = rng.choice(["group", "gap"] if difficulty != "easy" else ["group", "group", "gap"])
    for _ in range(300):
        if form == "group":
            m = rng.choice([2, 3]) if difficulty != "easy" else 2
            starts = [rng.randrange(26) for _ in range(m)]
            steps = [rng.choice([-5, -4, -3, -2, -1, 1, 2, 3, 4, 5]) for _ in range(m)]
            incs = [0] * m
            opp_pos = difficulty == "medium" and m == 2 and rng.random() < 0.4
            if difficulty == "hard":
                incs[rng.randrange(m)] = rng.choice([1, 2])

            def group(t):
                out = []
                for j in range(m):
                    v = starts[j] + steps[j] * t + incs[j] * t * (t - 1) // 2
                    out.append(_L(v))
                if opp_pos:
                    out[1] = _L(25 - _I(out[0]))
                return "".join(out)
            gs = [group(t) for t in range(5)]
            ans = gs[4]
            if len(set(gs)) < 5:
                continue
            dis = []
            for j in range(m):
                for d in (1, -1):
                    dis.append(ans[:j] + _L(_I(ans[j]) + d) + ans[j + 1:])
            dis.append(ans[::-1])
            rng.shuffle(dis)
            dis = _pick3(rng, ans, [ans[::-1]] if m > 1 else [], dis)
            if len(dis) < 3:
                continue
            stem = rng.choice(["Find the next term in the series: ", "Which group of letters comes next? ",
                               "Choose the term that will continue the series: "]) + ", ".join(gs[:4]) + ", ?"
            desc = "; ".join(f"letter {j + 1} moves {steps[j]:+d}" + (f" with the step growing by {incs[j]}" if incs[j] else "")
                             for j in range(m) if not (opp_pos and j == 1))
            if opp_pos:
                desc += "; the second letter is the opposite of the first (A-Z, B-Y, ...)"
            sol = f"In the groups {', '.join(gs)}: {desc}. The next group is {ans}."
            return _finish(rng, "Series", "letter_series", f"letter_series:group{m}{'+inc' if any(incs) else ''}",
                           stem, ans, dis, sol)
        # gap series: a repeated block with letters missing; the answer is the string of missing letters
        alpha = rng.sample("abcdefghmnoprst", rng.choice([2, 3]))
        L = rng.randint(3, 5)
        block = [rng.choice(alpha) for _ in range(L)]
        if len(set(block)) < 2:
            continue
        kind = "fixed" if difficulty == "easy" else rng.choice(["fixed", "mirror", "rotate"] if difficulty == "hard" else
                                                                ["fixed", "fixed", "mirror"])
        reps = rng.randint(4, 5) if L <= 4 else 4
        seq = []
        b = list(block)
        for r in range(reps):
            if kind == "fixed":
                seq += block
            elif kind == "mirror":
                seq += block if r % 2 == 0 else block[::-1]
            else:
                seq += b
                b = b[1:] + b[:1]
        s = "".join(seq)
        if kind == "mirror" and block == block[::-1]:
            continue
        nblank = rng.randint(4, 5)
        idx = sorted(rng.sample(range(1, len(s)), nblank))
        ans = "".join(s[i] for i in idx)
        shown = "".join("_" if i in idx else ch for i, ch in enumerate(s))
        cands = set()
        for _ in range(60):
            c = list(ans)
            j = rng.randrange(nblank)
            c[j] = rng.choice([x for x in alpha if x != c[j]])
            if rng.random() < 0.5:
                k = rng.randrange(nblank)
                c[k] = rng.choice(alpha)
            cands.add("".join(c))
        good = []
        for c in cands:
            filled = list(s)
            for j, i in enumerate(idx):
                filled[i] = c[j]
            if c != ans and not _gap_pattern_fits("".join(filled)):
                good.append(c)
        if len(good) < 3:
            continue
        rng.shuffle(good)
        spaced = " ".join(shown[i:i + L] for i in range(0, len(shown), L)) if rng.random() < 0.5 else shown
        stem = ("Which one set of letters when sequentially placed at the gaps in the given letter series shall "
                f"complete it?\n\n{spaced}")
        how = {"fixed": f"the block '{''.join(block)}' repeats",
               "mirror": f"the block '{''.join(block)}' alternates with its mirror '{''.join(block[::-1])}'",
               "rotate": f"the block '{''.join(block)}' shifts its first letter to the end each time"}[kind]
        sol = f"The series is {s}: {how}. The missing letters are {ans}."
        return _finish(rng, "Series", "letter_series", f"letter_series:gap-{kind}", stem, ans, good[:3], sol)
    raise RuntimeError("letter_series: no item")


def alnum_series(rng: random.Random, difficulty: str) -> FigureItem:
    """X24C, V22E, T20G, ?: each component (letter or number) follows its own progression."""
    for _ in range(200):
        layout = rng.choice(["LNL", "LNL", "NLL", "LLN", "LN"] if difficulty != "hard" else ["LNL", "LNNL", "NLLN", "LLN"])
        comps = []
        for ch in layout:
            if ch == "L":
                comps.append(("L", rng.randrange(26), rng.choice([-4, -3, -2, -1, 1, 2, 3, 4]), 0))
            else:
                kind = rng.choice(["add", "add", "sq"] if difficulty != "easy" else ["add"])
                if difficulty == "hard" and kind == "add":
                    comps.append(("N", rng.randint(2, 30), rng.choice([2, 3, 4, 5, -2, -3]), rng.choice([1, 2])))
                elif kind == "sq":
                    comps.append(("S", rng.randint(1, 6), 1, 0))
                else:
                    comps.append(("N", rng.randint(2, 40), rng.choice([2, 3, 4, 5, -2, -3]), 0))

        def term(t, cs=comps):
            out = []
            for kind, a, d, e in cs:
                if kind == "L":
                    out.append(_L(a + d * t))
                elif kind == "S":
                    out.append(str((a + t) ** 2))
                else:
                    out.append(str(a + d * t + e * t * (t - 1) // 2))
            return "".join(out)
        if any(kind == "N" and a + d * 4 + e * 6 <= 0 for kind, a, d, e in comps):
            continue
        ts = [term(t) for t in range(5)]
        ans = ts[4]
        dis = []
        for j, c in enumerate(comps):
            alt = list(comps)
            if c[0] == "L":
                alt[j] = ("L", c[1] + 1, c[2], c[3])
            elif c[0] == "S":
                alt[j] = ("N", (c[1] + 4) ** 2 + 1, 0, 0)
            else:
                alt[j] = ("N", c[1] + 1, c[2], c[3])
            dis.append(term(4, alt))
        # same parts in another order (as R18I and RI18 in the real paper)
        parts = [term(4, [c]) for c in comps]
        reorder = "".join(parts[::-1])
        if reorder != ans:
            dis.insert(0, reorder)
        dis = _pick3(rng, ans, dis[:1], dis[1:])
        if len(dis) < 3:
            continue
        stem = rng.choice(["Find the next term in the following series: ", "Which term will replace the question "
                           "mark in the series? "]) + ", ".join(ts[:4]) + ", ?"
        explain = []
        for kind, a, d, e in comps:
            if kind == "L":
                explain.append(f"letters move {d:+d}")
            elif kind == "S":
                explain.append("numbers are consecutive squares")
            else:
                explain.append(f"numbers change by {d:+d}" + (f", the change growing by {e}" if e else ""))
        sol = f"{', '.join(ts)}: " + "; ".join(explain) + f". So the next term is {ans}."
        return _finish(rng, "Series", "alphanumeric_series", f"alnum_series:{layout}", stem, ans, dis, sol)
    raise RuntimeError("alnum_series: no item")


# --------------------------------------------------------------------------- missing number table
_GRID2 = {  # third = f(first, second)
    "a+b": (lambda a, b: a + b, 0), "a*b": (lambda a, b: a * b, 0), "a*b+a": (lambda a, b: a * b + a, 1),
    "a*b-b": (lambda a, b: a * b - b, 1), "a^2+b": (lambda a, b: a * a + b, 1), "a^2-b": (lambda a, b: a * a - b, 1),
    "2(a+b)": (lambda a, b: 2 * (a + b), 0), "(a+b)^2": (lambda a, b: (a + b) ** 2, 1),
    "a^2+b^2": (lambda a, b: a * a + b * b, 2), "a*b+a+b": (lambda a, b: a * b + a + b, 2),
    "a^2-b^2": (lambda a, b: a * a - b * b, 2), "a*b-(a+b)": (lambda a, b: a * b - a - b, 2),
    "a+2b": (lambda a, b: a + 2 * b, 1), "2a+b": (lambda a, b: 2 * a + b, 1), "a*b+1": (lambda a, b: a * b + 1, 1),
    "(a-b)^2": (lambda a, b: (a - b) ** 2, 2), "a^3+b": (lambda a, b: a ** 3 + b, 2),
}
_GRID2_TEXT = {"a+b": "a + b", "a*b": "a \\times b", "a*b+a": "a \\times b + a", "a*b-b": "a \\times b - b",
               "a^2+b": "a^2 + b", "a^2-b": "a^2 - b", "2(a+b)": "2(a + b)", "(a+b)^2": "(a + b)^2",
               "a^2+b^2": "a^2 + b^2", "a*b+a+b": "ab + a + b", "a^2-b^2": "a^2 - b^2", "a*b-(a+b)": "ab - (a + b)",
               "a+2b": "a + 2b", "2a+b": "2a + b", "a*b+1": "ab + 1", "(a-b)^2": "(a - b)^2", "a^3+b": "a^3 + b"}
_GRID3 = {  # fourth = f(first, second, third)
    "a*b-c": lambda a, b, c: a * b - c, "(a+b)*c": lambda a, b, c: (a + b) * c, "a*b+c": lambda a, b, c: a * b + c,
    "a*b*c": lambda a, b, c: a * b * c, "a^2+b+c": lambda a, b, c: a * a + b + c, "(a-b)*c": lambda a, b, c: (a - b) * c,
    "a+b+c": lambda a, b, c: a + b + c, "a*c+b": lambda a, b, c: a * c + b, "a^2-b*c": lambda a, b, c: a * a - b * c,
}
_GRID3_TEXT = {"a*b-c": "a \\times b - c", "(a+b)*c": "(a + b) \\times c", "a*b+c": "a \\times b + c",
               "a*b*c": "a \\times b \\times c", "a^2+b+c": "a^2 + b + c", "(a-b)*c": "(a - b) \\times c",
               "a+b+c": "a + b + c", "a*c+b": "a \\times c + b", "a^2-b*c": "a^2 - b \\times c"}


def _array(rows: list[list[str]]) -> str:
    cols = len(rows[0])
    body = " \\\\ \\hline ".join(" & ".join(r) for r in rows)
    return f"$$\\begin{{array}}{{|{'c|' * cols}}}\\hline {body} \\\\ \\hline\\end{{array}}$$"


def missing_number(rng: random.Random, difficulty: str) -> FigureItem:
    three = difficulty == "hard" and rng.random() < 0.6
    lib = _GRID3 if three else {k: v[0] for k, v in _GRID2.items()}
    want = {"easy": [0], "medium": [1], "hard": [2]}[difficulty]
    names = list(_GRID3) if three else [k for k, (_, c) in _GRID2.items() if c in want]
    for _ in range(400):
        name = rng.choice(names)
        f = lib[name]
        rows = []
        for _r in range(3):
            args = [rng.randint(1, 9) for _ in range(3 if three else 2)]
            rows.append(args + [f(*args)])
        if any(r[-1] <= 0 or r[-1] > 999 for r in rows) or len({r[-1] for r in rows}) < 3:
            continue
        cons = [n for n, g in lib.items() if all(g(*r[:-1]) == r[-1] for r in rows[:2])]
        if len({lib[n](*rows[2][:-1]) for n in cons}) > 1:
            continue
        ans = rows[2][-1]
        near = sorted({lib[n](*rows[2][:-1]) for n in lib if n != name}, key=lambda v: abs(v - ans))
        near = [str(v) for v in near if v > 0]
        dis = _pick3(rng, str(ans), near[:2], near[2:6] + [str(ans + d) for d in (1, -1, 2, 10)])
        if len(dis) < 3:
            continue
        by_col = rng.random() < 0.4
        cells = [[str(x) for x in r] for r in rows]
        cells[2][-1] = "?"
        if by_col:
            cells = [list(c) for c in zip(*cells)]
        txt = (_GRID3_TEXT if three else _GRID2_TEXT)[name]
        stem = rng.choice(["Find the missing number in the following table:",
                           "Select the number that will replace the question mark (?) in the table:",
                           "Which number will replace the question mark?"]) + "\n\n" + _array(cells)
        line = "column" if by_col else "row"
        vars_ = "a, b, c" if three else "a, b"
        sol = (f"In each {line}, with the first entries {vars_}, the last entry is ${txt}$: " +
               "; ".join(f"{', '.join(map(str, r[:-1]))} → {r[-1]}" for r in rows[:2]) +
               f". So the missing number is {ans}.")
        return _finish(rng, "Missing number", "missing_number_grid", f"missing_number:{'3in' if three else name}",
                       stem, str(ans), dis, sol)
    raise RuntimeError("missing_number: no item")


# --------------------------------------------------------------------------- syllogism (Venn models)
NOUNS = """pens books chairs tables roads bricks trains cars birds trees flowers stones rivers doors windows cups plates
rings kings papers phones clocks lamps boats ships shirts shoes hats bags keys coins stars clouds hills lakes bottles
desks walls bells drums kites dogs cats lions apples mangoes grapes dreams nights days songs poems files pencils
rooms walls buses jets tigers bananas oranges teachers doctors singers players boxes jars mirrors combs""".split()


@lru_cache(maxsize=4)
def _models(n: int) -> list[tuple[int, ...]]:
    regions = list(range(1, 2 ** n))
    out = []
    for mask in range(1, 2 ** len(regions)):
        occ = tuple(r for j, r in enumerate(regions) if mask >> j & 1)
        if all(any(r >> t & 1 for r in occ) for t in range(n)):
            out.append(occ)
    return out


def _holds(model, st) -> bool:
    kind, a, b = st
    A, B = 1 << a, 1 << b
    if kind == "all":
        return not any(r & A and not r & B for r in model)
    if kind == "no":
        return not any(r & A and r & B for r in model)
    if kind == "some":
        return any(r & A and r & B for r in model)
    return any(r & A and not r & B for r in model)  # somenot


def _contra(st):
    kind, a, b = st
    return {"all": ("somenot", a, b), "somenot": ("all", a, b), "some": ("no", a, b), "no": ("some", a, b)}[kind]


def _st_text(st, terms, poss=False):
    kind, a, b = st
    A, B = terms[a], terms[b]
    if poss:
        return {"all": f"All {A} being {B} is a possibility.", "some": f"Some {A} being {B} is a possibility."}[kind]
    return {"all": f"All {A} are {B}.", "some": f"Some {A} are {B}.", "no": f"No {A} are {B}.",
            "somenot": f"Some {A} are not {B}."}[kind]


def _is_contra(ci, cj) -> bool:
    """cj contradicts ci ('Some A are B' / 'No B are A' also pair up: both are symmetric)."""
    k = _contra(ci)
    return cj == k or (ci[0] in ("some", "no") and cj == (k[0], ci[2], ci[1]))


def syllogism(rng: random.Random, difficulty: str) -> FigureItem:
    nst = 3 if difficulty == "hard" else 2
    n = nst + 1
    four = difficulty == "hard" and rng.random() < 0.5 or (difficulty == "medium" and rng.random() < 0.25)
    models_all = _models(n)
    for _ in range(300):
        terms = rng.sample(NOUNS, n)
        sts = []
        for i in range(nst):
            a, b = (i, i + 1) if rng.random() < 0.75 else (i + 1, i)
            kind = rng.choices(["all", "some", "no", "somenot"], weights=[4, 4, 2.5, 1])[0]
            sts.append((kind, a, b))
        models = [m for m in models_all if all(_holds(m, s) for s in sts)]
        if not models:
            continue

        def follows(c, poss):
            return any(_holds(m, c) for m in models) if poss else all(_holds(m, c) for m in models)
        pairs = [(a, b) for a in range(n) for b in range(n) if a != b and abs(a - b) >= 1]
        cands = []
        for a, b in pairs:
            for kind in ("all", "some", "no", "somenot"):
                c = (kind, a, b)
                if c in sts:
                    continue
                cands.append((c, False))
                if kind in ("all", "some") and difficulty != "easy":
                    cands.append((c, True))
        rng.shuffle(cands)
        k = 4 if four else 2
        chosen: list = []
        want_either = (difficulty != "easy") and rng.random() < 0.4
        if want_either:
            for c, poss in cands:
                if poss:
                    continue
                d = _contra(c)
                if not follows(c, False) and not follows(d, False):
                    chosen = [(c, False), (d, False)]
                    break
        for c, poss in cands:
            if len(chosen) >= k:
                break
            if (c, poss) in chosen or any(x == c for x, _ in chosen):
                continue
            if poss and follows(c, False):
                continue  # 'possibility' items are about things that are possible but not certain
            chosen.append((c, poss))
        if len(chosen) < k:
            continue
        rng.shuffle(chosen)
        fol = [follows(c, p) for c, p in chosen]
        either = []
        for i, j in itertools.combinations(range(k), 2):
            ci, pi = chosen[i]
            cj, pj = chosen[j]
            if not pi and not pj and not fol[i] and not fol[j] and _is_contra(ci, cj):
                either.append((i, j))
        if len(either) > 1:
            continue
        roman = ["I", "II", "III", "IV"][:k]
        st_lines = "\n".join(_st_text(s, terms) for s in sts)
        cl_lines = "\n".join(f"{r}. {_st_text(c, terms, p)}" for r, (c, p) in zip(roman, chosen))
        lead = rng.choice(["Statements:", "Statement:"])
        stem = (f"{lead}\n{st_lines}\n\nConclusions:\n{cl_lines}\n\nConsider the statements to be true even if they "
                "seem to be at variance with commonly known facts. Decide which of the conclusions logically "
                "follow(s) from the statements.")
        if k == 2:
            if either:
                correct = "Either conclusion I or II follows"
            elif fol[0] and fol[1]:
                correct = "Both conclusions I and II follow"
            elif fol[0]:
                correct = "Only conclusion I follows"
            elif fol[1]:
                correct = "Only conclusion II follows"
            else:
                correct = "Neither conclusion I nor II follows"
            base = ["Only conclusion I follows", "Only conclusion II follows", "Neither conclusion I nor II follows"]
            fourth = "Both conclusions I and II follow" if correct.startswith("Both") or (not either and rng.random() < 0.5) \
                else "Either conclusion I or II follows"
            opts = base + [fourth]
            if correct not in opts:
                continue
            dis = [o for o in opts if o != correct]
        else:
            F = [roman[i] for i in range(k) if fol[i]]

            def describe(fset, eith):
                if eith:
                    i, j = eith
                    rest = [r for r in fset if r not in (roman[i], roman[j])]
                    e = f"Either {roman[i]} or {roman[j]}"
                    return e + (f", and {' and '.join(rest)} follow" if rest else " follows")
                if not fset:
                    return "None follows"
                if len(fset) == k:
                    return "All follow"
                return f"Only {' and '.join(fset)} follow{'s' if len(fset) == 1 else ''}"
            correct = describe(F, either[0] if either else None)
            pool = []
            for size in (1, 2, 3):
                for sub in itertools.combinations(roman, size):
                    pool.append(describe(list(sub), None))
            pool += ["None follows", "All follow"]
            if not either:
                i, j = rng.sample(range(k), 2)
                pool.append(describe([r for r in F if r not in (roman[i], roman[j])], (min(i, j), max(i, j))))
            near = [p for p in pool if p != correct]
            rng.shuffle(near)
            dis = _pick3(rng, correct, [], near)
        expl = []
        for r, (c, p), f in zip(roman, chosen, fol):
            if p:
                expl.append(f"{r} {'follows: the statements allow such a case' if f else 'does not follow: it contradicts the statements'}")
            elif f:
                expl.append(f"{r} follows: it holds in every case the statements allow")
            else:
                expl.append(f"{r} does not follow: the statements also allow the case \"{_st_text(_contra(c), terms)[:-1]}\"")
        if either:
            i, j = either[0]
            expl.append(f"{roman[i]} and {roman[j]} form a complementary pair, so either of them follows")
        sol = "; ".join(expl) + "."
        sub = f"syllogism:{nst}st-{k}c" + ("-either" if either else "") + ("-poss" if any(p for _, p in chosen) else "")
        return _finish(rng, "Syllogism", "syllogism", sub, stem, correct, dis, sol)
    raise RuntimeError("syllogism: no item")


# --------------------------------------------------------------------------- blood relations
class _Fam:
    def __init__(self):
        self.g: dict[int, str] = {}
        self.par: dict[int, tuple[int, int]] = {}
        self.sp: dict[int, int] = {}

    def new(self, g: str) -> int:
        i = len(self.g)
        self.g[i] = g
        return i

    def parents(self, x: int) -> tuple[int, int]:
        if x not in self.par:
            f, m = self.new("m"), self.new("f")
            self.sp[f], self.sp[m] = m, f
            self.par[x] = (f, m)
        return self.par[x]

    def spouse(self, x: int) -> int:
        if x not in self.sp:
            s = self.new("f" if self.g[x] == "m" else "m")
            self.sp[x], self.sp[s] = s, x
        return self.sp[x]

    def step(self, x: int, rel: str) -> int | None:
        if rel in ("father", "mother"):
            f, m = self.parents(x)
            return f if rel == "father" else m
        if rel in ("brother", "sister"):
            f, m = self.parents(x)
            s = self.new("m" if rel == "brother" else "f")
            self.par[s] = (f, m)
            return s
        if rel in ("son", "daughter"):
            sp = self.spouse(x)
            c = self.new("m" if rel == "son" else "f")
            self.par[c] = (x, sp) if self.g[x] == "m" else (sp, x)
            return c
        if (rel == "husband") != (self.g[x] == "f"):
            return None
        return self.spouse(x)

    def _sib(self, a, b) -> bool:
        return a is not None and b is not None and a != b and a in self.par and b in self.par and self.par[a] == self.par[b]

    def name(self, y: int, x: int) -> str | None:
        """What y is to x (y is x's ...)."""
        if y == x:
            return None
        male = self.g[y] == "m"
        pick = (lambda m, f: m if male else f)
        par = lambda a: self.par.get(a, ())
        sp = self.sp.get
        if sp(x) == y:
            return pick("Husband", "Wife")
        if y in par(x):
            return pick("Father", "Mother")
        if x in par(y) or (sp(x) is not None and sp(x) in par(y)):
            return pick("Son", "Daughter")
        if self._sib(x, y):
            return pick("Brother", "Sister")
        if any(y in par(p) for p in par(x)):
            return pick("Grandfather", "Grandmother")
        if any(x in par(p) for p in par(y)):
            return pick("Grandson", "Granddaughter")
        if any(self._sib(y, p) for p in par(x)) or any(self._sib(sp(y), p) for p in par(x)):
            return pick("Uncle", "Aunt")
        if any(self._sib(p, x) for p in par(y)) or any(self._sib(p, sp(x)) for p in par(y)):
            return pick("Nephew", "Niece")
        if any(self._sib(p, q) for p in par(y) for q in par(x)):
            return "Cousin"
        if sp(x) is not None and y in par(sp(x)):
            return pick("Father-in-law", "Mother-in-law")
        if sp(y) is not None and x in par(sp(y)):
            return pick("Son-in-law", "Daughter-in-law")
        if (sp(x) is not None and self._sib(y, sp(x))) or (sp(y) is not None and self._sib(sp(y), x)):
            return pick("Brother-in-law", "Sister-in-law")
        return None


_RELTYPE = {"father": "P", "mother": "P", "son": "C", "daughter": "C", "brother": "S", "sister": "S",
            "husband": "Sp", "wife": "Sp"}
_BAD_PAIRS = {("P", "C"), ("C", "P"), ("S", "S"), ("Sp", "Sp")}
_CONFUSE = {
    "Uncle": ["Father", "Brother", "Cousin", "Grandfather", "Nephew"], "Aunt": ["Mother", "Sister", "Cousin", "Niece"],
    "Cousin": ["Brother", "Nephew", "Uncle", "Sister", "Niece"], "Nephew": ["Son", "Cousin", "Brother", "Grandson"],
    "Niece": ["Daughter", "Cousin", "Sister", "Granddaughter"], "Brother": ["Cousin", "Uncle", "Son", "Nephew"],
    "Sister": ["Cousin", "Aunt", "Daughter", "Niece"], "Father": ["Uncle", "Grandfather", "Brother", "Father-in-law"],
    "Mother": ["Aunt", "Grandmother", "Sister", "Mother-in-law"], "Son": ["Nephew", "Grandson", "Brother", "Son-in-law"],
    "Daughter": ["Niece", "Granddaughter", "Sister", "Daughter-in-law"], "Husband": ["Brother-in-law", "Father", "Son-in-law"],
    "Wife": ["Sister-in-law", "Mother", "Daughter-in-law"], "Grandfather": ["Father", "Uncle", "Great-grandfather"],
    "Grandmother": ["Mother", "Aunt", "Great-grandmother"], "Grandson": ["Son", "Nephew", "Great-grandson"],
    "Granddaughter": ["Daughter", "Niece", "Great-granddaughter"],
    "Father-in-law": ["Father", "Uncle", "Brother-in-law"], "Mother-in-law": ["Mother", "Aunt", "Sister-in-law"],
    "Son-in-law": ["Son", "Nephew", "Brother-in-law"], "Daughter-in-law": ["Daughter", "Niece", "Sister-in-law"],
    "Brother-in-law": ["Brother", "Cousin", "Husband", "Son-in-law"], "Sister-in-law": ["Sister", "Cousin", "Wife", "Daughter-in-law"],
}


def _chain_ok(steps: list[str], start_gender: str) -> bool:
    types = [_RELTYPE[s] for s in steps]
    return all((a, b) not in _BAD_PAIRS for a, b in zip(types, types[1:]))


def blood_relation(rng: random.Random, difficulty: str) -> FigureItem:
    form = {"easy": ["pointing"], "medium": ["pointing", "chain"], "hard": ["chain", "coded", "pointing"]}[difficulty]
    form = rng.choice(form)
    length = {"easy": 2, "medium": 3, "hard": 4}[difficulty] if form == "pointing" else {"easy": 3, "medium": 3, "hard": 4}[difficulty]
    rels = list(_RELTYPE)
    for _ in range(600):
        steps = [rng.choice(rels) for _ in range(length)]
        if not _chain_ok(steps, "m"):
            continue
        fam = _Fam()
        if form == "pointing":
            gx = rng.choice("mf")
            x = fam.new(gx)
            node, path = x, [x]
            ok = True
            for s in steps:
                node = fam.step(node, s)
                if node is None or node in path:
                    ok = False
                    break
                path.append(node)
            if not ok:
                continue
            ans = fam.name(node, x)
            if ans is None or ans.lower() == steps[-1]:
                continue
            speaker = rng.choice(MALE if gx == "m" else FEMALE)
            male = fam.g[node] == "m"
            who = rng.choice(["a man", "a photograph of a man"] if male else ["a woman", "a photograph of a woman"])
            pron = "He" if male else "She"
            desc = f"the {steps[-1]} of my " + "'s ".join(steps[:-1])
            if len(steps) == 2 and rng.random() < 0.5:
                desc = f"my {steps[0]}'s {steps[1]}"
            stem = (f"Pointing to {who}, {speaker} said, \"{pron} is {desc}.\" How is the "
                    f"{'man' if male else 'woman'} related to {speaker}?")
            chain_txt = " → ".join(["speaker"] + steps)
            sol = f"Follow the chain from {speaker}: {chain_txt}. The person is {speaker}'s {ans.lower()}."
        else:
            # Statements 'P_i is the REL of P_{i+1}', built from the last person backwards; ask how P_1 is related
            # to P_n (P_1's gender is fixed by its own relation word).
            n = len(steps) + 1
            letters = rng.sample("ABCDEFGHJKLMPQRSTUVW", n)
            last = fam.new(rng.choice("mf"))
            nodes = [last]
            ok = True
            for s in reversed(steps):
                nd = fam.step(nodes[0], s)
                if nd is None or nd in nodes:
                    ok = False
                    break
                nodes.insert(0, nd)
            if not ok:
                continue
            # The answer must not depend on a gender the statements leave open: every subject's gender is stated
            # by its relation word; the last person only matters through the structure.
            ans = fam.name(nodes[0], nodes[-1])
            if ans is None:
                continue
            if form == "chain":
                lines = " ".join(f"{letters[i]} is the {steps[i]} of {letters[i + 1]}." for i in range(len(steps)))
                stem = f"{lines} How is {letters[0]} related to {letters[-1]}?"
                sol = f"From the statements: " + ", ".join(f"{letters[i]} is {letters[i + 1]}'s {steps[i]}"
                                                            for i in range(len(steps))) + \
                    f". Hence {letters[0]} is {letters[-1]}'s {ans.lower()}."
            else:
                syms = rng.sample(["+", "−", "×", "÷", "#", "@", "%", "&"], 4)
                used = list(dict.fromkeys(steps))
                pool = [r for r in rels if r not in used]
                rng.shuffle(pool)
                meaning = (used + pool)[:max(4, len(used))]
                code = dict(zip(meaning, syms))
                defs = "; ".join(f"'P {code[r]} Q' means 'P is the {r} of Q'" for r in meaning)
                expr = letters[0] + "".join(f" {code[steps[i]]} {letters[i + 1]}" for i in range(len(steps)))
                stem = f"{defs}. If {expr}, how is {letters[0]} related to {letters[-1]}?"
                sol = f"{expr} means " + ", ".join(f"{letters[i]} is the {steps[i]} of {letters[i + 1]}"
                                                     for i in range(len(steps))) + \
                    f". Hence {letters[0]} is {letters[-1]}'s {ans.lower()}."
        conf = list(_CONFUSE.get(ans, []))
        rng.shuffle(conf)
        extra = ["Cannot be determined"] if rng.random() < 0.3 else []
        dis = _pick3(rng, ans, extra + conf, ["Cousin", "Uncle", "Nephew", "Brother", "Sister", "Aunt", "Niece"])
        if len(dis) < 3:
            continue
        return _finish(rng, "Blood relations", "blood_relation", f"blood_relation:{form}{length}", stem, ans, dis, sol)
    raise RuntimeError("blood_relation: no item")


# --------------------------------------------------------------------------- mathematical operations
def _eval_tokens(nums: list[int], ops: list[str]) -> Fraction | None:
    """BODMAS with exact division; ops are '+', '-', '*', '/'."""
    vals: list[Fraction] = [Fraction(nums[0])]
    pend: list[str] = []
    for op, n in zip(ops, nums[1:]):
        if op == "*":
            vals[-1] *= n
        elif op == "/":
            if n == 0 or vals[-1] % n:
                return None
            vals[-1] /= n
        else:
            pend.append(op)
            vals.append(Fraction(n))
    total = vals[0]
    for op, v in zip(pend, vals[1:]):
        total = total + v if op == "+" else total - v
    return total


def _eval_ltr(nums, ops):
    v = Fraction(nums[0])
    for op, n in zip(ops, nums[1:]):
        if op == "/" and (n == 0):
            return None
        v = {"+": v + n, "-": v - n, "*": v * n, "/": v / n if n else v}[op]
    return v


_SHOW = {"+": "+", "-": "−", "*": "×", "/": "÷"}


def math_operations(rng: random.Random, difficulty: str) -> FigureItem:
    form = rng.choice({"easy": ["swap_signs"], "medium": ["swap_signs", "letters"],
                       "hard": ["interchange", "letters", "swap_signs"]}[difficulty])
    ops_all = ["+", "-", "*", "/"]
    for _ in range(800):
        if form == "interchange":
            a_op, b_op = rng.sample(ops_all, 2)
            x, y = rng.sample(range(2, 10), 2)
            tr_op = {a_op: b_op, b_op: a_op}
            tr_n = {x: y, y: x}
            eqs = []
            for _k in range(40):
                nums = [rng.randint(2, 12) for _ in range(4)]
                ops = [rng.choice(ops_all) for _ in range(3)]
                v = _eval_tokens([tr_n.get(n, n) for n in nums], [tr_op.get(o, o) for o in ops])
                if v is None or v.denominator != 1 or not (0 < v < 100):
                    continue
                if not (set(nums) & {x, y}) or not (set(ops) & {a_op, b_op}):
                    continue
                eqs.append((nums, ops, int(v)))
            if len(eqs) < 4:
                continue
            nums, ops, v = eqs[0]
            true_eq = " ".join([str(nums[0])] + [f"{_SHOW[o]} {n}" for o, n in zip(ops, nums[1:])]) + f" = {v}"
            false = []
            for nums2, ops2, v2 in eqs[1:]:
                wrong = v2 + rng.choice([-3, -2, -1, 1, 2, 3])
                lit = _eval_tokens(nums2, ops2)
                if lit is not None and lit == wrong:
                    continue
                false.append(" ".join([str(nums2[0])] + [f"{_SHOW[o]} {n}" for o, n in zip(ops2, nums2[1:])]) + f" = {wrong}")
            false = list(dict.fromkeys(false))
            if len(false) < 3:
                continue
            stem = (f"If the signs '{_SHOW[a_op]}' and '{_SHOW[b_op]}' are interchanged and the numbers {x} and {y} "
                    "are interchanged, which one of the following equations would be correct?")
            sol = (f"After interchanging, {true_eq.split(' = ')[0]} becomes " +
                   " ".join([str(tr_n.get(nums[0], nums[0]))] + [f"{_SHOW[tr_op.get(o, o)]} {tr_n.get(n, n)}"
                                                                  for o, n in zip(ops, nums[1:])]) + f" = {v}, which is true.")
            return _finish(rng, "Mathematical operations", "mathematical_operations", "math_ops:interchange",
                           stem, true_eq, false[:3], sol)
        perm = ops_all[:]
        while any(p == o for p, o in zip(perm, ops_all)):
            rng.shuffle(perm)
        mean = dict(zip(ops_all, perm))  # displayed symbol -> actual operation
        k = 4 if difficulty == "easy" else 5
        nums = [rng.randint(2, 30) for _ in range(k)]
        shown_ops = [rng.choice(ops_all) for _ in range(k - 1)]
        if len(set(shown_ops)) < 3:
            continue
        act = [mean[o] for o in shown_ops]
        v = _eval_tokens(nums, act)
        if v is None or v.denominator != 1 or not (0 <= v <= 300):
            continue
        ans = int(v)
        lit = _eval_tokens(nums, shown_ops)
        ltr = _eval_ltr(nums, act)
        cands = [int(c) for c in (lit, ltr) if c is not None and c.denominator == 1]
        cands += [ans + d for d in (1, -1, 2, -2, 4, 10)]
        dis = _pick3(rng, str(ans), [str(c) for c in cands[:2]], [str(c) for c in cands[2:]])
        if len(dis) < 3:
            continue
        if form == "letters":
            letters = rng.sample("PQRSTKLM", 4)
            code = dict(zip(ops_all, letters))  # actual op -> letter
            defs = ", ".join(f"'{code[o]}' means '{_SHOW[o]}'" for o in ops_all)
            expr = " ".join([str(nums[0])] + [f"{code[o]} {n}" for o, n in zip(act, nums[1:])])
            stem = f"If {defs}, then what is the value of {expr}?"
        else:
            defs = ", ".join(f"'{_SHOW[o]}' means '{_SHOW[mean[o]]}'" for o in ops_all)
            expr = " ".join([str(nums[0])] + [f"{_SHOW[o]} {n}" for o, n in zip(shown_ops, nums[1:])])
            stem = f"If {defs}, then {expr} = ?"
        real = " ".join([str(nums[0])] + [f"{_SHOW[o]} {n}" for o, n in zip(act, nums[1:])])
        sol = f"Replacing the signs: {real} = {ans} (BODMAS)."
        return _finish(rng, "Mathematical operations", "mathematical_operations", f"math_ops:{form}", stem, str(ans),
                       dis, sol)
    raise RuntimeError("math_operations: no item")


# --------------------------------------------------------------------------- alphabet test and dictionary order
def _pair_count(w: str) -> int:
    return sum(1 for i, j in itertools.combinations(range(len(w)), 2) if abs(_I(w[i]) - _I(w[j])) == j - i)


def alphabet_test(rng: random.Random, difficulty: str) -> FigureItem:
    form = rng.choice({"easy": ["position", "sorted_same"], "medium": ["pairs", "position", "sorted_same"],
                       "hard": ["pairs", "position_rev"]}[difficulty])
    for _ in range(400):
        if form == "pairs":
            w = rng.choice([w for w in WORDS if len(w) >= 6])
            c = _pair_count(w)
            if not 1 <= c <= 4:
                continue
            stem = (f"How many pairs of letters are there in the word {w} which have as many letters between them in "
                    "the word as in the English alphabet?")
            hits = [f"{w[i]}{w[j]}" for i, j in itertools.combinations(range(len(w)), 2) if abs(_I(w[i]) - _I(w[j])) == j - i]
            sol = f"The pairs are {', '.join(hits)} (counted in both directions): {c}."
            dis = _pick3(rng, str(c), [str(c + 1), str(c - 1) if c > 1 else str(c + 2)], [str(c + 2), str(c + 3), "0"])
            return _finish(rng, "Alphabet test", "alphabet_test", "alphabet:pairs", stem, str(c), dis, sol)
        if form == "sorted_same":
            w = rng.choice([w for w in WORDS if len(set(w)) == len(w) and len(w) >= 5])
            s = "".join(sorted(w))
            c = sum(a == b for a, b in zip(w, s))
            stem = (f"If the letters of the word {w} are arranged in alphabetical order, how many letters will remain at "
                    "the same position?")
            sol = f"Alphabetical order: {s}. Letters in the same place: {c}."
            dis = _pick3(rng, str(c), [str(c + 1), str(c + 2)], [str(c + 3), str(max(c - 1, 0)) if c > 0 else "4"])
            if len(dis) < 3:
                continue
            return _finish(rng, "Alphabet test", "alphabet_test", "alphabet:sorted_same", stem, str(c), dis, sol)
        rev = form == "position_rev"
        seq = ABC[::-1] if rev else ABC
        p = rng.randint(5, 22)
        frm = rng.choice(["left", "right"])
        base = p - 1 if frm == "left" else 26 - p
        k = rng.randint(3, 9)
        d = rng.choice(["left", "right"])
        idx = base - k if d == "left" else base + k
        if not 0 <= idx < 26:
            continue
        ans = seq[idx]
        stem = ((f"If the English alphabet is written in reverse order, which letter will be the {_ord(k)} to the {d} "
                 f"of the {_ord(p)} letter from the {frm}?") if rev else
                f"Which letter is the {_ord(k)} to the {d} of the {_ord(p)} letter from the {frm} in the English alphabet?")
        wrong_idx = [base + k if d == "left" else base - k, idx + 1, idx - 1, (p - 1 if frm == "right" else 26 - p) + (k if d == "right" else -k)]
        dis = _pick3(rng, ans, [seq[i] for i in wrong_idx if 0 <= i < 26], list(seq))
        sol = (f"In the {'reversed ' if rev else ''}alphabet, the {_ord(p)} letter from the {frm} is {seq[base]}; "
               f"the {_ord(k)} letter to its {d} is {ans}.")
        return _finish(rng, "Alphabet test", "alphabet_test", f"alphabet:{form}", stem, ans, dis, sol)
    raise RuntimeError("alphabet_test: no item")


_DICT_CLUSTERS = [
    "Conceal Concede Conceit Conceive Concept Concern Concert Concise",
    "Desert Deserve Design Desire Despair Despite Dessert Destiny",
    "Material Maternal Matrix Matter Mattress Mature Maximum Maxim",
    "Prescribe Present Preserve President Press Pressure Prestige Presume",
    "Interior Interest Interfere Interim Internal Interpret Interval Interview",
    "Contain Contempt Content Contest Context Continent Continue Contract",
    "Respect Respond Response Responsible Restore Restrict Result Resume",
    "Station Statue Stature Status Statute Steady Steal Steam",
    "Plaster Plastic Plate Plateau Platform Platinum Platter Plausible",
    "Transfer Transform Transit Translate Transmit Transparent Transport Trap",
    "Comfort Command Commence Comment Commerce Commit Common Commute",
    "Particle Particular Partition Partner Party Passage Passenger Passion",
    "Garden Garland Garlic Garment Garnish Garrison Garter Gasket",
    "Liberal Liberty Library License Lichen Lift Ligament Light",
    "Pilgrim Pillar Pillow Pilot Pinch Pineapple Pioneer Pious",
    "Embark Embassy Embed Embrace Embroider Emerge Emigrate Eminent",
]


def dictionary_order(rng: random.Random, difficulty: str) -> FigureItem:
    for _ in range(200):
        words = rng.choice(_DICT_CLUSTERS).split()
        pick = rng.sample(words, 5)
        if difficulty == "hard" and len(_common(pick)) < 3:
            continue
        order = sorted(range(5), key=lambda i: pick[i].lower())
        form = rng.choice(["sequence", "position"] if difficulty != "easy" else ["sequence"])
        listing = "  ".join(f"{i + 1}. {w}" for i, w in enumerate(pick))
        srt = [pick[i] for i in order]
        if form == "sequence":
            ans = ", ".join(str(i + 1) for i in order)
            cands = []
            for a in range(4):
                o = order[:]
                o[a], o[a + 1] = o[a + 1], o[a]
                cands.append(", ".join(str(i + 1) for i in o))
            rng.shuffle(cands)
            dis = _pick3(rng, ans, cands, cands)
            stem = ("Arrange the following words in the order in which they would appear in an English dictionary:\n\n"
                    f"{listing}")
            sol = f"Dictionary order: {', '.join(srt)}, i.e. {ans}."
            return _finish(rng, "Alphabetical order", "dictionary_order", "dictionary:sequence", stem, ans, dis, sol)
        k = rng.choice([2, 3, 4])
        ans = srt[k - 1]
        dis = [w for w in pick if w != ans]
        rng.shuffle(dis)
        stem = (f"If the following words are arranged in the order in which they appear in a dictionary, which word "
                f"will come {_ord(k)}?\n\n{listing}")
        sol = f"Dictionary order: {', '.join(srt)}. The {_ord(k)} word is {ans}."
        return _finish(rng, "Alphabetical order", "dictionary_order", "dictionary:position", stem, ans, dis[:3], sol)
    raise RuntimeError("dictionary_order: no item")


def _common(ws: list[str]) -> str:
    s = min(w.lower() for w in ws)
    e = max(w.lower() for w in ws)
    i = 0
    while i < min(len(s), len(e)) and s[i] == e[i]:
        i += 1
    return s[:i]


# --------------------------------------------------------------------------- ranking, direction, clock, calendar, cubes
def ranking(rng: random.Random, difficulty: str) -> FigureItem:
    form = rng.choice({"easy": ["both_ends"], "medium": ["between", "both_ends", "interchange"],
                       "hard": ["interchange", "between"]}[difficulty])
    name1, name2 = rng.sample(MALE + FEMALE, 2)
    for _ in range(200):
        if form == "both_ends":
            top, bottom = rng.randint(5, 30), rng.randint(5, 30)
            n = top + bottom - 1
            stem = (f"{name1} is {_ord(top)} from the top and {_ord(bottom)} from the bottom in a class. How many "
                    "students are there in the class?")
            sol = f"Total = {top} + {bottom} − 1 = {n}."
            dis = [str(n + 1), str(n - 1), str(n + 2)]
            return _finish(rng, "Ranking and order", "ranking_order", "ranking:both_ends", stem, str(n), dis, sol)
        if form == "between":
            n = rng.randint(25, 60)
            p, q = rng.randint(4, n - 4), rng.randint(4, n - 4)
            a, b = p, n - q + 1
            if a == b:
                continue
            between = abs(a - b) - 1
            stem = (f"In a row of {n} students, {name1} is {_ord(p)} from the left end and {name2} is {_ord(q)} from "
                    f"the right end. How many students are there between {name1} and {name2}?")
            sol = f"{name2} is {_ord(b)} from the left, so between them there are |{a} − {b}| − 1 = {between}."
            if between < 1:
                continue
            dis = _pick3(rng, str(between), [str(between + 1), str(between + 2), str(abs(n - p - q))],
                         [str(between - 1), str(between + 3)])
            if len(dis) < 3:
                continue
            return _finish(rng, "Ranking and order", "ranking_order", "ranking:between", stem, str(between), dis, sol)
        n = rng.randint(20, 50)
        p, q = rng.randint(3, n - 3), rng.randint(3, n - 3)
        r = n - q + 1
        if r == p or r < 1:
            continue
        stem = (f"In a row, {name1} is {_ord(p)} from the left and {name2} is {_ord(q)} from the right. When they "
                f"interchange their positions, {name1} becomes {_ord(r)} from the left. How many people are there in "
                "the row?")
        sol = f"{name1}'s new place is {name2}'s old place: {r} from the left and {q} from the right, so {r} + {q} − 1 = {n}."
        dis = _pick3(rng, str(n), [str(n + 1), str(p + q - 1), str(r + p - 1)], [str(n - 1), str(n + 2)])
        if len(dis) < 3:
            continue
        return _finish(rng, "Ranking and order", "ranking_order", "ranking:interchange", stem, str(n), dis, sol)
    raise RuntimeError("ranking: no item")


_DIRS = ["North", "East", "South", "West"]
_VEC = {"North": (0, 1), "East": (1, 0), "South": (0, -1), "West": (-1, 0)}


def _compass(dx: int, dy: int) -> str:
    ns = "North" if dy > 0 else "South" if dy < 0 else ""
    ew = "East" if dx > 0 else "West" if dx < 0 else ""
    return f"{ns}-{ew}" if ns and ew else ns or ew


def direction_sense(rng: random.Random, difficulty: str) -> FigureItem:
    triples = [(3, 4, 5), (6, 8, 10), (5, 12, 13), (8, 15, 17), (9, 12, 15), (12, 16, 20)]
    name = rng.choice(MALE + FEMALE)
    pron = "he" if name in MALE else "she"
    for _ in range(400):
        a, b, c = rng.choice(triples)
        dx, dy = (a, b) if rng.random() < 0.5 else (b, a)
        dx *= rng.choice([1, -1])
        dy *= rng.choice([1, -1])
        legs = 4 if difficulty != "hard" else 5
        # alternate horizontal and vertical legs whose sums give (dx, dy)
        start_h = rng.random() < 0.5
        nh = (legs + (1 if start_h else 0)) // 2
        nv = legs - nh
        hs = [rng.choice([-1, 1]) * rng.randint(2, 15) for _ in range(nh - 1)]
        hs.append(dx - sum(hs))
        vs = [rng.choice([-1, 1]) * rng.randint(2, 15) for _ in range(nv - 1)]
        vs.append(dy - sum(vs))
        if any(h == 0 or abs(h) > 25 for h in hs + vs):
            continue
        seq = []
        hi, vi = iter(hs), iter(vs)
        for i in range(legs):
            horiz = (i % 2 == 0) == start_h
            v = next(hi) if horiz else next(vi)
            seq.append((("East" if v > 0 else "West") if horiz else ("North" if v > 0 else "South"), abs(v)))
        unit = rng.choice(["m", "km"])
        if difficulty == "easy":
            parts = [f"{d} {unit} towards {dr}" for dr, d in seq]
            walk = f"{name} walks " + ", then ".join(parts[:-1]) + f" and finally {parts[-1]}"
        else:
            parts = [f"{seq[0][1]} {unit} towards {seq[0][0]}"]
            for (p, _), (dr, d) in zip(seq, seq[1:]):
                turn = "right" if (_DIRS.index(dr) - _DIRS.index(p)) % 4 == 1 else "left"
                parts.append(f"turns {turn} and walks {d} {unit}")
            walk = f"{name} walks " + ", ".join(parts[:-1]) + f", then {parts[-1]}"
        ans = f"{c} {unit}, {_compass(dx, dy)}"
        wrong_dir = [_compass(-dx, dy), _compass(dx, -dy), _compass(-dx, -dy)]
        total = sum(d for _, d in seq)
        dis = _pick3(rng, ans, [f"{c} {unit}, {wrong_dir[0]}", f"{abs(dx) + abs(dy)} {unit}, {_compass(dx, dy)}",
                                f"{c} {unit}, {wrong_dir[2]}"], [f"{total} {unit}, {_compass(dx, dy)}",
                                                                  f"{c} {unit}, {wrong_dir[1]}"])
        if len(dis) < 3:
            continue
        stem = f"{walk}. How far and in which direction is {pron} now from the starting point?"
        sol = (f"Net displacement: {abs(dx)} {unit} {'East' if dx > 0 else 'West'} and {abs(dy)} {unit} "
               f"{'North' if dy > 0 else 'South'}; distance = $\\sqrt{{{abs(dx)}^2 + {abs(dy)}^2}} = {c}$ {unit}, "
               f"towards the {_compass(dx, dy)}.")
        return _finish(rng, "Direction sense", "direction_sense", f"direction:{'compass' if difficulty == 'easy' else 'turns'}{legs}",
                       stem, ans, dis, sol)
    raise RuntimeError("direction: no item")


_DAYS = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"]


def clock_calendar(rng: random.Random, difficulty: str) -> FigureItem:
    form = rng.choice({"easy": ["angle", "calendar"], "medium": ["angle", "mirror", "calendar"],
                       "hard": ["gain", "calendar_years", "angle"]}[difficulty])
    for _ in range(300):
        if form == "angle":
            h, m = rng.randint(1, 12), rng.choice(range(2, 60, 2) if difficulty != "easy" else range(5, 60, 5))
            raw = abs(30 * h - 5.5 * m)
            ang = min(raw, 360 - raw)
            if ang == 0 or ang == 180:
                continue
            fmt = lambda v: f"{v:g}°"
            naive = abs(30 * h - 6 * m)
            naive = min(naive, 360 - naive)
            dis = _pick3(rng, fmt(ang), [fmt(naive), fmt(360 - ang), fmt(abs(ang - 15))],
                         [fmt(ang + 5), fmt(ang + 10), fmt(abs(ang - 5))])
            if len(dis) < 3:
                continue
            stem = f"What is the angle between the hour hand and the minute hand of a clock at {h}:{m:02d}?"
            sol = f"Angle = |30 × {h} − 5.5 × {m}| = {raw:g}°, so the smaller angle is {ang:g}°."
            return _finish(rng, "Clock and calendar", "clock_calendar", "clock:angle", stem, fmt(ang), dis, sol)
        if form == "mirror":
            h, m = rng.randint(1, 11), rng.randint(1, 59)
            tot = (11 * 60 + 60) - (h * 60 + m)
            rh, rm = divmod(tot, 60)
            rh = rh if rh else 12
            ans = f"{rh}:{rm:02d}"
            dis = _pick3(rng, ans, [f"{12 - h}:{m:02d}", f"{rh}:{(60 - rm) % 60:02d}", f"{(rh % 12) + 1}:{rm:02d}"],
                         [f"{rh}:{(rm + 5) % 60:02d}"])
            if len(dis) < 3:
                continue
            stem = (f"The reflection of a clock in a plane mirror shows the time {h}:{m:02d}. What is the actual time?")
            sol = f"Actual time = 11:60 − {h}:{m:02d} = {ans}."
            return _finish(rng, "Clock and calendar", "clock_calendar", "clock:mirror", stem, ans, dis, sol)
        if form == "gain":
            g = rng.choice([2, 3, 4, 5, 6])
            start = rng.choice([6, 7, 8, 9])
            T = rng.choice([t for t in range(4, 15) if (t * (60 + g)) % 60 != 0
                            and start * 60 + t * (60 + g) < 23 * 60])
            shown_min = start * 60 + T * (60 + g)
            sh, sm = divmod(shown_min, 60)
            true_h = start + T

            def clk(hh, mm=0):
                hh %= 24
                return f"{(hh - 1) % 12 + 1}:{mm:02d} {'a.m.' if hh < 12 else 'p.m.'}"
            ans = clk(true_h)
            stem = (f"A clock gains {g} minutes every hour. It is set right at {clk(start)}. What is the correct time "
                    f"when the clock shows {clk(sh, sm)} the same day?")
            sol = (f"The clock runs {60 + g} minutes for every 60 true minutes. It has run {T * (60 + g)} minutes, so "
                   f"the true time elapsed is {T * (60 + g)} × 60/{60 + g} = {T * 60} minutes: {ans}.")
            dis = _pick3(rng, ans, [clk(sh, (sm - g) % 60) if sm >= g else clk(sh - 1, (sm - g) % 60),
                                    clk(true_h - 1), clk(true_h, 30)], [clk(true_h + 1)])
            if len(dis) < 3:
                continue
            return _finish(rng, "Clock and calendar", "clock_calendar", "clock:gain", stem, ans, dis, sol)
        # calendar
        y = rng.randint(2018, 2025)
        d1 = date(y, 1, 1) + timedelta(days=rng.randint(0, 364))
        if form == "calendar_years":
            d1 = date(rng.randint(2014, 2020), rng.choice([1, 3, 6, 8]), rng.choice([1, 15, 26]))
            d2 = date(d1.year + rng.randint(2, 5), d1.month, d1.day)
        else:
            d2 = d1 + timedelta(days=rng.randint(40, 300))
        ans = _DAYS[d2.weekday()]
        wd = d2.weekday()
        dis = [_DAYS[(wd + k) % 7] for k in (1, -1, 2)]
        fmt = lambda d: f"{d.day} {d.strftime('%B')} {d.year}"
        stem = f"If {fmt(d1)} was a {_DAYS[d1.weekday()]}, what day of the week was {fmt(d2)}?"
        diff = (d2 - d1).days
        sol = f"{fmt(d1)} to {fmt(d2)} is {diff} days = {diff // 7} weeks and {diff % 7} odd days, so the day is {ans}."
        return _finish(rng, "Clock and calendar", "clock_calendar", f"calendar:{form}", stem, ans, dis, sol)
    raise RuntimeError("clock_calendar: no item")


def cube_cutting(rng: random.Random, difficulty: str) -> FigureItem:
    for _ in range(100):
        if difficulty == "hard":
            a, b, c = sorted(rng.sample(range(3, 8), 3), reverse=True)
        else:
            a = b = c = rng.randint(3, 6)
        counts = {
            "three": 8,
            "two": 4 * ((a - 2) + (b - 2) + (c - 2)),
            "one": 2 * ((a - 2) * (b - 2) + (b - 2) * (c - 2) + (a - 2) * (c - 2)),
            "none": (a - 2) * (b - 2) * (c - 2),
        }
        ask = rng.choice(["two", "one", "none"] if difficulty != "easy" else ["two", "one", "three"])
        ans = counts[ask]
        words = {"three": "exactly three faces", "two": "exactly two faces", "one": "exactly one face",
                 "none": "no face"}
        if a == b == c:
            stem = (f"A cube painted on all its faces is cut into {a ** 3} identical smaller cubes. How many of the "
                    f"smaller cubes have {words[ask]} painted?")
        else:
            stem = (f"A cuboid of dimensions {a} cm × {b} cm × {c} cm is painted on all its faces and then cut into "
                    f"cubes of side 1 cm. How many of these cubes have {words[ask]} painted?")
        dis = _pick3(rng, str(ans), [str(v) for k, v in counts.items() if k != ask], [str(ans + 4), str(ans + 8), str(abs(ans - 4))])
        if len(dis) < 3:
            continue
        sol = {"three": "Only the 8 corner cubes have three painted faces.",
               "two": f"Edge cubes (not corners): 4 × [({a}−2) + ({b}−2) + ({c}−2)] = {counts['two']}.",
               "one": f"Face-centre cubes: 2 × [({a}−2)({b}−2) + ({b}−2)({c}−2) + ({a}−2)({c}−2)] = {counts['one']}.",
               "none": f"Inner cubes: ({a}−2)({b}−2)({c}−2) = {counts['none']}."}[ask]
        return _finish(rng, "Cube and cuboid", "cube_cutting", f"cube_cutting:{'cuboid' if difficulty == 'hard' else 'cube'}-{ask}",
                       stem, str(ans), dis, sol)
    raise RuntimeError("cube_cutting: no item")


# --------------------------------------------------------------------------- classification (rule-based)
_PROPS = {
    "prime": lambda n: n > 1 and all(n % d for d in range(2, int(n ** 0.5) + 1)),
    "square": lambda n: int(round(n ** 0.5)) ** 2 == n,
    "cube": lambda n: round(n ** (1 / 3)) ** 3 == n,
    "even": lambda n: n % 2 == 0,
    "mult3": lambda n: n % 3 == 0, "mult4": lambda n: n % 4 == 0, "mult5": lambda n: n % 5 == 0,
    "mult7": lambda n: n % 7 == 0, "mult11": lambda n: n % 11 == 0,
    "sq_plus1": lambda n: n > 1 and int(round((n - 1) ** 0.5)) ** 2 == n - 1,
    "sq_minus1": lambda n: int(round((n + 1) ** 0.5)) ** 2 == n + 1,
    "cube_plus1": lambda n: n > 1 and round((n - 1) ** (1 / 3)) ** 3 == n - 1,
    "digit_sum9": lambda n: sum(map(int, str(n))) % 9 == 0,
}
_PROP_TEXT = {"prime": "prime numbers", "square": "perfect squares", "cube": "perfect cubes",
              "mult7": "multiples of 7", "mult11": "multiples of 11", "sq_plus1": "of the form $n^2 + 1$",
              "sq_minus1": "of the form $n^2 - 1$", "cube_plus1": "of the form $n^3 + 1$",
              "digit_sum9": "numbers whose digit sum is divisible by 9"}


def odd_group(rng: random.Random, difficulty: str) -> FigureItem:
    form = rng.choice({"easy": ["letters", "numbers"], "medium": ["letters", "pairs", "numbers"],
                       "hard": ["pairs", "letters", "numbers"]}[difficulty])
    for _ in range(600):
        if form == "letters":
            m = 3 if difficulty == "easy" else 4
            gaps = [rng.randint(1, 4) for _ in range(m - 1)]
            if difficulty == "easy":
                gaps = [gaps[0]] * (m - 1)

            def grp(s, g=gaps):
                out, x = [s], s
                for d in g:
                    x += d
                    out.append(x)
                return "".join(_L(v) for v in out)
            starts = rng.sample(range(0, 26 - sum(gaps) - 2), 4)
            groups = [grp(s) for s in starts]
            j = rng.randrange(m - 1) + 1
            bad_g = list(gaps)
            bad_g[j - 1] += rng.choice([1, -1]) if gaps[j - 1] > 1 else 1
            odd_i = rng.randrange(4)
            groups[odd_i] = grp(starts[odd_i], bad_g)
            if len(set(groups)) < 4:
                continue
            ans = groups[odd_i]
            dis = [g for i, g in enumerate(groups) if i != odd_i]
            stem = rng.choice(["Find the odd one out:", "Three of the following four letter groups are alike in a "
                               "certain way and one is different. Find the odd one."])
            sol = f"In the others the gaps between letters are {', '.join(f'+{g}' for g in gaps)}; {ans} breaks this."
            return _finish(rng, "Classification", "odd_one_out", "odd_group:letters", stem, ans, dis, sol)
        if form == "pairs":
            want = {"easy": (0, 1), "medium": (1, 2), "hard": (2, 3)}[difficulty]
            name = rng.choice([n for n, c in _NUM_FN_COST.items() if want[0] <= c <= want[1]])
            f = _NUM_FN[name]
            xs = rng.sample(range(2, 11), 4)
            ys = [f(x) for x in xs]
            odd_i = rng.randrange(4)
            ys[odd_i] += rng.choice([-2, -1, 1, 2])
            fits = {n: {i for i in range(4) if g(xs[i]) == ys[i]} for n, g in _NUM_FN.items()}
            if any(len(s) >= 3 and s != fits[name] for n, s in fits.items() if n != name):
                continue
            pairs = [f"{x} : {y}" for x, y in zip(xs, ys)]
            ans = pairs[odd_i]
            dis = [p for i, p in enumerate(pairs) if i != odd_i]
            stem = rng.choice(["Find the odd pair:", "Three of the following number pairs are related in the same way. "
                               "Find the pair that is different."])
            sol = f"In the other pairs, the second number is {_NUM_FN_TEXT[name]} where n is the first; {ans} does not fit."
            return _finish(rng, "Classification", "odd_one_out", f"odd_group:pairs:{name}", stem, ans, dis, sol)
        prop = rng.choice(list(_PROP_TEXT))
        hi = 200 if difficulty != "hard" else 400
        good = [n for n in range(10, hi) if _PROPS[prop](n)]
        bad = [n for n in range(10, hi) if not _PROPS[prop](n)]
        if len(good) < 3:
            continue
        nums = rng.sample(good, 3) + [rng.choice(bad)]
        odd = nums[3]
        ambiguous = False
        for q, fn in _PROPS.items():
            for val in (True, False):
                odd_ones = [n for n in nums if fn(n) != val]
                if len(odd_ones) == 1 and odd_ones[0] != odd:
                    ambiguous = True
        if ambiguous:
            continue
        ans = str(odd)
        dis = [str(n) for n in nums[:3]]
        stem = "Find the odd number out:"
        sol = f"All except {odd} are {_PROP_TEXT[prop]}."
        return _finish(rng, "Classification", "odd_one_out", f"odd_group:numbers:{prop}", stem, ans, dis, sol)
    raise RuntimeError("odd_group: no item")


# Options are short; generators printed in the paper's verbal-reasoning block.
TEXT_GENERATORS = {
    "lr_letter_coding": letter_coding,
    "lr_number_coding": number_coding,
    "lr_substitution_code": substitution_code,
    "lr_analogy": analogy,
    "lr_number_series": number_series,
    "lr_letter_series": letter_series,
    "lr_alnum_series": alnum_series,
    "lr_missing_number": missing_number,
    "lr_syllogism": syllogism,
    "lr_blood_relation": blood_relation,
    "lr_math_operations": math_operations,
    "lr_alphabet_test": alphabet_test,
    "lr_dictionary_order": dictionary_order,
    "lr_ranking": ranking,
    "lr_direction": direction_sense,
    "lr_clock_calendar": clock_calendar,
    "lr_cube_cutting": cube_cutting,
    "lr_odd_group": odd_group,
}

"""Reads a question for the Assistant: what it asks, and which of its words were not understood.

`nlq` turns the parts of a question into SQL. This module finds those parts in what people really type (months,
"excluding", "over $500K", misspelt names) and checks nothing was dropped: words with no effect are listed with the
answer, and words that would change the answer stop it, with questions that do work offered instead.
Questions the app has its own calculation for (promotions, forecast, alerts) go to `askpages`.
"""
from __future__ import annotations

import calendar
import difflib
import re
from datetime import date, timedelta

from . import askpages, company, nlq
from .nlq import NotUnderstood

MONTHS = {m.lower(): i for names in (calendar.month_name, calendar.month_abbr) for i, m in enumerate(names) if m} | {"sept": 9}
NUMBERS = {w: str(i) for i, w in enumerate("zero one two three four five six seven eight nine ten eleven twelve thirteen".split())}
SYNONYMS = {"pricing": "price", "turnover": "sales", "takings": "sales", "doing": "sales", "performing": "sales", "performance": "sales"}
M = r"(jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|june?|july?|aug(?:ust)?|sept?(?:ember)?|oct(?:ober)?|nov(?:ember)?|dec(?:ember)?)"
DAY = rf"\b{M}\b\.?(?:,?\s+(?:of\s+)?(20\d\d)\b)?"
YOY = re.compile(r"\b(?:vs\.?|versus|than|against|compared (?:to|with)|on|from|over) (?:last year|the year before|(?:a )?year ago|a year earlier|the previous year)\b")
OTHER_PERIOD = re.compile(r"\b(?:vs\.?|versus|than|against|compared (?:to|with)|from) (?:the )?(?:last|previous|prior) (?:\d+ )?(?:quarter|month|week|period)s?\b"
                          r"|\bcompar\w+\b.*\b(?:with|to) (?:the )?(?:last|previous|prior) (?:quarter|month|week|period)\b")
# Words that change an answer. Any that is left over once a question has been read means it wasn't read right.
STOPPERS = set("""excluding exclude except without not no never other apart outside minus over above under below exceeding least between before after since until till
    during quarter quarters month months year years day days daily today yesterday tomorrow hour hourly date weekend next future summer winter spring autumn fall christmas easter thanksgiving
    holiday holidays halloween ramadan average avg mean median typical ratio correlation forecast predict""".split()) | set(MONTHS) - {"may"}
MORE_PLAIN = set("""show us our we i i'm im it's its thanks thank hi hello hey ok okay want need know see look looking find let lets help best worst good bad well better worse
    retail market whole category bread products company business also too very really currently right recent recently within across among through into onto while
    if but so because why versus vs. rank ranked ranking list table chart number numbers figure figures data total sum combined together respectively
    may might should would will shall like than then average-priced percent percentage pct proportion season free new fresh old big small food foods store stores super
    brand brands had having being got get gets getting made make makes making did done use using used whats what's who's hows how's which whose biggest top leading
    monthly perform performs performed grow growing growth selling order sorted sort highest lowest compare compares comparing trend trends trending split broken breakdown break per each""".split())
OPS = {"over": ">", "above": ">", "more than": ">", "greater than": ">", "exceeding": ">", "at least": ">=", ">": ">", ">=": ">=",
       "under": "<", "below": "<", "less than": "<", "fewer than": "<", "at most": "<=", "<": "<", "<=": "<="}
LONGEST = 500                                         # characters in a question
LIMIT = re.compile(r"(?:\b(over|above|more than|greater than|exceeding|at least|under|below|less than|fewer than|at most)|([<>]=?))\s*(\$)?\s*(\d[\d,]*(?:\.\d+)?)\s*"
                   r"(k|m|thousand|million)?\b\s*(%|percent\b|points?\b|units?\b|weeks?\b|dollars?\b)?")
KEYWORDS = {k for kws, _e, _l in nlq.METRICS for k in kws if len(k) > 3} | {k for kws, _d in nlq.DIMS for k in kws}
KNOWN = (nlq.PLAIN_WORDS | MORE_PLAIN | KEYWORDS | {k + "s" for k in KEYWORDS}) - STOPPERS
RANKS = re.compile(r"\b(best|worst|highest|lowest|biggest|largest|smallest|top|bottom|most|least|peak|strongest|weakest)\b")
COMPARES = re.compile(r"\b(vs\.?|versus|compared?|comparing|against|between|or)\b")
MARK = r"@[a-z]+@"                                   # a name found in the question, out of the way of every other rule


def _shift(year: int, month: int, by: int) -> tuple[int, int]:
    n = year * 12 + month - 1 + by
    return n // 12, n % 12 + 1


def _months(first: tuple[int, int], last: tuple[int, int]) -> dict:
    return {"kind": "range", "start": date(*first, 1).isoformat(),
            "end": date(*last, calendar.monthrange(*last)[1]).isoformat()}


def _time(text: str, first: date, last: date) -> tuple[dict | None, str]:
    """A month, quarter or run of months, and the text without it. 'last 13 weeks' and '2026' are left to nlq.parse."""
    def y_of(month: int, year: str | None) -> int:
        return int(year) if year else last.year - (month > last.month)     # with no year, the latest one that has happened
    out = None
    now = (last.year, last.month)
    if m := (re.search(rf"\b(?:between|from)\s+{DAY}\s*(?:and|to|until|till|through|-|–)\s*{DAY}", text)
             or re.search(rf"{DAY}\s*(?:to|until|till|through|-|–)\s*{DAY}", text)):
        a, b = MONTHS[m[1]], MONTHS[m[3]]
        yb = y_of(b, m[4] or m[2])
        out = _months((int(m[2]) if m[2] else yb - (a > b), a), (yb, b))
    elif m := re.search(rf"\bsince\s+{DAY}", text):
        a = MONTHS[m[1]]
        out = {**_months((y_of(a, m[2]), a), now), "end": last.isoformat()}
    elif m := re.search(r"\b(?:q([1-4])|(first|second|third|fourth) quarter)(?:\s+(?:of\s+)?(20\d\d))?\b", text):
        k = int(m[1]) if m[1] else ["first", "second", "third", "fourth"].index(m[2]) + 1
        y = y_of(3 * k - 2, m[3])
        out = _months((y, 3 * k - 2), (y, 3 * k))
    elif m := re.search(r"\b(last|previous|this|current) (month|quarter)\b", text):
        back = m[1] in ("last", "previous")
        size = 3 if m[2] == "quarter" else 1
        start = _shift(now[0], (now[1] - 1) // size * size + 1, -size if back else 0)
        out = _months(start, _shift(*start, size - 1))
    elif m := re.search(r"\b(?:last|past|latest|previous) (\d+) (month|quarter|year)s?\b", text):
        weeks = round(int(m[1]) * {"month": 52 / 12, "quarter": 13, "year": 52}[m[2]])
        out = {"kind": "weeks", "n": max(1, weeks)}
    elif m := re.search(r"\b(this year|year to date|ytd|so far this year)\b", text):
        out = {"kind": "year", "y": last.year}
    elif m := re.search(r"\b(?:last|previous) year\b", text):
        out = {"kind": "year", "y": last.year - 1}
    elif m := re.search(r"\bpast year\b", text):
        out = {"kind": "weeks", "n": 52}
    elif m := (re.search(rf"\b(?:in|during|for|of)\s+{DAY}(?!\s*\d)", text) or re.search(rf"\b{M}\s+(20\d\d)\b", text)
               or re.search(r"\b" + M.replace("|may|", "|") + r"\b()(?!\s*\d)", text)
               or re.search(r"\b(may) (?=sales|units|share|promo|price)()", text)):
        a = MONTHS[m[1]]
        y = y_of(a, m[2])
        out = _months((y, a), (y, a))
    if out is None:
        return None, text
    if out["kind"] == "range":
        a, b = date.fromisoformat(out["start"]), date.fromisoformat(out["end"])
        if b < first or a > last:
            raise NotUnderstood(f"The data covers weeks ending {first:%B %Y} to {last:%B %Y}, so there is nothing for {nlq.span(out)}.")
        if a < first or b > last:                                         # say what is really covered
            out = {"kind": "range", "start": max(a, first).isoformat(), "end": min(b, last).isoformat()}
    return out, text[:m.start()] + " " + text[m.end():]


def _limit(text: str, slots: dict, prior: str | None) -> str:
    """'over $500K', 'under 20%': kept as a floor or ceiling on the measure."""
    m = LIMIT.search(text)
    if not m:
        return text
    op, dollar, unit = m[1] or m[2], m[3], (m[6] or "").rstrip("s")
    rest = text[:m.start()] + " " + text[m.end():]
    metric = nlq._metric(rest) or prior
    if unit == "week" and metric != "promo_weeks":
        return text[:m.start()] + f" last {m[4]} weeks " + text[m.end():] if op == "over" else text
    n = float(m[4].replace(",", "")) * {"k": 1e3, "thousand": 1e3, "m": 1e6, "million": 1e6}.get(m[5], 1)
    kind = "money" if dollar or unit == "dollar" else "percent" if unit in ("%", "percent", "point") else unit
    fits = {"money": ("dollars", "avg_price"), "percent": ("dollar_share_pct", "avg_pct_acv", "promo_share_pct"), "unit": ("units",),
            "week": ("promo_weeks",), "": tuple(nlq.LABEL_WORDS)}[kind]
    if slots.get("metric") in fits:
        metric = slots["metric"]
    elif metric is None or (kind == "unit"):
        metric = {"money": "avg_price" if n < 100 else "dollars", "percent": "dollar_share_pct", "unit": "units"}.get(kind)
    if metric not in fits or n >= 1e15:
        return text                                                       # the words stay, and stop the answer
    slots["over"] = {"op": OPS[op], "n": n}
    if metric != prior:
        slots["metric"] = metric
    return rest


def _pattern(name: str) -> re.Pattern:
    """The name as a whole, with or without a plural s on each word."""
    words = [re.escape(w[:-1] if len(w) > 3 and w.endswith("s") else w) + ("s?" if len(w) > 3 else "") for w in re.split(r"[\s-]+", name.lower()) if w]
    return re.compile(r"(?<!\w)" + r"[\s-]+".join(words) + r"(?!\w)")


class _Names:
    """Finds the data's own names in a question and replaces each with a mark."""
    def __init__(self, vocab: dict):
        self.all = sorted(((v, f) for f in nlq.FIELDS for v in vocab.get(f, [])), key=lambda x: -len(x[0]))
        self.words: dict[str, list[tuple[str, str]]] = {}
        for v, f in self.all:
            for w in re.findall(r"[^\W\d_]{4,}", v.lower()):
                self.words.setdefault(w.rstrip("s"), []).append((v, f))
        self.marks: dict[str, list[tuple[str, str]]] = {}

    def mark(self, hits: list[tuple[str, str]]) -> str:
        n, code = len(self.marks), ""
        while True:
            code, n = chr(97 + n % 26) + code, n // 26 - 1
            if n < 0:
                break
        self.marks[f"@{code}@"] = hits
        return f" @{code}@ "

    def spell(self, text: str) -> tuple[str, list[str]]:
        """Close misspellings of a name or a measure, put right."""
        fixed = []
        def one(m):
            w = m[0]
            if w in KNOWN or w in STOPPERS or w in askpages.WORDS or w in SYNONYMS or w.rstrip("s") in self.words or w in ("yoy", *NUMBERS):
                return w
            if nlq.UP.search(w) or nlq.DOWN.search(w):
                return w
            near = difflib.get_close_matches(w, [*self.words, *KEYWORDS], 1, 0.8)
            if not near:
                return w
            fixed.append(f"{w} as {near[0]}")
            return near[0]
        return re.sub(r"(?<![\w@'])[^\W\d_]{5,}(?![\w@'])", one, text), fixed

    def whole(self, text: str, question: str) -> str:
        for v, f in self.all:
            low = v.lower()
            if low[:3] not in text:                                        # most names, in a big catalogue
                continue
            if len(low) <= 3 or low in KNOWN or low in STOPPERS:           # the province ON, a brand called Best
                if v in question:
                    text = re.sub(rf"(?<!\w){re.escape(low)}(?!\w)", lambda _m: self.mark([(v, f)]), text)
            else:
                text = _pattern(v).sub(lambda _m: self.mark([(v, f)]), text)
        return text

    def parts(self, text: str) -> str:
        """'Northway' for Northway Grocers; 'buns' for every kind of bun."""
        def one(m):
            w = m[0].rstrip("s")
            if m[0] in KNOWN or m[0] in STOPPERS or m[0] in askpages.WORDS or w not in self.words:
                return m[0]
            field = min((f for _v, f in self.words[w]), key=nlq.FIELDS.index)
            return self.mark([(v, f) for v, f in self.words[w] if f == field])
        return re.sub(r"(?<![\w@])[^\W\d_]{4,}(?![\w@])", one, text)

    def take(self, text: str) -> dict:
        out: dict[str, list[str]] = {}
        for code in re.findall(MARK, text):
            for v, f in self.marks[code]:
                if v not in out.setdefault(f, []):
                    out[f].append(v)
        return {f: sorted(vs) for f, vs in out.items()}


def _dims(text: str, follow_up: bool) -> list[str]:
    """Every breakdown asked for: 'by brand and region', 'which product ... in each region', 'monthly'."""
    word = {k: d for kws, d in nlq.DIMS for k in kws} | {"months": "month", "month": "month", "weeks": "week_ending", "provinces": "region", "categories": "segment"}
    found = []
    for m in re.finditer(r"\bby ((?:(?:the|each|every) )?\w+(?:\s*(?:,|and|&|by|per)\s*(?:by |the |each )*\w+)*)", text):
        found += [(m.start() + i, word[w]) for i, w in enumerate(re.findall(r"\w+", m[1])) if w in word]
    cues = r"per|each|every" if follow_up else r"per|each|every|which|what|who|best|worst|biggest|largest|smallest|top(?: \d+)?|bottom(?: \d+)?|lowest(?: \d+)?|highest(?: \d+)?"
    for m in re.finditer(rf"\b(?:{cues}) (\w+)", text):
        if m[1] in word and not re.match(r"every ", m[0]) or m[1] in word and not follow_up:
            found.append((m.start(), word[m[1]]))
    for pat, d in ((r"\b(weekly|week by week|over time|trends?)\b", "week_ending"), (r"\b(monthly|month by month)\b", "month")):
        if m := re.search(pat, text):
            found.append((10_000 + m.start(), d))
    return list(dict.fromkeys(d for _i, d in sorted(found)))


def _tidy(question: str, names: _Names) -> tuple[str, list[str]]:
    """The question in plain lower case with its names marked, and the spellings put right."""
    text = " " + re.sub(r"[’`]", "'", question.lower()).replace("@", " ") + " "
    text = re.sub(rf"(?<!\w){re.escape(company.settings()['name'].lower())}(?!\w)", " our ", text)
    text = names.whole(text, question)                                    # names spelt right first, so they are never "corrected"
    text, spelled = names.spell(text)
    text = names.parts(names.whole(text, question) if spelled else text)
    text = re.sub(r"'s\b", "", text)
    text = re.sub(r"\b(show|give|tell|let) us\b", " ", text)
    text = YOY.sub(" yoy ", text)
    text = re.sub(r"\b(4|four)[ -]week(ly)? periods?\b", "period", text)
    text = re.sub(r"\b(?:sales|dollars|price|revenue) per unit\b", "price", text)
    text = re.sub(rf"\b({'|'.join(NUMBERS)})(?= (?:weeks?|months?|quarters?|years?|products?|brands?|retailers?)\b)", lambda m: NUMBERS[m[1]], text)
    return text, spelled


def read(question: str, prior: dict, vocab: dict) -> dict:
    """{slots, topic, text, ignored, stopped, spelled, follow_up} for a question."""
    if len(question) > LONGEST:
        raise NotUnderstood(f"That is too long for me. Ask one thing at a time, in under {LONGEST} characters.")
    first, last = vocab["weeks"]
    names = _Names(vocab)
    text, spelled = _tidy(question, names)
    topic = askpages.topic(text)
    follow_up = bool(prior) and not topic
    slots: dict = {}
    if OTHER_PERIOD.search(text):
        raise NotUnderstood("I can compare with the same weeks a year earlier, but not with another period.")

    def leave_out(m):
        slots.setdefault("exclude", {}).update(names.take(m[0]))
        return " "
    text = re.sub(rf"\b(?:excluding|exclude|except(?: for| in| at)?|without|other than|apart from|outside(?: of)?|minus|(?:everything|everywhere|everyone|all) but|but not|not)"
                  rf"(?: (?:including|counting|in|at|for|the|tagged|products))*\s+{MARK}(?:\s*(?:,|and|or|&|nor|in|at)*\s*{MARK})*", leave_out, text)
    if re.search(r"(%|percent\w*|proportion|share|how much) .*\b(on|from|during|in) (a )?(promo\w*|deals?)\b", text):
        slots["metric"] = "promo_share_pct"
        text = re.sub(r"\bshare of\b", " ", text)
    if topic == "forecast":
        slots["ahead"], text = askpages.ahead(text)
    named = "metric" in slots
    text = _limit(text, slots, prior.get("metric") if follow_up else None)
    when, text = _time(text, first, last)
    for w, s in SYNONYMS.items():
        if not (s == "sales" and (nlq._metric(text) or topic)):           # 'sales performance' is one measure
            text = re.sub(rf"\b{w}\b", s, text)

    return _parts(text, names.take(text), slots, when, named, topic, follow_up, prior, vocab) | {"spelled": spelled}


def _parts(text: str, found: dict, slots: dict, when: dict | None, named: bool, topic: str | None, follow_up: bool, prior: dict, vocab: dict) -> dict:
    """The rest of the question: its measure, breakdowns and names, whether it follows on, and what was left over."""
    last = vocab["weeks"][1]
    plain = re.sub(MARK, " ", text)
    ranked = RANKS.search(plain)
    compares = COMPARES.search(plain)
    # a whole question, though it names no measure: sales is meant. "By retailer" after an answer is a follow-up.
    bare = nlq._metric(plain) is None and not named
    dims = _dims(plain, False)
    asks = re.search(r"\b(which|what|who|best|worst)\b", plain) and dims or compares and any(len(v) > 1 for v in found.values()) and not prior
    fresh = not follow_up or not nlq.FOLLOW_UP_CUE.search(plain.strip()) and bool(not bare or asks)
    if fresh and prior.get("metric") and slots.get("over") and "metric" not in slots:
        slots["metric"] = prior["metric"]
    follow_up = not fresh
    dims = _dims(plain, follow_up)
    parsed = nlq.parse(plain, follow_up, {"year": vocab["year"]})
    if follow_up and re.match(r"\s*(and|also|plus) by\b", plain):
        parsed["add"] = True
    if follow_up and any(k in ("which", "what") for k in plain.split()) and not dims:
        parsed.pop("dim", None)
    adverb = None
    if "change" in parsed and dims and dims[-1] in nlq.TIME_DIMS and not re.search(r"\b(by|per|each|which|what|best|worst) (?:the )?(?:week|month|period)", plain):
        dims, adverb = dims[:-1], re.search(r"\b(weekly|monthly|trends?|over time|(?:week by week|month by month))\b", plain)[0]
        parsed.pop("dim", None)                                             # 'weekly sales drop': a change has no week-by-week form
    slots = {**parsed, **slots}
    if when:
        slots["time"] = when
    if found:
        slots["filters"] = found
    if dims:
        slots["dim"] = dims[0]
        if len(dims) == 2:
            slots["dim2"] = dims[1]
        elif len(dims) > 2:
            raise NotUnderstood("I can break an answer down two ways at most.")
    several = next((f for f in ("brand", "banner", "region", "segment") if len(found.get(f, [])) > 1), None)
    if follow_up and several and compares and not dims:
        slots["dim"] = several
    if not follow_up:
        if several and not dims:
            slots["dim"] = several                                        # 'Quebec vs Ontario' compares the two
        elif several and compares and several != slots.get("dim") and "dim2" not in slots:
            slots["dim2"] = several
        if bare and "change" not in slots and not topic and (asks or dims and (ranked or found)):
            slots.setdefault("metric", "dollars")
    others = [b for b in found.get("brand", []) if b not in company.profile()["our_brands"]]
    if slots.get("ours") and others and compares:                         # 'our price vs Sunfield'
        del slots["ours"]
        slots["filters"]["brand"] = sorted({*found["brand"], *company.profile()["our_brands"]})
        if "brand" not in dims and "dim2" not in slots:
            slots["dim2" if dims else "dim"] = "brand"
    if slots.get("dim") in nlq.TIME_DIMS and ranked and not follow_up:
        if ranked[1] in ("worst", "weakest", "smallest"):
            slots["low"] = True
            slots.pop("change", None)
        slots["rank"] = True
        slots.setdefault("top", 5)
    y = (slots.get("time") or {}).get("y")
    if y == last.year and nlq._compares(slots):                           # 'up or down this year': against the same weeks last year
        slots["time"] = {"kind": "range", "start": date(y, 1, 1).isoformat(), "end": last.isoformat()}

    ignored, stopped = _left(plain, topic, slots)
    return {"slots": slots, "topic": topic, "text": plain, "ignored": ignored + [adverb] * bool(adverb), "stopped": stopped,
            "follow_up": follow_up, "why": bool(re.search(r"\bwhy\b", plain))}


def _left(text: str, topic: str | None, slots: dict) -> tuple[list[str], list[str]]:
    """Words nothing was made of: (harmless, meaning-changing)."""
    t = re.sub(r"\b(?:last|latest|past|top|bottom|lowest)\s+\d+(?:\s+weeks?)?\b", " ", text)
    if (slots.get("time") or {}).get("kind") == "year":
        t = re.sub(rf"\b{slots['time']['y']}\b", " ", t, count=1)
    if slots.get("dim") in nlq.TIME_DIMS or slots.get("dim2") in nlq.TIME_DIMS:
        t = re.sub(r"\bmonths?\b", " ", t)
    if re.search(r"\bprices?\b|\bpriced\b|\bacv\b|\bdistribution\b", t):
        t = re.sub(r"\b(average|avg|mean)\b", " ", t)
    t = nlq.LOW.sub(" ", nlq.UP.sub(" ", nlq.DOWN.sub(" ", t)))
    t = re.sub(r"%\s*(?=acv)|\bpercent (?=of)|%\s*(?=of)|\bno longer\b|\bnot sure\b|\ball (?:weeks|time|years?|regions?)\b", " ", t)
    metric = [k for kws, _e, _l in nlq.METRICS for k in kws]
    ignored, stopped = [], []
    for w in re.findall(r"[^\W_][\w'-]*|[=<>%]", t):
        if w in KNOWN or topic and w in askpages.WORDS or any(w.startswith(k) for k in metric):
            continue
        (stopped if w in STOPPERS or re.search(r"\d", w) or w in "=<>%" else ignored).append(w)
    if re.search(r"\bhow many (?:different )?(?!units|weeks|dollars|promo)", text) and topic != "stores":
        stopped.insert(0, "how many")
    return list(dict.fromkeys(ignored)), list(dict.fromkeys(stopped))


def headline(slots: dict, rows: list[dict], why: bool = False) -> str:
    """The answer in one plain sentence."""
    if not rows:
        return "Nothing in the data matches that."
    label = slots["metric"]
    dims = [slots.get("dim") or "brand", *([slots["dim2"]] if slots.get("dim2") else [])]
    say = lambda v: nlq.say(label, v)                                      # noqa: E731
    def name(r):
        return ", ".join(f"week ending {r[d]}" if d == "week_ending" else f"{date.fromisoformat(r[d] + '-01'):%B %Y}" if d == "month"
                         else f"4-week period {r[d]}" if d == "period_4wk" else str(r[d]) for d in dims)
    cap = lambda s: s[:1].upper() + s[1:]                                  # noqa: E731
    adds = label in ("dollars", "units") and not slots.get("top") and not slots.get("over") and len(rows) < 500
    if nlq._compares(slots):
        r, down = rows[0], slots["change"] == "down"
        if len(rows) == 1 and None not in (r["change"], r["year_ago"], r[label]):
            return f"{name(r)} {'fell' if r['change'] < 0 else 'grew' if r['change'] else 'stayed the same'}: {say(r['year_ago'])} a year earlier, {say(r[label])} now."
        moved = r["change"] is not None and (r["change"] < 0 if down else r["change"] > 0)
        out = (f"{name(r)} {'fell' if down else 'grew'} the most: from {say(r['year_ago'])} to {say(r[label])}." if moved and None not in (r["year_ago"], r[label])
               else f"Nothing {'fell' if down else 'grew'} on a year earlier.")
        if adds and len(rows) > 1 and (was := sum(x["year_ago"] for x in rows)):
            now = sum(x[label] for x in rows)
            out += f" Together: {say(now)} against {say(was)} a year earlier ({100 * (now / was - 1):+.1f}%)."
        return out + (" This shows what moved most, not the cause." if why else "")
    known = [r for r in rows if r[label] is not None]
    if not known:
        return "Nothing in the data matches that."
    if len(known) == 1:
        return cap(f"{name(known[0])}: {say(known[0][label])}.")
    hi, lo = max(known, key=lambda r: r[label]), min(known, key=lambda r: r[label])
    out = (cap(f"{name(lo)} is lowest at {say(lo[label])}.") if slots.get("low") else cap(f"{name(hi)} is highest at {say(hi[label])}.")
           + (f" The lowest is {name(lo)} at {say(lo[label])}." if dims[0] in nlq.TIME_DIMS and not slots.get("rank") else ""))
    return out + (f" All {len(rows)} rows add up to {say(sum(r[label] for r in known))}." if adds else "")


def answer(question: str, prior: dict, vocab: dict) -> dict:
    """Answer a question, or raise NotUnderstood with questions that can be answered."""
    r: dict = {"slots": {}, "text": question.lower(), "topic": None}
    try:
        r = read(question, prior, vocab)
        slots = r["slots"]
        if r["stopped"]:
            raise NotUnderstood("I couldn't work out " + ", ".join(f"“{w}”" for w in r["stopped"][:3]) + " in that question.")
        out = {"question": question, "how": "", "sql": "", "context": {}, "follow_up": r["follow_up"], "ignored": r["ignored"], "spelled": r["spelled"]}
        if r["topic"]:
            return {**out, **askpages.answer(r["topic"], r["text"], slots)}
        if r["follow_up"]:
            if not slots:
                raise NotUnderstood("I couldn't work out what to change in the last answer.")
            if "change" in slots and "dim" not in slots and prior.get("dim") in nlq.TIME_DIMS:
                prior = {k: v for k, v in prior.items() if k not in ("dim", "dim2", "rank", "top")}      # 'is it falling', after the best weeks
            slots = nlq.merge(prior, slots)
        if not slots.get("metric"):
            raise NotUnderstood("I couldn't work that out.")
        sql, how = nlq.build(slots)
    except NotUnderstood as e:
        raise NotUnderstood(e.message, askpages.suggest(question, r["slots"], vocab)) from None
    safe = nlq.guard(sql)
    df = nlq.run_limited(safe, 500)
    rows = nlq._records(df)
    return {**out, "sql": safe, "how": how, "columns": list(df.columns), "rows": rows, "row_count": len(rows), "context": slots,
            "understood": nlq.describe(slots), "answer": headline(slots, rows, r["why"])}

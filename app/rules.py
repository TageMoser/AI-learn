"""Rule-based structuring: a free fallback for the LLM.

It turns a transcript (English or Swedish) into the same WorkOrderExtraction
the LLM returns, using keyword lists and number parsing. It is used when there
is no API key, when the LLM returns something invalid, and as the baseline in
the catch-rate script, so we can see what the LLM actually buys us.
"""
from __future__ import annotations

import re

from . import config
from .catalog import PRICE, PRICE_ITEMS, REFRIGERANTS
from .models import WorkOrderExtraction

NUM = {"one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7, "eight": 8, "nine": 9, "ten": 10,
       "eleven": 11, "twelve": 12, "fifteen": 15, "eighteen": 18, "twenty": 20, "thirty": 30,
       "en": 1, "ett": 1, "två": 2, "tre": 3, "fyra": 4, "fem": 5, "sex": 6, "sju": 7, "åtta": 8, "nio": 9,
       "tio": 10, "elva": 11, "tolv": 12, "femton": 15, "arton": 18, "tjugo": 20, "trettio": 30}
_NUMBER = rf"(\d+(?:[.,]\d+)?|{'|'.join(NUM)})"
_HALF = r"(\s+(?:and\s+a\s+half|och\s+(?:en|ett)\s+halv[t]?))?"
_HOUR = r"(?:hours|hour|hrs|timmar|timme|tim\b|h\b)"


def _num(tok: str) -> float:
    tok = tok.lower()
    return float(NUM[tok]) if tok in NUM else float(tok.replace(",", "."))


def hours_in(sentence: str) -> float:
    s = sentence.lower()
    # "took eight hours, no wait, nine": people correct themselves, the last figure counts
    fix = list(re.finditer(r"\bno wait\b|\bsorry\b|\bnej vänta\b|\bförlåt\b", s))
    if fix and re.search(rf"{_HOUR}|\d|{'|'.join(NUM)}", s[fix[-1].end():]):
        tail = s[fix[-1].end():]
        if not re.search(_HOUR, tail) and re.search(_HOUR, s):
            tail += " hours"                            # "...no wait, three and a half"
        s = tail
    if re.search(r"half an hour|halvtimme|\ben\s+halv\s+timme\b", s) and not re.search(r"och en halv timme", s):
        return 0.5
    if re.search(r"\ban hour and a half\b", s):
        return 1.5
    m = re.search(rf"\b{_NUMBER}{_HALF}\s*{_HOUR}", s)
    if m:
        return _num(m.group(1)) + (0.5 if m.group(2) else 0.0)
    if config.PARSE_CLOCK:
        span = clock_span(s)
        if span:
            return span
    return 1.0 if re.search(r"\ban hour\b", s) else 0.0


# ---- clock times: "from quarter past eight to half eleven", "kom dit 7.30, åkte runt ett"
_CLOCK_WORD = r"(?:\d{1,2}|" + "|".join(k for k, v in NUM.items() if v <= 12) + r")"
_TIME = re.compile(
    r"\b(?:(\d{1,2})[:.](\d{2})(?!\d)"                                   # 8:15, 8.15
    rf"|(quarter past|quarter to|half|kvart över|kvart i|halv)\s+({_CLOCK_WORD})\b"
    rf"|(?:from|till|to|until|around|runt|dit|arrived|left|at|kl)\s+({_CLOCK_WORD})\b(?!\s*(?:bar|kilo|kg|hours|timm|liter|litre|percent|procent|grader|degrees)))",
    re.IGNORECASE)
_SPAN_CUE = re.compile(r"\b(from|till|until|to|left|arrived|got there|från|kom dit|åkte|mellan|between)\b", re.IGNORECASE)


def _clock(m: re.Match) -> float | None:
    if m.group(1):
        h, mi = int(m.group(1)), int(m.group(2))
        return h + mi / 60 if h <= 23 and mi < 60 else None
    if m.group(3):
        word, n = m.group(3).lower(), m.group(4).lower()
        h = int(n) if n.isdigit() else NUM[n]
        if word in ("quarter past", "kvart över"):
            return h + 0.25
        if word in ("quarter to", "kvart i"):
            return h - 0.25
        # "half ten" is 10:30 in British English; Swedish "halv elva" is also 10:30
        return h + 0.5 if word == "half" else h - 0.5
    n = m.group(5).lower()
    return float(int(n) if n.isdigit() else NUM[n])


def clock_span(sentence: str) -> float:
    """Hours between two clock times in one sentence, rounded up to the half hour. 0 if none."""
    if not _SPAN_CUE.search(sentence):
        return 0.0
    times = [t for t in (_clock(m) for m in _TIME.finditer(sentence)) if t is not None]
    if len(times) != 2:
        return 0.0
    a, b = times
    if a < 6:
        a += 12                                       # work starts in the morning
    if b <= a:
        b += 12                                       # "half eight to one": one in the afternoon
    d = b - a
    return min(-(-d * 2 // 1) / 2, 14.0) if 0 < d <= 14 else 0.0


def qty_before(sentence: str, unit_words: str) -> float | None:
    m = re.search(rf"\b{_NUMBER}{_HALF}\s*(?:{unit_words})\b", sentence.lower())
    if not m:
        return None
    return _num(m.group(1)) + (0.5 if m.group(2) else 0.0)


_BROKEN = re.compile(r"dead|fail|seized|broke|haveri|skurit|sönder|trasig")


_FAULT = re.compile(r"alarm|larm|call[- ]?out|called out|utryckning|jour|trip|pressure|tryck|pressostat|reset|återställ|"
                    r"contactor|kontaktor|fault|fel\b|down\b|stopp|stood still|not running|wouldn't start|restart|omstart|"
                    r"error|breaker|fuse|säkring|panick|urgent|akut|emergency|tempera|warm|varm|thaw|iced|ice |frost|is ")


def classify(text: str) -> str:
    t = text.lower()
    has = lambda *words: any(w in t for w in words)
    # Any clause that names the compressor as broken or replaced (but is not
    # about its contactor) makes this a compressor job, however it is phrased.
    for clause in re.split(r"[.!?]\s+", t):
        # "broken" must be said of the compressor: "compressor fine, fan failed" is not a compressor job.
        near = re.search(r"(?:compressor|kompressor)\w*((?:\W+\w+){0,4})", clause)
        if near and not re.search(r"contactor|kontaktor", clause) and \
                (_BROKEN.search(near.group(1)) or re.search(r"(?:replac|new|swapped|changed|bytte|ny)\w*\W+(?:\w+\W+)?(?:the\W+)?(?:compressor|kompressor)", clause)):
            return "compressor"
    if has("replaced the compressor", "new compressor", "compressor failure", "compressor had seized",
           "bytte kompressorn", "ny kompressor", "kompressorhaveri", "kompressorn hade skurit"):
        return "compressor"
    if has("preventive", "annual service", "förebyggande", "årsservice"):
        return "preventive"
    if has("leak search", "found a leak", "the leak", "leaking", "läcksök", "läckage", "läckan", "läcka ", "läckte"):
        return "leak_search"
    if has("superheat", "poor cooling", "expansion valve", "överhettning", "kyleffekt", "expansionsventil"):
        return "exp_valve"
    if has("fan motor", "evaporator fan", "fläktmotor", "förångarfläkt", "fläkten"):
        return "fan_motor"
    if has("sensor", "defrost", "givare", "avfrostning"):
        return "sensor"
    # A call-out is a fault someone reported. A note with none of these words
    # ("changed their cooling vent thing") is not one: call it a service visit
    # and ask nothing, instead of guessing and asking about out-of-hours work.
    return "alarm" if _FAULT.search(t) else "other"


# ---- trade slang. Written from how engineers talk, not from the generator's
# lists; VOCAB=unseen in data/generate.py checks that it carries beyond them.
# Each entry: code -> regexes on the lower-cased clause.
_SLANG = {
    "LSPR": [r"snoop", r"bubble[- ]?test", r"soap spray", r"såpsprej", r"såpspray", r"bubbeltest", r"läcksökspray"],
    "KVAV": [r"\bn2\b", r"\bofn\b", r"\bnitro\b", r"kvävgas", r"kväve"],
    "LOD": [r"\btorch\b", r"hard[- ]?sold", r"hårdlöd", r"\blött\b", r"brazing rod", r"brännaren"],
    "RENG": [r"\bfoam", r"coil wash", r"skumm"],
    "FILT": [r"dr[iy]er core", r"\bdryer\b", r"torkkärna", r"\bny tork\b", r"\btorken\b"],
    "TXV": [r"\btev\b", r"\btx[- ]?valve", r"\btx-ventil", r"termostatiska"],
    "EXV": [r"\beev\b", r"\bakv\b", r"electronic valve", r"elektronisk ventil"],
    "HPV": [r"\bccmt\b", r"\bhp[- ]valve", r"\bhp-ventil"],
    "FMOT": [r"\bec[- ]motor", r"(?:swapped|replaced|changed|new)\s+(?:the\s+)?fan\b", r"bytte fläkten", r"\bny fläkt\b"],
    "KOMP": [r"(?:swapped|replaced|changed out|changed|new)\s+(?:the\s+)?(?:comp|compressor)\b", r"bytte kompen",
             r"bytte kompressorn", r"ny kompressor"],
    "KONT": [r"\bk1\b", r"\bk1:an\b"],
    "PRESS": [r"\b[hl]p[- ]switch", r"\b[hl]p-press", r"pressostat"],
    "MAGV": [r"coil on the .{0,25}valve", r"spolen på .{0,20}ventil"],
    "TRG": [r"pressure (?:sensor|transmitter)", r"trycksensor", r"tryckgivar", r"transmitter"],
    "VXV": [r"4-way", r"four-way", r"fyrvägs"],
    "CIRK": [r"grundfos", r"\bwilo\b", r"circ(?:ulation)? pump", r"cirk(?:ulations)?pump"],
    "POE": [r"emkarate"],
    "GIV": [r"\bprobes?\b", r"\bntc\b", r"proben", r"probarna"],
}
_JOUR = re.compile(r"out[- ]of[- ]hours|night call|in the night|evening (?:job|call)|jourutryck|kvällsjobb|på natten|\bjour\b")
_FILL_VERB = re.compile(r"topped up|charged|filled|put .{0,20}\bin\b|added|fyllde|laddade|påfyllning|hällde")
_ASIDE = re.compile(r"other unit|worth a look|sounds (?:rough|bad)|need to order|almost empty|in the van|"
                    r"andra aggregatet|låter illa|värt att titta|måste beställa|nästan slut|i bilen")


def _slang_hits(low: str) -> dict[str, float]:
    out: dict[str, float] = {}
    for code, pats in _SLANG.items():
        for pat in pats:
            m = re.search(pat, low)
            if m and not any(n in low[: m.start()][-25:] for n in _NEGATED):
                out[code] = 1
                break
    if "TRG" in out:
        out.pop("GIV", None)
    return out


_NEXT_START = ("if ", "suggest", "recommend", "check ", "no remarks", "return visit", "follow",
               "om det", "föreslår", "återbesök", "håller den inte", "kommer larmet", "kolla ", "inga anmärkningar", "om isbildningen")
_NEXT_ANY = ("should ", "needs to be planned", "bör ")
_DEPOT = ("depot", "waste oil", "scrap", "depå", "spillolj", "skrot")
_NEGATED = ("no ", "not ", "without ", "didn't ", "inte ", "ingen ", "inget ", "utan ")
_REPLACED = re.compile(r"replac|new |fitted|installed|swapped|changed|put in|bytt|ny |nya |nytt |monter|satte i")


# Speech-to-text (and people typing on a phone) often give one long run-on
# sentence. Everything below works sentence by sentence, so a run-on note used
# to lose its hours and materials: one "should" made the whole note a "next
# step". When a note has hardly any full stops, we cut it before the words
# that usually start a new clause. Generic trade verbs, not the generator's phrases.
_NOT_AFTER = "".join(rf"(?<!\b{w})" for w in ['left', 'that', 'so i', 'and i', 'replaced', 'fitted', 'installed', 'checked', 'swapped', 'changed', 'got', 'in', 'on', 'at', 'of', 'with', 'from', 'to', 'for', 'and'])   # never start a clause right after these
_CLAUSE_START = re.compile(_NOT_AFTER + r"\s+(?=(?:" + "|".join([
    r"replaced (?!it\b)", r"fitted", r"installed", r"topped up", r"filled", r"pressure[- ]tested", r"re-?brazed", r"brazed",
    r"cleaned", r"washed", r"sprayed", r"used", r"went over", r"went through", r"found", r"on site for", r"it came to",
    r"it was", r"and then", r"then", r"left (?!around|at|about|\d)", r"got there", r"was there", r"took", r"put", r"charged",
    r"gave", r"swapped", r"changed", r"didn't", r"did not", r"no (?!remarks|wait)", r"eh", r"right", r"okay", r"check",
    r"next service", r"around", r"evening job", r"normal working", r"leak spray can", r"box temperature",
    r"(?:\d+(?:[.,]\d+)?|" + "|".join(k for k in NUM if k not in ("en", "ett")) + r")(?: and a half)? hours? of work",
    r"the \w+(?: \w+){0,6}? (?:is|was|sounds|had|has|looks|looked|are|were|should)", r"oil sample",
    r"dropped", r"adjusted", r"checked", r"reset", r"suggest", r"recommend", r"if", r"no remarks", r"return visit",
    r"bytte", r"satte", r"monterade", r"fyllde", r"tryckprovade", r"lödde", r"rengjorde", r"tvättade", r"sprejade",
    r"använde", r"gick över", r"hittade", r"var på plats", r"det blev", r"sen", r"lämnade", r"åkte", r"totalt",
    r"justerade", r"kontrollerade", r"återställde", r"föreslår", r"om", r"inga anmärkningar", r"återbesök"]) + r")\b)",
    re.IGNORECASE)


_NEG_START = re.compile(r"\s+(?=(?:no (?!remarks|wait|\w+ (?:run|trip)\b)|didn't|did not|inte|ingen|inget)\b)", re.IGNORECASE)   # a "no ..." always opens its own clause


def sentences_of(text: str) -> list[str]:
    text = text.strip()
    parts = [s.strip() for s in re.split(r"(?<=[.!?])\s+", text) if s.strip()]
    if len(text.split()) > 20 * len(parts):                # fewer than one full stop per 20 words
        parts = [c.strip(" ,") for p in parts for c in _CLAUSE_START.split(p) if c.strip(" ,")]
        parts = [c.strip(" ,") for p in parts for c in _NEG_START.split(p) if c.strip(" ,")]
    # "three hours, plus half an hour at the depot": hours in a depot sentence
    # count as depot time, so give the depot its own clause.
    out = []
    for p in parts:
        low = p.lower()
        if any(w in low for w in _DEPOT) and len(re.findall(_HOUR, low)) > 1:
            out += [c.strip() for c in re.split(r",\s+", p) if c.strip()]
        else:
            out.append(p)
    return out


def extract(text: str) -> WorkOrderExtraction:
    sentences = sentences_of(text)
    labour, depot, materials, done, nxt = 0.0, 0.0, {}, [], []
    for s in sentences:
        low = s.lower()
        h = hours_in(s)
        if low.startswith(_NEXT_START):
            nxt.append(s)
            continue                                    # a suggestion is not something that was done
        cut = min((low.find(c) for c in _NEXT_ANY if c in low), default=-1)
        if cut >= 0:                                    # "...and should be replaced soon": keep the part before
            nxt.append(s)
            s, low = s[:cut].strip(), low[:cut].strip()
            if not s:
                continue
            h = hours_in(s)
        if config.PARSE_ASIDES and _ASIDE.search(low):
            # an aside about another unit or the van is not work done: drop that clause only
            parts = re.split(r",\s+(?:and then\s+|och sen\s+)?|\s+and then\s+|\s+och sen\s+", s)
            keep = [c for c in parts if not _ASIDE.search(c.lower())]
            nxt += [c for c in parts if _ASIDE.search(c.lower())]
            s = ", ".join(keep).strip()
            low = s.lower()
            if not s:
                continue
            h = hours_in(s)
        if any(w in low for w in _DEPOT):
            if config.PARSE_SLANG and re.search(r"\bno depot|ingen depå|inte till depå", low):
                continue
            depot = max(depot, h or 0.5)                # hours in a depot sentence are depot time
        elif h:
            labour = max(labour, h)
        done.append(s)
        for item in PRICE_ITEMS:
            if item.category in ("labour", "travel", "depot", "fee"):
                continue
            hit = next((w for w in item.spoken if re.search(rf"(?<!\d){re.escape(w)}", low)), None)
            if not hit:
                continue
            if any(n in low[: low.find(hit)][-25:] for n in _NEGATED):
                continue
            if item.category == "part" and not _REPLACED.search(low):
                continue                                # "adjusted the valve" is not a replacement
            if item.category == "part" and item.code == "GIV" and re.search(r"pressure sens|trycksens|tryckgiv", low):
                continue                                # a pressure sensor is a transmitter, not a temperature sensor
            if item.code in REFRIGERANTS:
                q = qty_before(s, "kilos|kilo|kg|litres|liters|liter" if config.PARSE_SLANG else "kilos|kilo|kg")
                if q is None:
                    continue                            # naming the refrigerant is not the same as filling it
                materials[item.code] = q
            elif item.code == "POE":
                materials[item.code] = qty_before(s, "litres|liters|litre|liter|l") or 1
            elif item.code == "TXV" and "EXV" in materials:
                continue
            elif item.code == "EXV":
                materials.pop("TXV", None)
                materials["EXV"] = 1
            elif item.code == "GIV":
                materials["GIV"] = qty_before(s, "sensors|givare") or 1
            else:
                materials[item.code] = 1
        if config.PARSE_SLANG:
            for code, q in _slang_hits(low).items():
                if code == "POE":
                    materials.setdefault("POE", qty_before(s, "litres|liters|litre|liter|l") or 1)
                    continue
                if code in PRICE and PRICE[code].category == "part" and not _REPLACED.search(low) and code != "TRG":
                    continue
                if code == "TRG" and not _REPLACED.search(low):
                    continue
                if code == "EXV":
                    materials.pop("TXV", None)
                if code == "TXV" and "EXV" in materials:
                    continue
                materials.setdefault(code, q)
            if "POE" not in materials and re.search(r"\boil\b|olja", low) and _FILL_VERB.search(low + " ") and \
                    not re.search(r"waste oil|spillolj|oil level|oljenivå|oil sample|oljeprov", low):
                materials["POE"] = qty_before(s, "litres|liters|litre|liter|l") or 1
            if not any(c in materials for c in REFRIGERANTS) and _FILL_VERB.search(low) and \
                    not any(n in low for n in _NEGATED[:4]):
                q = qty_before(s, "kilos|kilo|kg") or (re.search(r"\bgas\b|refrigerant|köldmedi", low) and
                                                         qty_before(s, "litres|liters|liter"))
                if q and not re.search(r"\boil\b|olja|emkarate", low):
                    materials["REF"] = q                # refrigerant not named: the plant's own (pipeline)
            if _JOUR.search(low):
                materials["JOUR"] = 1
    return WorkOrderExtraction(
        job_type=classify(text), work_done=" ".join(done), labour_hours=labour, depot_hours=depot,
        materials=[{"code": c, "qty": q} for c, q in materials.items() if c in PRICE or c == "REF"], next_step=" ".join(nxt))


# ---- follow-ups without a language model (demo mode, budget used up, model down).
# Only for notes that fit no known job type: there the similar-jobs check has
# nothing to go on, so a few trade rules of thumb stand in. Same table in static/engine.js.
_HINTS = [
    (r"\bvent\b|ventilation|\bfans?\b|fläkt", ["FMOT", "KONT"]),
    (r"leak|läck", ["LSPR", "KVAV"]),
    (r"valve|ventil\b|ventilen", ["LOD", "KVAV", "FILT"]),
    (r"compressor|kompressor", ["POE", "FILT", "KONT"]),
    (r"clean|wash|rengj|tvätt", ["RENG"]),
    (r"sensor|givare|probe", ["GIV"]),
]
_HINT_WHY = "Usually needed for this kind of work"
_CLARIFY = "Which parts or materials did you use? Name them and I'll add them."


def suggest(text: str, job_type: str, materials: list[dict]) -> tuple[list[dict], str]:
    """(likely items to ask about, an open question), for a note the rules could not place."""
    if job_type != "other":
        return [], ""
    low, out = text.lower(), []
    for pat, codes in _HINTS:
        if re.search(pat, low):
            out += [{"code": c, "question": "", "why": _HINT_WHY} for c in codes if c not in [o["code"] for o in out]]
    return out[:4], ("" if materials else _CLARIFY)

"""Rule-based structuring: a free fallback for the LLM.

It turns a transcript (English or Swedish) into the same WorkOrderExtraction
the LLM returns, using keyword lists and number parsing. It is used when there
is no API key, when the LLM returns something invalid, and as the baseline in
the catch-rate script, so we can see what the LLM actually buys us.
"""
from __future__ import annotations

import re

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
    if re.search(r"half an hour|halvtimme|\ben\s+halv\s+timme\b", s) and not re.search(r"och en halv timme", s):
        return 0.5
    if re.search(r"\ban hour and a half\b", s):
        return 1.5
    m = re.search(rf"\b{_NUMBER}{_HALF}\s*{_HOUR}", s)
    if m:
        return _num(m.group(1)) + (0.5 if m.group(2) else 0.0)
    return 1.0 if re.search(r"\ban hour\b", s) else 0.0


def qty_before(sentence: str, unit_words: str) -> float | None:
    m = re.search(rf"\b{_NUMBER}{_HALF}\s*(?:{unit_words})\b", sentence.lower())
    if not m:
        return None
    return _num(m.group(1)) + (0.5 if m.group(2) else 0.0)


_BROKEN = re.compile(r"dead|fail|seized|broke|haveri|skurit|sönder|trasig")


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
    return "alarm"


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
_CLAUSE_START = re.compile(r"\s+(?=(?:" + "|".join([
    r"replaced", r"fitted", r"installed", r"topped up", r"filled", r"pressure[- ]tested", r"re-?brazed", r"brazed",
    r"cleaned", r"washed", r"sprayed", r"used", r"went over", r"found", r"on site", r"it came to", r"then", r"left",
    r"dropped", r"adjusted", r"checked", r"reset", r"suggest", r"recommend", r"if", r"no remarks", r"return visit",
    r"bytte", r"satte", r"monterade", r"fyllde", r"tryckprovade", r"lödde", r"rengjorde", r"tvättade", r"sprejade",
    r"använde", r"gick över", r"hittade", r"var på plats", r"det blev", r"sen", r"lämnade", r"åkte", r"totalt",
    r"justerade", r"kontrollerade", r"återställde", r"föreslår", r"om", r"inga anmärkningar", r"återbesök"]) + r")\b)",
    re.IGNORECASE)


def sentences_of(text: str) -> list[str]:
    text = text.strip()
    parts = [s.strip() for s in re.split(r"(?<=[.!?])\s+", text) if s.strip()]
    if len(text.split()) > 20 * len(parts):                # fewer than one full stop per 20 words
        parts = [c.strip(" ,") for p in parts for c in _CLAUSE_START.split(p) if c.strip(" ,")]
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
        if any(w in low for w in _DEPOT):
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
            if item.code in REFRIGERANTS:
                q = qty_before(s, "kilos|kilo|kg")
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
    return WorkOrderExtraction(
        job_type=classify(text), work_done=" ".join(done), labour_hours=labour, depot_hours=depot,
        materials=[{"code": c, "qty": q} for c, q in materials.items() if c in PRICE], next_step=" ".join(nxt))

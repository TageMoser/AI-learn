"""Rule-based structuring: a free fallback for the LLM.

It turns a Swedish transcript into the same WorkOrderExtraction the LLM
returns, using keyword lists and number parsing. It is used when there is no
API key, when the LLM returns something invalid, and as the baseline in the
catch-rate script, so we can see what the LLM actually buys us.
"""
from __future__ import annotations

import re

from .catalog import PRICE, PRICE_ITEMS, REFRIGERANTS
from .models import WorkOrderExtraction

NUM = {"en": 1, "ett": 1, "två": 2, "tre": 3, "fyra": 4, "fem": 5, "sex": 6, "sju": 7, "åtta": 8, "nio": 9,
       "tio": 10, "elva": 11, "tolv": 12, "femton": 15, "arton": 18, "tjugo": 20, "trettio": 30}
_W = "|".join(NUM)
_NUMBER = rf"(\d+(?:[.,]\d+)?|{_W})"
_HALF = r"(\s+och\s+(?:en|ett)\s+halv[t]?)?"


def _num(tok: str) -> float:
    tok = tok.lower()
    return float(NUM[tok]) if tok in NUM else float(tok.replace(",", "."))


def hours_in(sentence: str) -> float:
    s = sentence.lower()
    m = re.search(rf"\b{_NUMBER}{_HALF}\s*(?:timmar|timme|tim\b|h\b)", s)
    if m:
        return _num(m.group(1)) + (0.5 if m.group(2) else 0.0)
    if re.search(r"halvtimme|\ben\s+halv\s+timme\b", s):
        return 0.5
    return 0.0


def qty_before(sentence: str, unit_words: str) -> float | None:
    m = re.search(rf"\b{_NUMBER}{_HALF}\s*(?:{unit_words})\b", sentence.lower())
    if not m:
        return None
    return _num(m.group(1)) + (0.5 if m.group(2) else 0.0)


def classify(text: str) -> str:
    t = text.lower()
    has = lambda *words: any(w in t for w in words)
    if has("bytte kompressorn", "ny kompressor", "kompressorhaveri", "kompressorbyte", "kompressorn hade skurit"):
        return "compressor"
    if has("förebyggande", "årsservice", "periodisk", "tillsyn"):
        return "preventive"
    if has("läcksök", "läckage", "läckan", "läcka ", "läckte"):
        return "leak_search"
    if has("överhettning", "kyleffekt", "expansionsventil"):
        return "exp_valve"
    if has("fläktmotor", "förångarfläkt", "fläkten"):
        return "fan_motor"
    if has("givare", "avfrostning"):
        return "sensor"
    return "alarm"


_NEXT_CUES = ("om det", "föreslår", "bör ", "behöver", "återbesök", "nästa", "håller den inte", "kommer larmet",
              "kolla ", "inga anmärkningar", "om isbildningen")
_NEGATED = ("inte ", "ingen ", "inget ", "utan ")


def extract(text: str) -> WorkOrderExtraction:
    sentences = [s.strip() for s in re.split(r"(?<=[.!?])\s+", text.strip()) if s.strip()]
    labour, depot, materials, done, nxt = 0.0, 0.0, {}, [], []
    for s in sentences:
        low = s.lower()
        is_depot = any(w in low for w in ("depå", "spillolj", "skrot"))
        is_next = low.startswith(_NEXT_CUES) or any(c in low for c in ("bör bytas", "bör planeras", "bör tas", "bör hålla"))
        h = hours_in(s)
        if is_depot:
            depot = max(depot, h or 0.5)
            done.append(s)
            continue
        if is_next:
            nxt.append(s)
            continue                                    # a suggestion is not something that was done
        if h:
            labour = max(labour, h)
        done.append(s)
        for item in PRICE_ITEMS:
            if item.category in ("labour", "travel", "depot", "fee") or not item.spoken_sv:
                continue
            hit = next((w for w in item.spoken_sv if re.search(rf"(?<!\d){re.escape(w)}", low)), None)
            if not hit:
                continue
            before = low[: low.find(hit)]
            if any(n in before[-25:] for n in _NEGATED):
                continue
            if item.code in REFRIGERANTS:
                q = qty_before(s, "kilo|kg")
                if q is None:
                    continue                            # naming the refrigerant is not the same as filling it
                materials[item.code] = q
            elif item.code == "POE":
                materials[item.code] = qty_before(s, "liter|l") or 1
            elif item.code == "TXV" and "EXV" in materials:
                continue
            elif item.code == "EXV":
                materials.pop("TXV", None)
                materials["EXV"] = 1
            elif item.code == "GIV":
                materials["GIV"] = qty_before(s, "givare") or 1
            elif item.code == "TXV" and not re.search(r"bytt|ny |nya |monter|satte i", low):
                continue                                # "adjusted the valve" is not a replacement
            else:
                materials[item.code] = 1
    return WorkOrderExtraction(
        job_type=classify(text), work_done_sv=" ".join(done), labour_hours=labour, depot_hours=depot,
        materials=[{"code": c, "qty": q} for c, q in materials.items() if c in PRICE], next_step_sv=" ".join(nxt))

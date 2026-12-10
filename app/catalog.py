"""The price list and the Swedish vocabulary around it.

One list feeds four things: the synthetic data generator, the rule-based
structuring fallback, the prompt for the LLM, and the vocabulary hint we give
the speech-to-text model so it spells refrigeration terms correctly.
"""
from __future__ import annotations

from .models import PriceItem

PRICE_ITEMS: list[PriceItem] = [
    # labour, travel, depot
    PriceItem(code="ARB", name_sv="Arbetstid kyltekniker", unit="tim", unit_price_sek=895, category="labour"),
    PriceItem(code="RESA", name_sv="Framkörning servicebil", unit="st", unit_price_sek=495, category="travel"),
    PriceItem(code="DEPA", name_sv="Depåtid, hantering av spillolja och skrot", unit="tim", unit_price_sek=895,
              category="depot", spoken_sv=["depå", "depån", "spillolja", "skrot", "skrotade", "återvinning"]),
    PriceItem(code="MILJ", name_sv="Miljöavgift avfall", unit="st", unit_price_sek=245, category="fee"),
    # consumables
    PriceItem(code="LSPR", name_sv="Läcksökningsspray", unit="st", unit_price_sek=189, category="material",
              spoken_sv=["läckspray", "läcksökningsspray", "läcksökarspray", "läcksprej"]),
    PriceItem(code="KVAV", name_sv="Kvävgas för tryckprovning", unit="st", unit_price_sek=350, category="material",
              spoken_sv=["kväve", "kvävgas", "tryckprova"]),
    PriceItem(code="LOD", name_sv="Lödmaterial silverlod", unit="st", unit_price_sek=210, category="material",
              spoken_sv=["lödde", "löda", "silverlod", "lödning", "lödmaterial"]),
    PriceItem(code="RENG", name_sv="Rengöringsmedel kondensor", unit="st", unit_price_sek=290, category="material",
              spoken_sv=["rengöringsmedel", "tvättade kondensorn", "rengjorde kondensorn"]),
    PriceItem(code="POE", name_sv="Kompressorolja POE", unit="liter", unit_price_sek=480, category="material",
              spoken_sv=["poe-olja", "kompressorolja", "ny olja", "liter olja"]),
    # refrigerants
    PriceItem(code="R449A", name_sv="Köldmedium R449A", unit="kg", unit_price_sek=1450, category="refrigerant",
              spoken_sv=["r449a", "r449", "449a", "449"]),
    PriceItem(code="R404A", name_sv="Köldmedium R404A (återvunnet)", unit="kg", unit_price_sek=1650, category="refrigerant",
              spoken_sv=["r404a", "r404", "404a", "404"]),
    PriceItem(code="R744", name_sv="Köldmedium R744 (koldioxid)", unit="kg", unit_price_sek=95, category="refrigerant",
              spoken_sv=["r744", "koldioxid", "co2", "744"]),
    PriceItem(code="R290", name_sv="Köldmedium R290 (propan)", unit="kg", unit_price_sek=420, category="refrigerant",
              spoken_sv=["r290", "propan", "290"]),
    # parts
    PriceItem(code="FILT", name_sv="Torkfilter", unit="st", unit_price_sek=640, category="part",
              spoken_sv=["torkfilter", "torkfiltret"]),
    PriceItem(code="TXV", name_sv="Termostatisk expansionsventil", unit="st", unit_price_sek=2450, category="part",
              spoken_sv=["termostatiska expansionsventilen", "termostatisk expansionsventil", "expansionsventilen", "expansionsventil"]),
    PriceItem(code="EXV", name_sv="Elektronisk expansionsventil", unit="st", unit_price_sek=4900, category="part",
              spoken_sv=["elektroniska expansionsventilen", "elektronisk expansionsventil"]),
    PriceItem(code="FMOT", name_sv="Fläktmotor förångare", unit="st", unit_price_sek=3200, category="part",
              spoken_sv=["fläktmotor", "fläktmotorn"]),
    PriceItem(code="GIV", name_sv="Temperaturgivare", unit="st", unit_price_sek=690, category="part",
              spoken_sv=["givare", "givaren", "temperaturgivare", "avfrostningsgivare"]),
    PriceItem(code="KOMP", name_sv="Kompressor semihermetisk", unit="st", unit_price_sek=38500, category="part",
              spoken_sv=["bytte kompressorn", "ny kompressor", "kompressorbyte"]),
    PriceItem(code="KONT", name_sv="Kontaktor", unit="st", unit_price_sek=980, category="part",
              spoken_sv=["kontaktor", "kontaktorn"]),
    PriceItem(code="PRESS", name_sv="Pressostat", unit="st", unit_price_sek=1850, category="part",
              spoken_sv=["pressostat", "pressostaten"]),
    PriceItem(code="MAGV", name_sv="Spole magnetventil", unit="st", unit_price_sek=1150, category="part",
              spoken_sv=["magnetventil", "magnetventilen"]),
]

PRICE: dict[str, PriceItem] = {p.code: p for p in PRICE_ITEMS}
REFRIGERANTS = [p.code for p in PRICE_ITEMS if p.category == "refrigerant"]

# Short Swedish names used when a check question is read out.
QUESTION_SV: dict[str, str] = {
    "LSPR": "Använde du läcksökningsspray?",
    "KVAV": "Tryckprovade du med kvävgas?",
    "LOD": "Lödde du något, så att lödmaterial ska med?",
    "RENG": "Använde du rengöringsmedel på kondensorn?",
    "POE": "Fyllde du på ny kompressorolja?",
    "FILT": "Bytte du torkfilter?",
    "TXV": "Bytte du expansionsventilen?",
    "EXV": "Bytte du den elektroniska expansionsventilen?",
    "FMOT": "Bytte du fläktmotorn?",
    "GIV": "Bytte du någon givare?",
    "KONT": "Bytte du kontaktorn?",
    "PRESS": "Bytte du pressostaten?",
    "MAGV": "Bytte du spolen på magnetventilen?",
    "DEPA": "Lade du tid på depån för spillolja eller skrot?",
    "REF": "Fyllde du på köldmedium?",
}

# Words the speech-to-text model should know how to spell.
STT_VOCAB_SV = (
    "Kyltekniker, arbetsorder. Läcksökning, läcksökningsspray, läckspray, kvävgas, tryckprovning, "
    "silverlod, köldmedium, R449A, R404A, R744, koldioxid, R290, propan, torkfilter, expansionsventil, "
    "termostatisk, elektronisk, överhettning, förångare, kondensor, kompressor, POE-olja, spillolja, "
    "depån, skrot, fläktmotor, temperaturgivare, avfrostning, kontaktor, pressostat, magnetventil, "
    "högtryckslarm, lågtryckslarm, sugledning, vätskeledning, kylmöbel, frysrum, kylrum."
)


def line_amount(code: str, qty: float) -> float:
    return round(PRICE[code].unit_price_sek * qty, 2)

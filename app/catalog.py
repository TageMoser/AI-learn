"""The price list and the vocabulary around it.

One list feeds four things: the synthetic data generator, the rule-based
structuring fallback, the prompt for the LLM, and the vocabulary hint we give
the speech-to-text model so it spells refrigeration terms correctly.

Names are English while we develop. `spoken` holds how engineers say each item
in English and in Swedish, so notes in either language are understood.
"""
from __future__ import annotations

from .models import PriceItem


def _p(code, name, unit, price, category, spoken=()):
    return PriceItem(code=code, name=name, unit=unit, unit_price_sek=price, category=category, spoken=list(spoken))


PRICE_ITEMS: list[PriceItem] = [
    # labour, travel, depot
    _p("ARB", "Labour, refrigeration engineer", "h", 895, "labour"),
    _p("RESA", "Call-out, service van", "pcs", 495, "travel"),
    _p("DEPA", "Depot time, waste oil and scrap", "h", 895, "depot",
       ["depot", "waste oil", "scrap", "depå", "depån", "spillolja", "skrot"]),
    _p("MILJ", "Waste disposal fee", "pcs", 245, "fee"),
    _p("JOUR", "Out-of-hours call-out surcharge", "pcs", 1650, "fee",
       ["out-of-hours", "out of hours", "night call", "jourutryckning", "jour"]),
    # consumables
    _p("LSPR", "Leak-detection spray", "pcs", 189, "material",
       ["leak spray", "leak-detection spray", "leak detection spray", "läckspray", "läcksökningsspray", "läcksprej"]),
    _p("KVAV", "Nitrogen for pressure test", "pcs", 350, "material",
       ["nitrogen", "pressure test", "pressure-test", "kväve", "kvävgas", "tryckprova"]),
    _p("LOD", "Brazing material, silver solder", "pcs", 210, "material",
       ["brazed", "braze", "brazing", "silver solder", "lödde", "löda", "silverlod", "lödning"]),
    _p("RENG", "Condenser cleaning agent", "pcs", 290, "material",
       ["cleaning agent", "coil cleaner", "rengöringsmedel"]),
    _p("POE", "Compressor oil POE", "l", 480, "material",
       ["poe oil", "compressor oil", "new oil", "poe-olja", "kompressorolja", "ny olja"]),
    # refrigerants
    _p("R449A", "Refrigerant R449A", "kg", 1450, "refrigerant", ["r449a", "r449", "449a", "449"]),
    _p("R404A", "Refrigerant R404A (reclaimed)", "kg", 1650, "refrigerant", ["r404a", "r404", "404a", "404"]),
    _p("R744", "Refrigerant R744 (CO2)", "kg", 95, "refrigerant", ["r744", "co2", "carbon dioxide", "koldioxid", "744"]),
    _p("R290", "Refrigerant R290 (propane)", "kg", 420, "refrigerant", ["r290", "propane", "propan", "290"]),
    _p("R410A", "Refrigerant R410A", "kg", 1250, "refrigerant", ["r410a", "r410", "410a", "410"]),
    _p("R717", "Refrigerant R717 (ammonia)", "kg", 85, "refrigerant", ["r717", "ammonia", "ammoniak", "717"]),
    # parts
    _p("FILT", "Filter drier", "pcs", 640, "part", ["filter drier", "filter dryer", "drier", "torkfilter"]),
    _p("TXV", "Thermostatic expansion valve", "pcs", 2450, "part",
       ["thermostatic expansion valve", "expansion valve", "tx valve", "txv", "termostatiska expansionsventilen",
        "expansionsventil"]),
    _p("EXV", "Electronic expansion valve", "pcs", 4900, "part",
       ["electronic expansion valve", "elektroniska expansionsventilen", "elektronisk expansionsventil"]),
    _p("FMOT", "Evaporator fan motor", "pcs", 3200, "part", ["fan motor", "fläktmotor"]),
    _p("GIV", "Temperature sensor", "pcs", 690, "part", ["sensor", "sensors", "givare", "givaren"]),
    _p("KOMP", "Compressor, semi-hermetic", "pcs", 38500, "part",
       ["replaced the compressor", "new compressor", "bytte kompressorn", "ny kompressor"]),
    _p("KONT", "Contactor", "pcs", 980, "part", ["contactor", "kontaktor"]),
    _p("PRESS", "Pressure switch", "pcs", 1850, "part", ["pressure switch", "pressostat"]),
    _p("MAGV", "Solenoid valve coil", "pcs", 1150, "part", ["solenoid", "magnetventil"]),
    # CO2 and heat-pump parts
    _p("HPV", "High-pressure valve, CO2 gas cooler", "pcs", 9800, "part",
       ["high-pressure valve", "high pressure valve", "högtrycksventil"]),
    _p("TRG", "Pressure transmitter", "pcs", 2350, "part", ["pressure transmitter", "tryckgivare", "tryckgivaren"]),
    _p("VXV", "Four-way reversing valve", "pcs", 3600, "part",
       ["four-way valve", "4-way valve", "reversing valve", "fyrvägsventil"]),
    _p("CIRK", "Circulation pump", "pcs", 4400, "part", ["circulation pump", "cirkulationspump"]),
]

PRICE: dict[str, PriceItem] = {p.code: p for p in PRICE_ITEMS}
REFRIGERANTS = [p.code for p in PRICE_ITEMS if p.category == "refrigerant"]

# The check question for each item. Kept short: it is read on a phone.
QUESTION: dict[str, str] = {
    "LSPR": "Did you use leak-detection spray?",
    "KVAV": "Did you pressure-test with nitrogen?",
    "LOD": "Did you braze anything?",
    "RENG": "Did you use cleaning agent on the condenser?",
    "POE": "Did you top up compressor oil?",
    "FILT": "Did you replace the filter drier?",
    "TXV": "Did you replace the expansion valve?",
    "EXV": "Did you replace the electronic expansion valve?",
    "FMOT": "Did you replace the fan motor?",
    "KOMP": "Did you replace the compressor?",
    "GIV": "Did you replace a sensor?",
    "KOMP": "Did you replace the compressor?",
    "KONT": "Did you replace the contactor?",
    "PRESS": "Did you replace the pressure switch?",
    "MAGV": "Did you replace the solenoid coil?",
    "DEPA": "Any depot time for waste oil or scrap?",
    "JOUR": "Was this an out-of-hours call-out?",
    "HPV": "Did you replace the high-pressure valve?",
    "TRG": "Did you replace a pressure transmitter?",
    "VXV": "Did you replace the four-way valve?",
    "CIRK": "Did you replace the circulation pump?",
    "REF": "Did you top up refrigerant?",
}

# Words the speech-to-text model should know how to spell (both languages).
STT_VOCAB = (
    "Refrigeration service work order. Leak search, leak-detection spray, nitrogen pressure test, silver solder, "
    "refrigerant, R449A, R404A, R744, CO2, R290, propane, R410A, R717, ammonia, high-pressure valve, gas cooler, "
    "pressure transmitter, four-way valve, circulation pump, filter drier, expansion valve, superheat, evaporator, "
    "condenser, compressor, POE oil, waste oil, depot, fan motor, defrost sensor, contactor, pressure switch, solenoid. "
    "Läcksökning, läckspray, kvävgas, silverlod, köldmedium, torkfilter, expansionsventil, överhettning, förångare, "
    "kondensor, kompressor, spillolja, depån, fläktmotor, givare, kontaktor, pressostat, magnetventil, "
    "högtrycksventil, gaskylare, tryckgivare, fyrvägsventil, cirkulationspump, ammoniak, jourutryckning."
)


def line_amount(code: str, qty: float) -> float:
    return round(PRICE[code].unit_price_sek * qty, 2)

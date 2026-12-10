"""Synthetic data generator, realistic edition.

Makes one fictional refrigeration service company: sites, plants, technicians,
300 past jobs with invoices, and 150 held-back jobs where we know exactly what
was done, what the engineer said, and what they left out.

Version 1 of this file wrote tidy, textbook notes that the rule parser had been
written against, so the eval measured the parser reading its own phrasebook.
This version tries to look like what a phone hears in a van after a job:

* Twelve technicians with stable habits: tidy, terse, rambling, heavy on
  jargon, telling time as clock times, and a second-language speaker who gets
  units wrong. Each customer mostly gets the same technician.
* Spoken noise: filler words, run-on sentences, self-corrections ("three hours,
  no wait, three and a half"), brand names and slang (Snoop, TEV, CCMT,
  Emkarate), speech-to-text errors ("contractor" for contactor, "depo"),
  distracting numbers (pressures, how long the unit had been off).
* More plant types: CO2 booster racks, plug-in propane cases, ground-source and
  air-to-water heat pumps, ammonia engine rooms, plus out-of-hours call-outs.
* Invoice patterns from real companies: service agreements that include
  consumables and travel, out-of-hours surcharges, a service manager who
  catches big misses more often than small ones and fewer in the summer rush,
  one subsidiary whose old system keeps no record of what the manager added,
  and some past jobs filed under the wrong job type.
* Decoys: things a similar job usually bills that were NOT billable here (not
  used, said not used, covered by a contract, not used on ammonia). A question
  about a decoy is a false question, so we can measure them.

Run:  python -m data.generate          (from the repo root)
Output: data/generated/*.json, committed, seeded, reproducible.
Every held-back note has an English version (what the app parses while we
develop) and a Swedish twin (for speech tests), side by side.

Nothing here is real customer data. Sites, firms and people are made up.
Prices are plausible Swedish list prices for 2026, not quotes from a supplier.
"""
from __future__ import annotations

import json
import os
import random
import re
from dataclasses import asdict, dataclass
from datetime import date, timedelta
from pathlib import Path

from app.catalog import PRICE, PRICE_ITEMS, REFRIGERANTS, line_amount
from app.models import HoldoutJob, InvoiceLine, PastJob, Plant, Site, Technician

SEED = int(os.getenv("DATA_SEED", "20261210"))   # another seed = a fresh test set
# VOCAB=unseen swaps every slang word and speech-to-text garble for a second
# list that the parser was never tuned on. Improvements to the parser must hold
# up there too, otherwise they only learned this file's phrasebook.
VOCAB = os.getenv("VOCAB", "dev")
# Switch realism features off one at a time to see what each costs, e.g.
#   REALISM_OFF=speech,nodiff python -m data.generate
# speech: every technician speaks like the tidy ones, no slang/garbling/clock times
# contract: no service agreements      nodiff: every past job shows manager edits
# manager: manager catches a flat 70%  mislabel: no misfiled past jobs   jour: no out-of-hours
OFF = {x for x in os.getenv("REALISM_OFF", "").split(",") if x}
TIDY = None   # set below
OUT = Path(__file__).parent / "generated"
N_HISTORY = 300
N_HOLDOUT = 150

# ---------------------------------------------------------------- technicians


@dataclass
class Habits:
    style: str           # tidy | terse | rambler | jargon | clock | l2
    forget: float        # multiplies the chance of leaving an item out
    filler: float        # chance a sentence starts with "eh", "så", ...
    jargon: float        # chance an item is named in slang, brand or shorthand
    slip: float          # chance a number is said wrong and corrected
    clock: float         # chance time is given as clock times, not hours
    negate: float        # chance of saying out loud that something was NOT used
    digits: float        # chance numbers come out of speech-to-text as digits
    stt: float           # chance a term is garbled by speech-to-text
    units: float         # chance of the wrong unit (litres of refrigerant)
    depot_forget: float  # multiplies the chance of forgetting depot time
    note: str = ""


TECHS = [
    ("Johan Lindqvist", Habits("tidy", 0.6, 0.05, 0.10, 0.00, 0.0, 0.2, 0.3, 0.05, 0.0, 0.6, "Careful, full sentences.")),
    ("Emil Sandberg", Habits("terse", 1.5, 0.00, 0.30, 0.00, 0.1, 0.0, 0.9, 0.10, 0.0, 1.6, "Ten words and done. Never mentions the depot.")),
    ("Sara Öhman", Habits("tidy", 0.8, 0.05, 0.15, 0.05, 0.0, 0.3, 0.9, 0.05, 0.0, 0.8, "Clear, says numbers as digits.")),
    ("Mattias Berglund", Habits("rambler", 1.1, 0.45, 0.25, 0.15, 0.2, 0.2, 0.4, 0.15, 0.05, 1.0, "Talks a lot, side stories, stray numbers.")),
    ("Oskar Nyström", Habits("jargon", 1.0, 0.15, 0.75, 0.05, 0.1, 0.1, 0.6, 0.10, 0.05, 1.0, "Brand names and shorthand: Snoop, TEV, Emkarate.")),
    ("Amir Haddad", Habits("clock", 0.9, 0.10, 0.20, 0.05, 0.85, 0.2, 0.5, 0.10, 0.0, 1.0, "Gives clock times, not hours.")),
    ("Linnea Forsberg", Habits("tidy", 0.7, 0.05, 0.10, 0.00, 0.1, 0.6, 0.5, 0.05, 0.0, 0.7, "Says what she did NOT do, too.")),
    ("Peter Hellström", Habits("rambler", 1.2, 0.40, 0.30, 0.40, 0.2, 0.1, 0.3, 0.20, 0.05, 1.2, "Rambles and corrects his own numbers.")),
    ("Jonas Ek", Habits("terse", 1.4, 0.05, 0.60, 0.05, 0.2, 0.0, 0.9, 0.10, 0.05, 1.5, "Terse and full of shorthand.")),
    ("Karin Wallin", Habits("tidy", 0.8, 0.05, 0.20, 0.05, 0.4, 0.3, 0.6, 0.05, 0.0, 0.9, "Tidy, sometimes clock times.")),
    ("Daniel Sjöberg", Habits("rambler", 1.0, 0.35, 0.30, 0.10, 0.1, 0.5, 0.4, 0.15, 0.05, 1.0, "Chatty, often says what was not needed.")),
    ("Marko Nieminen", Habits("l2", 1.1, 0.10, 0.30, 0.10, 0.2, 0.2, 0.7, 0.20, 0.40, 1.1, "Swedish is his second language; units slip.")),
]

# ---------------------------------------------------------------- the company

SITE_SEED = [
    # (name, customer, segment, city)
    ("Matbutiken Solna Centrum", "Matbutiken Sverige AB", "livsmedel", "Solna"),
    ("Matbutiken Hägersten", "Matbutiken Sverige AB", "livsmedel", "Stockholm"),
    ("Matbutiken Täby", "Matbutiken Sverige AB", "livsmedel", "Täby"),
    ("Matbutiken Västerås City", "Matbutiken Sverige AB", "livsmedel", "Västerås"),
    ("Matbutiken Eskilstuna", "Matbutiken Sverige AB", "livsmedel", "Eskilstuna"),
    ("Stormarknad Barkarby", "Norrlivs Stormarknad AB", "livsmedel", "Järfälla"),
    ("Stormarknad Erikslund", "Norrlivs Stormarknad AB", "livsmedel", "Västerås"),
    ("Stormarknad Bromma", "Norrlivs Stormarknad AB", "livsmedel", "Stockholm"),
    ("Närlivs Sundbyberg", "Närlivs Butiker AB", "livsmedel", "Sundbyberg"),
    ("Närlivs Enköping", "Närlivs Butiker AB", "livsmedel", "Enköping"),
    ("Närlivs Strängnäs", "Närlivs Butiker AB", "livsmedel", "Strängnäs"),
    ("Närlivs Upplands Väsby", "Närlivs Butiker AB", "livsmedel", "Upplands Väsby"),
    ("Saluhallen Uppsala", "Uppsala Saluhall AB", "livsmedel", "Uppsala"),
    ("Grossistlagret Årsta", "Mälarfrukt Grossist AB", "livsmedel", "Stockholm"),
    ("Kontorshus Kungsholmen 12", "Mälarstaden Fastigheter AB", "fastighet", "Stockholm"),
    ("Kontorshus Kista Entré", "Mälarstaden Fastigheter AB", "fastighet", "Kista"),
    ("Galleria Västerport", "Mälarstaden Fastigheter AB", "fastighet", "Västerås"),
    ("Bostadsrättsföreningen Ekbacken", "Brf Ekbacken", "fastighet", "Nacka"),
    ("Hotell Strandvik", "Strandvik Hotell AB", "fastighet", "Södertälje"),
    ("Vårdcentralen Tunaberg", "Region Fastigheter", "fastighet", "Uppsala"),
    ("Serverhall Kista Norra", "Nordnät Drift AB", "fastighet", "Kista"),
    ("Kontorshus Solna Strand", "Solna Strand Förvaltning AB", "fastighet", "Solna"),
    ("Simhallen Enköping", "Enköpings Kommunfastigheter", "fastighet", "Enköping"),
    ("Köpcentrum Tuna Park", "Tuna Park Förvaltning AB", "fastighet", "Eskilstuna"),
    ("Brf Lärkan", "Brf Lärkan", "fastighet", "Sollentuna"),
    ("Förskolan Solrosen", "Sollentuna Kommunfastigheter", "fastighet", "Sollentuna"),
    ("Datahall Borlänge Syd", "Dalnät Datacenter AB", "fastighet", "Borlänge"),
    ("Mejeriet Hallstahammar", "Mälardalens Mejeri AB", "industri", "Hallstahammar"),
    ("Bageriet Kungsängen", "Stenugnsbagarn AB", "industri", "Kungsängen"),
    ("Charkfabriken Köping", "Köpings Chark AB", "industri", "Köping"),
    ("Fryslagret Jordbro", "Nordfrys Logistik AB", "industri", "Haninge"),
    ("Bryggeriet Arboga", "Arboga Bryggeri AB", "industri", "Arboga"),
    ("Plastindustrin Fagersta", "Fagersta Polymer AB", "industri", "Fagersta"),
    ("Läkemedelslagret Strängnäs", "Mälarpharma AB", "industri", "Strängnäs"),
    ("Fiskgrossisten Årsta", "Skärgårdsfisk AB", "industri", "Stockholm"),
    ("Glassfabriken Sala", "Sala Glass AB", "industri", "Sala"),
    ("Tryckeriet Bålsta", "Bålsta Grafiska AB", "industri", "Bålsta"),
]

# Customers with a service agreement: consumables and travel are included in
# the agreement fee, so leak spray, cleaning agent and call-out are not billed.
CONTRACT_CUSTOMERS = {"Matbutiken Sverige AB", "Mälarstaden Fastigheter AB", "Nordfrys Logistik AB"}
CONTRACT_COVERS = {"LSPR", "RENG", "RESA"}
# One subsidiary still runs an old system: its export has the final invoice but
# not the engineer's work order, so we cannot see what the manager added.
NO_DIFF_CITIES = {"Västerås", "Eskilstuna", "Köping", "Arboga", "Hallstahammar", "Fagersta", "Sala"}

PLANTS_BY_SEGMENT = {  # (English name, Swedish name, possible refrigerants)
    "livsmedel": [("Dairy cooler unit", "Kylaggregat mejerikyl", ["R449A", "R744", "R744"]),
                  ("Freezer unit, frozen aisles", "Frysaggregat frysgondoler", ["R449A", "R744", "R404A"]),
                  ("Deli display case", "Kylmöbel chark", ["R290", "R449A"]),
                  ("Cold room, fruit and veg", "Kylrum frukt och grönt", ["R449A", "R744"]),
                  ("CO2 booster rack", "Kylcentral CO2 transkritisk", ["R744"]),
                  ("Plug-in display cases", "Pluginmöbler", ["R290"])],
    "fastighet": [("Comfort cooling chiller", "Kylmaskin komfortkyla", ["R449A", "R290"]),
                  ("Server room cooling unit", "Kylaggregat serverrum", ["R449A", "R290"]),
                  ("Cold room, restaurant kitchen", "Kylrum restaurangkök", ["R449A", "R404A"]),
                  ("Ground-source heat pump", "Bergvärmepump", ["R410A", "R410A", "R290"]),
                  ("Air-to-water heat pump", "Luft/vatten-värmepump", ["R410A", "R290"])],
    "industri": [("Freezer room, warehouse", "Frysrum lager", ["R449A", "R744", "R404A"]),
                 ("Process cooling line 1", "Processkyla linje 1", ["R449A", "R744"]),
                 ("Cold room, raw materials", "Kylrum råvaror", ["R449A", "R404A"]),
                 ("Process cooling line 2", "Processkyla linje 2", ["R449A", "R744"]),
                 ("Ammonia plant, engine room", "Ammoniakanläggning maskinrum", ["R717"]),
                 ("CO2 freezer tunnel", "Frystunnel CO2", ["R744"])],
}
MANUFACTURERS = {"std": ["Carrier", "Bitzer", "Danfoss", "Copeland"], "co2": ["Advansor", "Carrier", "Danfoss"],
                 "heatpump": ["Nibe", "Thermia", "IVT"], "ammonia": ["Sabroe", "GEA"], "plugin": ["AHT", "Carrier"]}


def kind_of(plant: Plant) -> str:
    n = plant.name.lower()
    if "heat pump" in n:
        return "heatpump"
    if plant.refrigerant == "R717":
        return "ammonia"
    if "plug-in" in n:
        return "plugin"
    return "co2" if plant.refrigerant == "R744" else "std"


# ---------------------------------------------------------------- job recipes
# item = (code, probability it was really used, qty choices, base probability
#         the engineer forgets to say it, code it depends on or None)
# "REF" = the plant's refrigerant. "VALVE" = TXV, EXV or, on CO2, the HP valve.

RECIPES = {
    "leak_search": dict(weight=24, hours=(1.5, 4.0), items=[
        ("LSPR", 0.85, [1], 0.40, None), ("LOD", 0.50, [1], 0.20, None), ("KVAV", 0.40, [1], 0.25, None),
        ("REF", 0.90, [2, 3, 4, 5, 6, 8], 0.05, None), ("FILT", 0.15, [1], 0.20, None)]),
    "exp_valve": dict(weight=14, hours=(2.5, 5.0), items=[
        ("VALVE", 0.80, [1], 0.30, None), ("LOD", 0.85, [1], 0.25, "VALVE"), ("KVAV", 0.80, [1], 0.25, "VALVE"),
        ("FILT", 0.50, [1], 0.20, None), ("REF", 0.60, [1, 2, 3], 0.10, None), ("DEPA", 0.55, [0.5], 0.50, "VALVE")]),
    "compressor": dict(weight=7, hours=(6.0, 11.0), items=[
        ("KOMP", 1.00, [1], 0.00, None), ("POE", 0.95, [3, 4, 5], 0.15, None), ("FILT", 0.90, [1], 0.20, None),
        ("KVAV", 0.90, [1], 0.25, None), ("LOD", 0.90, [1], 0.20, None), ("REF", 0.95, [6, 8, 10, 12], 0.05, None),
        ("DEPA", 0.95, [0.5, 1.0, 1.0, 1.5], 0.50, None)]),
    "fan_motor": dict(weight=12, hours=(1.5, 3.0), items=[
        ("FMOT", 1.00, [1], 0.00, None), ("DEPA", 0.65, [0.5], 0.50, None)]),
    "sensor": dict(weight=12, hours=(1.0, 2.5), items=[
        ("GIV", 1.00, [1, 1, 2], 0.03, None)]),
    "preventive": dict(weight=18, hours=(2.0, 5.0), items=[
        ("RENG", 0.70, [1], 0.30, None), ("LSPR", {"livsmedel": 0.85, "industri": 0.60, "fastighet": 0.35}, [1], 0.40, None),
        ("FILT", 0.15, [1], 0.20, None)]),
    "alarm": dict(weight=13, hours=(1.0, 3.0), items=[
        ("KONT", 0.25, [1], 0.10, None), ("PRESS", 0.15, [1], 0.10, None), ("MAGV", 0.15, [1], 0.10, None),
        ("LSPR", 0.30, [1], 0.40, None)]),
}
# What changes by plant kind. Probability overrides and extra items.
KIND_OVERRIDE = {
    "ammonia": {"LSPR": 0.0, "LOD": 0.0, "FILT": 0.0},          # leaks found with indicator paper; steel is welded
    "plugin": {"KVAV": 0.15, "LOD": 0.25},                      # hermetic cases: little brazing on site
}
KIND_EXTRA = {
    "co2": {"alarm": [("TRG", 0.30, [1], 0.15, None)], "leak_search": [("TRG", 0.10, [1], 0.15, None)]},
    "heatpump": {"alarm": [("CIRK", 0.30, [1], 0.10, None), ("VXV", 0.15, [1], 0.15, None)],
                 "preventive": [("CIRK", 0.05, [1], 0.10, None)]},
}
KIND_JOB_WEIGHT = {  # some job types do not happen on some plants
    "ammonia": {"exp_valve": 0, "compressor": 0, "fan_motor": 0.5},
    "heatpump": {"fan_motor": 0.6, "alarm": 1.8},
    "plugin": {"compressor": 0.3},
}
JOUR_P = {"alarm": 0.45, "compressor": 0.20, "leak_search": 0.15, "fan_motor": 0.10, "exp_valve": 0.10}
JOUR_FORGET = 0.45   # engineers rarely think of it as something to say

# ---------------------------------------------------------------- words
NUM_EN = {1: "one", 2: "two", 3: "three", 4: "four", 5: "five", 6: "six", 7: "seven", 8: "eight", 9: "nine",
          10: "ten", 11: "eleven", 12: "twelve"}
NUM_SV = {1: "en", 2: "två", 3: "tre", 4: "fyra", 5: "fem", 6: "sex", 7: "sju", 8: "åtta", 9: "nio",
          10: "tio", 11: "elva", 12: "tolv"}
CLOCK_SV = {**NUM_SV, 1: "ett"}


def hours_txt(h: float, digits: float, rng: random.Random) -> tuple[str, str]:
    whole, half = int(h), (h % 1) >= 0.5
    if rng.random() < digits:
        d = str(h) if half else str(whole)
        return f"{d} {'hour' if h == 1 else 'hours'}", f"{d.replace('.', ',')} {'timme' if h == 1 else 'timmar'}"
    if h == 0.5:
        return "half an hour", "en halvtimme"
    if half:
        if whole == 1 and rng.random() < 0.5:
            return "an hour and a half", "en och en halv timme"
        return f"{NUM_EN[whole]} and a half hours", f"{NUM_SV[whole]} och en halv timme"
    return ("one hour", "en timme") if whole == 1 else (f"{NUM_EN[whole]} hours", f"{NUM_SV[whole]} timmar")


def num_txt(q: float, digits: float, rng) -> tuple[str, str]:
    q = int(q)
    if rng.random() < digits or q > 12:
        return str(q), str(q)
    return NUM_EN[q], NUM_SV[q]


def clock_txt(t: float, rng) -> tuple[str, str]:
    """8.25 -> 'quarter past eight' / 'kvart över åtta'. British 'half ten' = 10:30 = Swedish 'halv elva'."""
    h, m = int(t), round((t % 1) * 60)
    if rng.random() < 0.35:
        return f"{h}:{m:02d}", f"{h}.{m:02d}"
    nxt = h % 12 + 1
    return {0: (NUM_EN[h % 12 or 12], CLOCK_SV[h % 12 or 12]),
            15: (f"quarter past {NUM_EN[h % 12 or 12]}", f"kvart över {CLOCK_SV[h % 12 or 12]}"),
            30: (f"half {NUM_EN[h % 12 or 12]}", f"halv {CLOCK_SV[nxt]}"),
            45: (f"quarter to {NUM_EN[nxt]}", f"kvart i {CLOCK_SV[nxt]}")}[m]


REF_SPOKEN = {"R449A": [("R449A", "R449A"), ("449", "449"), ("449A", "449A")],
              "R404A": [("R404A", "R404A"), ("404", "404")],
              "R744": [("CO2", "koldioxid"), ("CO2", "CO2")], "R290": [("propane", "propan"), ("R290", "R290")],
              "R410A": [("R410A", "R410A"), ("410", "410")], "R717": [("ammonia", "ammoniak"), ("NH3", "NH3")]}

INTRO = {  # tidy intros; {plant} and {site}
    "leak_search": [("Leak search on the {plant} at {site}.", "Läcksökning på {plant_sv} hos {site}."),
                    ("At {site}, the {plant} was losing pressure so I did a leak search.", "Var hos {site}, {plant_sv} tappade tryck så jag gjorde en läcksökning."),
                    ("{site}, {plant}. Low pressure in the system, did a leak search.", "{site}, {plant_sv}. Lågt tryck i systemet, gjorde läcksökning.")],
    "exp_valve": [("Poor cooling on the {plant} at {site}, superheat was far too high.", "Dålig kyleffekt på {plant_sv} hos {site}, överhettningen var alldeles för hög."),
                  ("The {plant} at {site} was not holding temperature, high superheat on the evaporator.", "{plant_sv} på {site} höll inte temperaturen, hög överhettning på förångaren.")],
    "compressor": [("Compressor failure on the {plant} at {site}.", "Kompressorhaveri på {plant_sv} hos {site}."),
                   ("{site}, {plant}. The compressor had seized.", "{site}, {plant_sv}. Kompressorn hade skurit.")],
    "fan_motor": [("The evaporator fan on the {plant} at {site} had stopped.", "Fläkten i förångaren på {plant_sv} hos {site} stod still."),
                  ("{site}, {plant}. The evaporator fan was not running, the bearing had seized.", "{site}, {plant_sv}. Förångarfläkten gick inte, lagret hade skurit.")],
    "sensor": [("Defrost fault on the {plant} at {site}.", "Avfrostningsfel på {plant_sv} hos {site}."),
               ("{site}, {plant}. Defrost was not working and there was ice on the evaporator.", "{site}, {plant_sv}. Avfrostningen fungerade inte och det var is på förångaren.")],
    "preventive": [("Preventive maintenance on the {plant} at {site}. Went through the unit and checked pressures and temperatures.",
                    "Förebyggande underhåll på {plant_sv} hos {site}. Gick igenom anläggningen och kollade tryck och temperaturer."),
                   ("Annual service on the {plant} at {site}. Checked operating pressures, temperatures and electrical connections.",
                    "Årsservice på {plant_sv} hos {site}. Kontrollerade drifttryck, temperaturer och elkopplingar.")],
    "alarm": [("Alarm call-out to {site}, high-pressure alarm on the {plant}.", "Larmutryckning till {site}, högtryckslarm på {plant_sv}."),
              ("Alarm from the {plant} at {site}, the unit had tripped.", "Larm från {plant_sv} hos {site}, anläggningen hade löst ut."),
              ("Call-out on an alarm at {site}, the {plant} was down.", "Utryckning på larm till {site}, {plant_sv} stod still.")],
}
INTRO_LOOSE = {  # how people actually open: no job-type keyword, site sometimes left out
    "leak_search": [("{site}. The {plant} was low on gas again.", "{site}. {plant_sv} hade tappat gas igen."),
                    ("Yeah, the {plant}, it had lost charge, so I went looking.", "Ja, {plant_sv}, den hade tappat fyllning, så jag letade."),
                    ("{plant}, bubbles in the sight glass.", "{plant_sv}, bubblor i synglaset.")],
    "exp_valve": [("{site}, {plant} running warm, wouldn't pull down.", "{site}, {plant_sv} gick varmt, drog inte ner."),
                  ("The {plant} at {site} was struggling, evaporator half starved.", "{plant_sv} på {site} kämpade, förångaren halvsvalt.")],
    "compressor": [("{site}. Big job, the {plant} was dead, compressor gone.", "{site}. Stort jobb, {plant_sv} var död, kompressorn rökt."),
                   ("The {plant}, compressor had burnt out, motor winding.", "{plant_sv}, kompressorn hade brunnit, motorlindningen.")],
    "fan_motor": [("{site}, {plant}, the fan was screaming, then it stopped.", "{site}, {plant_sv}, fläkten skrek och sen stannade den."),
                  ("Fan on the {plant} was dead.", "Fläkten på {plant_sv} var död.")],
    "sensor": [("{site}, {plant}, iced up solid.", "{site}, {plant_sv}, helt igenisad."),
               ("The {plant} at {site}, block of ice on the coil.", "{plant_sv} på {site}, isklump på batteriet.")],
    "preventive": [("Service visit, {site}, {plant}.", "Servicebesök, {site}, {plant_sv}."),
                   ("Routine round on the {plant} at {site}, all the usual checks.", "Rutinrunda på {plant_sv} hos {site}, alla vanliga kontroller.")],
    "alarm": [("Got called to {site}, the {plant} had tripped.", "Blev kallad till {site}, {plant_sv} hade löst ut."),
              ("{site}. {plant} down, store was panicking.", "{site}. {plant_sv} stod, butiken fick panik.")],
}
FINDING = {
    "leak_search": [("Found a leak at a joint on the suction line.", "Hittade läckage vid en lödskarv på sugledningen."),
                    ("The leak was in a flange connection by the condenser.", "Läckan satt i en flänskoppling vid kondensorn."),
                    ("Found a leak on a Schrader valve.", "Hittade en läcka på en schraderventil."),
                    ("It was leaking at a fitting on the liquid line.", "Det läckte vid en koppling på vätskeledningen."),
                    ("Pinhole in the evaporator, vibration damage.", "Ett nålstick i förångaren, vibrationsskada."),
                    ("Leak was on the gas cooler header.", "Läckan satt på gaskylarens samlingsrör.")],
    "alarm": [("Reset the alarm and checked operation.", "Återställde larmet och kontrollerade driften."),
              ("Fault-traced in the electrical cabinet and got the unit running again.", "Felsökte i elskåpet och fick igång anläggningen igen."),
              ("The condenser was clogged, cleared it and restarted.", "Kondensorn var igensatt, gjorde rent och startade om."),
              ("Tripped on high pressure, reset it and watched it for a while.", "Hade löst på högtryck, återställde och tittade på den en stund.")],
}
INTRO_HP = {  # heat pumps heat buildings: no "pull down", no defrost on ground-source, no clogged condenser
    "leak_search": [("The {plant} at {site} kept tripping on low pressure, did a leak search.", "{plant_sv} hos {site} löste ut på lågtryck hela tiden, gjorde läcksökning.")],
    "exp_valve": [("Poor heat from the {plant} at {site}, superheat all over the place.", "Dålig värme från {plant_sv} hos {site}, överhettningen hoppade överallt.")],
    "sensor": [("{site}, {plant} gave the wrong supply temperature, faulty sensor.", "{site}, {plant_sv} gav fel framledningstemperatur, trasig givare.")],
    "alarm": [("{site}, the {plant} was in alarm, no heat in the building.", "{site}, {plant_sv} stod i larm, ingen värme i huset."),
              ("Alarm on the {plant} at {site}, high-pressure trip.", "Larm på {plant_sv} hos {site}, högtrycksfel.")],
    "fan_motor": [("The fan on the outdoor unit of the {plant} at {site} had stopped.", "Fläkten på utedelen till {plant_sv} hos {site} stod still.")],
}
FINDING_HP = {"alarm": [("Low brine flow, bled the brine circuit and restarted.", "Lågt köldbärarflöde, luftade köldbärarkretsen och startade om."),
                        ("Reset the trip and checked the flows.", "Återställde och kontrollerade flödena.")]}
SAY = {  # code -> {"clean": [...], "jargon": [...]} ; jargon = slang, brand, shorthand that a keyword list may miss
    "LSPR": {"clean": [("Sprayed the joints with leak spray.", "Sprejade skarvarna med läckspray."),
                       ("Used leak-detection spray on the fittings.", "Använde läcksökningsspray på kopplingarna."),
                       ("Went over the fittings with leak spray.", "Gick över kopplingarna med läckspray.")],
             "jargon": [("Snooped all the joints.", "Snoopade alla skarvar."),
                        ("Bubble-tested the fittings.", "Bubbeltestade kopplingarna."),
                        ("Went over it with the soap spray.", "Gick över med såpsprejen.")]},
    "KVAV": {"clean": [("Pressure-tested with nitrogen.", "Tryckprovade med kvävgas."), ("Pressure-tested the system with nitrogen.", "Tryckprovade systemet med kväve.")],
             "jargon": [("Put N2 on it, held 30 bar.", "Satte N2 på den, höll 30 bar."), ("Stood it with OFN overnight, no drop.", "Lät den stå med kväve-gas över natten, inget fall.")]},
    "LOD": {"clean": [("Re-brazed the joint with silver solder.", "Lödde om skarven med silverlod."), ("Brazed it in with silver solder.", "Lödde in det nya med silverlod.")],
            "jargon": [("Fixed the joint with the torch, 15 percent rod.", "Fixade skarven med brännaren, femtonprocentig."), ("Hard-soldered it.", "Hårdlödde den.")]},
    "RENG": {"clean": [("Cleaned the condenser with cleaning agent.", "Rengjorde kondensorn med rengöringsmedel."),
                       ("Washed the condenser with cleaning agent.", "Tvättade kondensorn med rengöringsmedel.")],
             "jargon": [("Foamed the condenser and rinsed it.", "Skummade kondensorn och sköljde."), ("Gave the coil a wash with the foam.", "Tvättade batteriet med skummet.")]},
    "FILT": {"clean": [("Replaced the filter drier.", "Bytte torkfilter."), ("Fitted a new filter drier.", "Satte i ett nytt torkfilter.")],
             "jargon": [("Swapped the drier core.", "Bytte torkkärnan."), ("New dryer in.", "Ny tork i.")]},
    "TXV": {"clean": [("Replaced the expansion valve.", "Bytte expansionsventilen."), ("Replaced the thermostatic expansion valve.", "Bytte den termostatiska expansionsventilen.")],
            "jargon": [("Swapped the TEV.", "Bytte TEV:n."), ("Changed the TX valve, the old one was hunting.", "Bytte TX-ventilen, den gamla pendlade.")]},
    "EXV": {"clean": [("Replaced the electronic expansion valve.", "Bytte den elektroniska expansionsventilen.")],
            "jargon": [("Put in a new EEV, the stepper was dead.", "Satte i en ny EEV, stegmotorn var död."), ("Swapped the AKV.", "Bytte AKV:n.")]},
    "HPV": {"clean": [("Replaced the high-pressure valve on the gas cooler.", "Bytte högtrycksventilen vid gaskylaren.")],
            "jargon": [("Swapped the CCMT.", "Bytte CCMT:n."), ("New HP valve in.", "Ny HP-ventil i.")]},
    "FMOT": {"clean": [("Replaced the fan motor.", "Bytte fläktmotorn."), ("Fitted a new fan motor.", "Monterade en ny fläktmotor.")],
             "jargon": [("Swapped the fan.", "Bytte fläkten."), ("New EC motor on the fan.", "Ny EC-motor på fläkten.")]},
    "KOMP": {"clean": [("Replaced the compressor.", "Bytte kompressorn."), ("Fitted a new compressor.", "Monterade en ny kompressor.")],
             "jargon": [("Swapped the Bitzer.", "Bytte Bitzern."), ("Changed out the comp.", "Bytte kompen.")]},
    "KONT": {"clean": [("Replaced the contactor for the compressor.", "Bytte kontaktorn till kompressorn."),
                       ("The contactor was burnt so I replaced it.", "Kontaktorn var bränd så jag bytte den.")],
             "jargon": [("Changed the K1, contacts were pitted.", "Bytte K1:an, kontakterna var brända.")]},
    "PRESS": {"clean": [("Replaced the pressure switch.", "Bytte pressostaten."), ("The high pressure switch was broken, replaced it.", "Högtryckspressostaten var trasig, bytte den.")],
              "jargon": [("Swapped the HP switch.", "Bytte HP-pressen.")]},
    "MAGV": {"clean": [("Replaced the solenoid coil.", "Bytte spolen på magnetventilen.")],
             "jargon": [("Changed the coil on the liquid line valve.", "Bytte spolen på vätskeventilen.")]},
    "TRG": {"clean": [("Replaced the pressure transmitter.", "Bytte tryckgivaren.")],
            "jargon": [("Swapped the pressure sensor on the suction side.", "Bytte trycksensorn på sugsidan.")]},
    "VXV": {"clean": [("Replaced the four-way valve.", "Bytte fyrvägsventilen.")],
            "jargon": [("Changed the 4-way, it was stuck in heating.", "Bytte fyrvägs, den hängde i värmeläge.")]},
    "CIRK": {"clean": [("Replaced the circulation pump.", "Bytte cirkulationspumpen.")],
             "jargon": [("New Grundfos on the brine side.", "Ny Grundfos på köldbärarsidan.")]},
    "JOUR": {"clean": [("It was an out-of-hours call-out.", "Det var en jourutryckning.")],
             "jargon": [("Got the call at two in the night.", "Fick larmet klockan två på natten."), ("Evening job, came in after seven.", "Kvällsjobb, kom efter sju.")]},
}
GIV_SAY = {"clean": [("Replaced the defrost sensor.", "Bytte avfrostningsgivaren."), ("Replaced the temperature sensor.", "Bytte temperaturgivaren.")],
           "jargon": [("Swapped the defrost probe.", "Bytte avfrostningsproben."), ("Put a new NTC in.", "Satte i en ny NTC.")]}
NEGATE = {  # said out loud that it was NOT used
    "KVAV": ("No nitrogen test needed this time.", "Ingen kvävgasprovning behövdes den här gången."),
    "LSPR": ("Didn't need leak spray, the detector found it straight away.", "Behövde ingen läckspray, detektorn hittade det direkt."),
    "FILT": ("Didn't change the filter drier, it looked fine.", "Bytte inte torkfiltret, det såg bra ut."),
    "POE": ("Oil level was fine, didn't top up.", "Oljenivån var bra, fyllde inte på."),
    "REF": ("No refrigerant needed, the charge was fine.", "Ingen påfyllning av köldmedium, fyllningen var ok."),
    "DEPA": ("No depot run today.", "Ingen depå idag."),
    "RENG": ("Condenser was clean so no cleaning agent.", "Kondensorn var ren så inget rengöringsmedel."),
    "LOD": ("No brazing needed, it was a flare fitting.", "Ingen lödning behövdes, det var en flänskoppling."),
    "VALVE": ("The expansion valve was fine, just adjusted it.", "Expansionsventilen var ok, justerade bara."),
    "JOUR": ("Normal working hours.", "Vanlig arbetstid."),
}
MENTION_UNUSED = {  # an item named in passing, not used on this job
    "LSPR": ("Leak spray can is almost empty, need to order more.", "Läcksprayen är nästan slut, måste beställa mer."),
    "FMOT": ("The fan motor on the other unit sounds rough, worth a look.", "Fläktmotorn på det andra aggregatet låter illa, värt att titta på."),
    "FILT": ("Didn't have a filter drier in the van anyway.", "Hade inget torkfilter i bilen ändå."),
}
DISTRACT = [
    ("The unit had been off for about {n} hours before I got there.", "Aggregatet hade stått i typ {n} timmar innan jag kom."),
    ("Suction was at 2.1 bar, discharge around 18.", "Sugtrycket låg på 2,1 bar, trycksidan runt 18."),
    ("Customer was happy, good coffee.", "Kunden var nöjd, bra kaffe."),
    ("Parking was a nightmare as usual.", "Parkeringen var ett helvete som vanligt."),
    ("Drove an hour each way.", "En timmes körning åt varje håll."),
    ("Store manager wants a call about the price.", "Butikschefen vill bli uppringd om priset."),
    ("Box temperature was minus 18 when I left.", "Det var minus 18 i rummet när jag åkte."),
]
VALVE_NOT_SAID = [  # the outcome, which says nothing about what was replaced
   ("Got the superheat sorted and it holds temperature now.", "Fick ordning på överhettningen och nu håller den temperaturen."),
                  ("After the fix the superheat is back to normal.", "Efter åtgärd ligger överhettningen rätt igen."),
                  ("Sorted it, pulls down fine now.", "Fixat, drar ner fint nu.")]
VALVE_NOT_USED = [("Adjusted the superheat on the valve and cleaned the strainer, then it ran fine.", "Justerade överhettningen på ventilen och rengjorde silen, sen gick den bra."),
                  ("The valve was just set wrong, adjusted the superheat.", "Ventilen satt bara fel inställd, justerade överhettningen.")]
TIME = [("Took {h}.", "Tog {h}."), ("On site for {h}.", "Var på plats i {h}."), ("{H} of work in total.", "Totalt {h} arbete."), ("It came to {h} on site.", "Det blev {h} på plats.")]
TIME_SLIP = [("Took {w}, no wait, {r}.", "Tog {w}, nej vänta, {r}."), ("{W}, sorry, {r} it was.", "{w}, förlåt, {r} var det.")]
TIME_CLOCK = [("Was there from {s} to {e}.", "Var där från {s} till {e}."), ("Got there {s}, left around {e}.", "Kom dit {s}, åkte därifrån runt {e}.")]
DEPOT = [("Dropped the waste oil and scrap at the depot afterwards, that took {h}.", "Åkte förbi depån efteråt och lämnade spilloljan och skrotet, det tog {h}."),
         ("Then {h} at the depot with scrap and waste oil.", "Sen {h} på depån med skrot och spillolja."),
         ("Left the old parts and the waste oil at the depot, {h}.", "Lämnade de gamla delarna och spilloljan på depån, {h}.")]
DEPOT_LOOSE = [("Depot run after with the old stuff.", "Depåsväng efteråt med det gamla."), ("Swung by the depot on the way back.", "Svängde förbi depån på vägen tillbaka.")]
NONE = ("", "")
NEXT = {
    "leak_search": [("If it leaks again the whole pipe run needs replacing.", "Om det läcker igen behöver hela rörsträckan bytas."),
                    ("Suggest a follow-up leak check in a month.", "Föreslår uppföljande läckkontroll om en månad."), NONE],
    "exp_valve": [("If it doesn't hold temperature we'll look at the evaporator.", "Håller den inte temperaturen får vi titta på förångaren."),
                  ("Check the superheat again at the next service.", "Kolla överhettningen igen vid nästa service."), NONE],
    "compressor": [("Oil sample should be taken in three months.", "Oljeprov bör tas om tre månader."),
                   ("Return visit in a week to check the oil level.", "Återbesök om en vecka för att kontrollera oljenivån.")],
    "fan_motor": [("The other fan motor also sounds bad and should be replaced soon.", "Den andra fläktmotorn låter också illa och bör bytas snart."), NONE],
    "sensor": [("If the icing comes back we'll check the defrost heater.", "Om isbildningen kommer tillbaka får vi kolla avfrostningselementet."), NONE],
    "preventive": [("The condenser fan is getting worn, replacement should be planned.", "Kondensorfläkten börjar bli sliten, byte bör planeras."),
                   ("No remarks, next service in a year.", "Inga anmärkningar, nästa service om ett år."),
                   ("The expansion valve is getting tired, we should replace it next visit.", "Expansionsventilen börjar bli trött, vi bör byta den nästa besök."), NONE],
    "alarm": [("If the alarm comes back the condenser needs a proper wash.", "Kommer larmet tillbaka behöver kondensorn tvättas ordentligt."),
              ("The customer should keep the area around the unit clear.", "Kunden bör hålla rent runt aggregatet."), NONE],
}
FILL = [("Eh, ", "Öh, "), ("Um, ", "Eh, "), ("So ", "Så "), ("Yeah so ", "Ja så "), ("Right, ", "Alltså, "), ("And eh ", "Och öh "), ("Okay so ", "Asså ")]
# What speech-to-text does to refrigeration words (seen with general models).
STT_EN = [("leak spray", "lake spray"), ("contactor", "contractor"), ("depot", "depo"), ("superheat", "super heat"),
          ("filter drier", "filter dryer"), ("R449A", "are 449 a"), ("449", "for 49"), ("R404A", "are 404 a"),
          ("silver solder", "silver soldier"), ("solenoid", "solar noid"), ("nitrogen", "night rogen"),
          ("POE oil", "P O E oil"), ("expansion valve", "expansions valve"), ("CO2", "C O 2"), ("sensor", "census")]
STT_SV = [("läckspray", "läck spray"), ("kontaktorn", "kontakt torn"), ("depån", "depan"), ("överhettning", "över hettning"),
          ("torkfilter", "tork filter"), ("R449A", "R fyrafyranio A"), ("449", "fyrahundrafyrtionio"),
          ("silverlod", "silver lod"), ("kvävgas", "kväve gas"), ("expansionsventil", "expansions ventil"), ("givare", "gi vare")]


UNSEEN = {  # real trade words, written before the parser was improved, never added to it
    "LSPR": [("Went round with the Big Blu.", "Gick runt med Big Blu."), ("Soaped the joints.", "Tvålade skarvarna.")],
    "KVAV": [("Did a strength test, 30 bar for a while.", "Gjorde hållfasthetsprov, 30 bar en stund.")],
    "LOD": [("Silfossed it back together.", "Silfosade ihop den."), ("Gas-welded the joint.", "Gassvetsade skarven.")],
    "RENG": [("Jet-washed the condenser with the chemical.", "Spolade kondensorn med kemen.")],
    "FILT": [("Changed the DML.", "Bytte DML:en."), ("New drier shell.", "Nytt torkfilterhus.")],
    "TXV": [("Swapped the TES2.", "Bytte TES2:an."), ("Changed the thermostatic.", "Bytte termostatventilen.")],
    "EXV": [("Put in a new ETS.", "Satte i en ny ETS.")],
    "HPV": [("Changed the gas cooler valve.", "Bytte gaskylarventilen.")],
    "FMOT": [("The fan was dead, put a new one in.", "Fläkten var död, satte i en ny."), ("Replaced the ebm.", "Bytte ebm:en.")],
    "KOMP": [("Swapped the scroll.", "Bytte scrollen."), ("Put in a new Copeland.", "Satte i en ny Copeland.")],
    "KONT": [("Changed the relay for the compressor, contacts were burnt.", "Bytte reläet till kompressorn.")],
    "PRESS": [("Changed the KP5.", "Bytte KP5:an.")],
    "MAGV": [("Swapped the EVR coil.", "Bytte EVR-spolen.")],
    "TRG": [("Changed the AKS 2050.", "Bytte AKS 2050.")],
    "VXV": [("Changed the slide valve on the heat pump.", "Bytte slidventilen på värmepumpen.")],
    "CIRK": [("Changed the brine pump.", "Bytte köldbärarpumpen.")],
    "JOUR": [("Came out on the on-call phone.", "Åkte på jourtelefonen.")],
}
UNSEEN_GIV = [("Swapped the PT1000.", "Bytte PT1000:an.")]
UNSEEN_REF = [("Gassed it up, {q} {u}.", "Gasade upp, {q} {u}."), ("Added {q} {u} of freon.", "Fyllde {q} {u} freon.")]
UNSEEN_POE = ("Put {q} litres of the ester oil in.", "Hällde i {q} liter esterolja.")
UNSEEN_DEPOT = [("Took the junk and the old oil back to the yard.", "Körde skrotet och gamla oljan till gården.")]
UNSEEN_STT_EN = [("leak spray", "leaks pray"), ("contactor", "contact her"), ("compressor", "compress or"),
                 ("drier", "dry ear"), ("valve", "vowel"), ("depot", "deep pot"), ("nitrogen", "night region")]
if VOCAB == "unseen":
    for _c, _v in UNSEEN.items():
        SAY[_c]["jargon"] = _v
    GIV_SAY["jargon"] = UNSEEN_GIV
    DEPOT_LOOSE = UNSEEN_DEPOT
    STT_EN = UNSEEN_STT_EN


def fmt(pair, **kw):
    en, sv = pair
    return en.format(**{k: v[0] for k, v in kw.items()}), sv.format(**{k: v[1] for k, v in kw.items()})


def lc(s: str) -> str:
    if len(s) > 1 and (s[1].isupper() or s[1].isdigit()):
        return s
    return s[:1].lower() + s[1:]


def cap(s: str) -> str:
    return s[:1].upper() + s[1:]


# ---------------------------------------------------------------- note building

def say_item(code: str, qty: float, hb: Habits, rng) -> tuple[tuple[str, str], bool]:
    """One sentence that mentions an item. Returns ((en, sv), said_in_jargon)."""
    jarg = rng.random() < hb.jargon
    if code in REF_SPOKEN:
        r = rng.choice(REF_SPOKEN[code])
        unit = ("litres", "liter") if rng.random() < hb.units else ("kilos", "kilo")
        if qty == 1:
            unit = (unit[0].rstrip("s"), unit[1])
        if jarg:
            q = num_txt(qty, hb.digits, rng)
            return fmt(rng.choice(UNSEEN_REF if VOCAB == "unseen" else [("Put {q} {u} of gas in.", "Fyllde på {q} {u} gas."), ("Charged {q} {u}.", "Laddade {q} {u}.")]),
                       q=q, u=unit), True
        if rng.random() < hb.slip and qty > 1:
            wrong = num_txt(qty - 1, hb.digits, rng)
            right = num_txt(qty, hb.digits, rng)
            return fmt(("Topped up {w} {u} of {r}, no sorry, {x}.", "Fyllde på {w} {u} {r}, nej förlåt, {x}."),
                       w=wrong, u=unit, r=r, x=right), False
        q = num_txt(qty, hb.digits, rng)
        return fmt(("Topped up {q} {u} of {r}.", "Fyllde på {q} {u} {r}."), q=q, u=unit, r=r), unit[0] == "litres"
    if code == "POE":
        q = num_txt(qty, hb.digits, rng)
        if jarg:
            return fmt(UNSEEN_POE if VOCAB == "unseen" else ("Put in {q} litres of Emkarate.", "Hällde i {q} liter Emkarate."), q=q), True
        if rng.random() < hb.units:
            return fmt(("Topped up {q} cans of oil.", "Fyllde på {q} burkar olja."), q=q), True
        return fmt(("Topped up {q} litres of new POE oil.", "Fyllde på {q} liter ny POE-olja."), q=q), False
    if code == "GIV":
        if qty == 2:
            return ((("Swapped both PT1000s.", "Bytte båda PT1000.") if VOCAB == "unseen" else ("Swapped both probes.", "Bytte båda probarna.")), True) if jarg else (("Replaced two sensors.", "Bytte två givare."), False)
        return (rng.choice(GIV_SAY["jargon"]), True) if jarg else (rng.choice(GIV_SAY["clean"]), False)
    variants = SAY[code]
    if jarg and variants.get("jargon"):
        return rng.choice(variants["jargon"]), True
    return rng.choice(variants["clean"]), False


def time_sentence(hours: float, hb: Habits, rng) -> tuple[tuple[str, str], float]:
    """Returns the sentence and the hours as billed (clock times round up to the half hour)."""
    if rng.random() < hb.clock:
        start = rng.choice([7.0, 7.25, 7.5, 8.0, 8.25, 8.5, 9.0, 10.0, 12.5, 13.0])
        dur = max(0.75, hours - rng.choice([0, 0, 0.25]))
        s, e = clock_txt(start, rng), clock_txt(start + dur, rng)
        return fmt(rng.choice(TIME_CLOCK), s=s, e=e), hours
    h = hours_txt(hours, hb.digits, rng)
    if rng.random() < hb.slip:
        w = hours_txt(max(0.5, hours - rng.choice([0.5, 1.0])), hb.digits, rng)
        return fmt(rng.choice(TIME_SLIP), w=w, W=(cap(w[0]), cap(w[1])), r=h), hours
    if rng.random() < 0.15:
        return fmt(("Around {h}, give or take.", "Runt {h}, ungefär."), h=h), hours
    return fmt(rng.choice(TIME), h=h, H=(cap(h[0]), cap(h[1]))), hours


def stt_noise(text: str, pairs, p: float, rng) -> str:
    for a, b in pairs:
        if a in text and rng.random() < p:
            text = text.replace(a, b, 1)
    return text


def render(segs: list[tuple[str, str]], hb: Habits, rng) -> tuple[str, str]:
    segs = [s for s in segs if s[0]]
    if hb.style == "terse":
        trim = lambda s: re.sub(r"[.]$", "", s)
        en = ", ".join(lc(trim(re.sub(r"^(Replaced|Fitted a new|Fitted) (the )?", "new ", e))) for e, _ in segs)
        sv = ", ".join(lc(trim(re.sub(r"^(Bytte|Monterade en ny|Satte i ett nytt|Satte i en ny) ", "bytt ", s))) for _, s in segs)
        en, sv = cap(en) + ".", cap(sv) + "."
    else:
        out = []
        for e, s in segs:
            if rng.random() < hb.filler:
                f = rng.choice(FILL)
                e, s = f[0] + lc(e), f[1] + lc(s)
            out.append([e, s])
        if hb.style == "rambler":        # speech-to-text rarely finds the full stops in a ramble
            i = 1
            while i < len(out):
                if rng.random() < 0.45:
                    out[i - 1] = [re.sub(r"[.]$", "", out[i - 1][0]) + ", and then " + lc(out[i][0]),
                                  re.sub(r"[.]$", "", out[i - 1][1]) + ", och sen " + lc(out[i][1])]
                    del out[i]
                else:
                    i += 1
        en, sv = " ".join(e for e, _ in out), " ".join(s for _, s in out)
    return stt_noise(en, STT_EN, hb.stt, rng), stt_noise(sv, STT_SV, hb.stt, rng)


# ---------------------------------------------------------------- generation

def mk_line(code: str, qty: float, source="history") -> InvoiceLine:
    it = PRICE[code]
    return InvoiceLine(code=code, description=it.name, qty=qty, unit=it.unit,
                       unit_price_sek=it.unit_price_sek, amount_sek=line_amount(code, qty), source=source)


def group(code: str) -> str:
    if code in ("TXV", "EXV"):            # same grouping as app/matching.py
        return "VALVE"
    return "REF" if code in REFRIGERANTS else code


def build_sites(rng) -> list[Site]:
    sites = []
    for i, (name, customer, segment, city) in enumerate(SITE_SEED, 1):
        sid = f"S-{i:03d}"
        plants = []
        for k, (pname, pname_sv, refs) in enumerate(rng.sample(PLANTS_BY_SEGMENT[segment], rng.choice([1, 2, 2, 3])), 1):
            p = Plant(plant_id=f"{sid}-P{k}", site_id=sid, name=pname, name_sv=pname_sv, manufacturer="",
                      refrigerant=rng.choice(refs), installed_year=rng.randint(2006, 2025))
            p.manufacturer = rng.choice(MANUFACTURERS[kind_of(p)])
            plants.append(p)
        sites.append(Site(site_id=sid, name=name, customer=customer, segment=segment, city=city, plants=plants))
    return sites


def random_date(rng) -> date:
    """12 months back from Dec 2026, with a summer peak (heatwaves break chillers)."""
    while True:
        d = date(2025, 12, 1) + timedelta(days=rng.randint(0, 364))
        weight = 1.0 + (1.2 if d.month in (6, 7, 8) else 0.0)
        if d.weekday() < 5 and rng.random() < weight / 2.2:
            return d


def recipe_items(job_type: str, kind: str):
    items = list(RECIPES[job_type]["items"]) + KIND_EXTRA.get(kind, {}).get(job_type, [])
    over = KIND_OVERRIDE.get(kind, {})
    return [(c, over.get(c, p), q, f, n) for c, p, q, f, n in items]


def one_job(key: str, sites, techs, regular):
    """The ground truth for one job: what was done, what is billable, what was said.

    Two random streams per job, seeded by the job's key: one for what happened,
    one for how it was said. Switching a realism feature off (REALISM_OFF) then
    changes only that feature, not which jobs were drawn."""
    rng = random.Random(f"{SEED}:{key}:truth")
    when = random_date(rng)
    site = rng.choice(sites)
    plant = rng.choice(site.plants)
    kind = kind_of(plant)
    tid = regular[site.site_id] if rng.random() < 0.75 else rng.choice(techs).technician_id
    hb = HABITS[tid]                          # how they speak
    forget_hb = REAL_HABITS[tid]              # how much they forget (kept when speech is switched off)
    jw = dict(KIND_JOB_WEIGHT.get(kind, {}))
    if "ground-source" in plant.name.lower():
        jw["fan_motor"] = 0                   # no outdoor fan on a ground-source heat pump
    job_type = rng.choices(list(RECIPES), weights=[r["weight"] * jw.get(t, 1) for t, r in RECIPES.items()])[0]
    rec = RECIPES[job_type]
    hours = rng.randrange(int(rec["hours"][0] * 2), int(rec["hours"][1] * 2) + 1) / 2
    contract = site.customer in CONTRACT_CUSTOMERS and "contract" not in OFF

    used: list[tuple[str, float]] = []       # everything physically used
    forget: dict[str, bool] = {}
    present: set[str] = set()
    decoys: dict[str, str] = {}
    for code, p, qtys, f, needs in recipe_items(job_type, kind):
        if needs and needs not in present:
            continue
        if isinstance(p, dict):
            p = p[site.segment]
        if rng.random() >= p:
            if p >= 0.4 or (kind == "ammonia" and code in ("LSPR", "LOD")):
                decoys[group(code)] = "ammonia plant" if kind == "ammonia" and code in ("LSPR", "LOD", "FILT") else "not used"
            continue
        present.add(code)
        real = code
        if code == "REF":
            real = plant.refrigerant
        elif code == "VALVE":
            real = "HPV" if kind == "co2" and rng.random() < 0.5 else rng.choices(["TXV", "EXV"], weights=[0.7, 0.3])[0]
            if kind == "heatpump":
                real = "EXV"
        qty = rng.choice(qtys)
        if real == "R744":
            qty *= 3                          # CO2 systems take much larger charges
        if real == "R290":
            qty = rng.choice([1, 1, 2])         # propane charges are small by law in occupied spaces
        if real == "R717":
            qty = rng.choice([10, 15, 20, 30])
        used.append((real, qty))
        fp = f * (forget_hb.depot_forget if code == "DEPA" else forget_hb.forget)
        forget[real] = rng.random() < min(fp, 0.9)
    if rng.random() < JOUR_P.get(job_type, 0) * ("jour" not in OFF):
        used.append(("JOUR", 1))
        forget["JOUR"] = rng.random() < min(JOUR_FORGET * forget_hb.forget, 0.9)
    elif job_type == "alarm":
        decoys["JOUR"] = "normal hours"

    # What is billable: a service agreement includes consumables and travel.
    billable = [(c, q) for c, q in used if not (contract and c in CONTRACT_COVERS)]
    for c, _ in used:
        if contract and c in CONTRACT_COVERS:
            decoys[group(c)] = "service agreement"
    if contract and "LSPR" not in decoys and job_type in ("leak_search", "preventive"):
        decoys["LSPR"] = "service agreement"

    said = [(c, q) for c, q in used if not forget[c]]
    omitted = [c for c, _ in billable if forget[c]]

    # ---- the note
    rng = random.Random(f"{SEED}:{key}:words")
    fmtd = dict(plant=(plant.name.lower(), plant.name_sv.lower()), plant_sv=(plant.name_sv.lower(), plant.name_sv.lower()),
                site=(site.name, site.name))
    segs: list[tuple[str, str]] = []
    loose = hb.style in ("terse", "rambler", "jargon") and rng.random() < 0.6
    if kind == "heatpump" and job_type in INTRO_HP:
        intro = fmt(rng.choice(INTRO_HP[job_type]), **fmtd)
    else:
        intro = fmt(rng.choice((INTRO_LOOSE if loose else INTRO)[job_type]), **fmtd)
    if site.segment != "livsmedel":
        intro = (intro[0].replace("store was", "customer was"), intro[1].replace("butiken fick", "kunden fick"))
    segs.append((cap(intro[0]), cap(intro[1])))
    findings = (FINDING_HP if kind == "heatpump" else FINDING).get(job_type, [])
    findings = [f for f in findings if kind == "co2" or "gas cooler" not in f[0]]
    if kind == "heatpump":
        findings = [f for f in findings if "condenser" not in f[0]] or findings
    if findings:
        segs.append(rng.choice(findings))
    if job_type == "exp_valve" and not any(c in ("TXV", "EXV", "HPV") for c, _ in used):
        segs.append(rng.choice(VALVE_NOT_USED))
        decoys["VALVE"] = "adjusted, not replaced"
    jargon_codes = []
    time_seg, billed_hours = time_sentence(hours, hb, rng)
    time_first = hb.style == "clock" and rng.random() < 0.5
    if time_first:
        segs.append(time_seg)
    for c, q in said:
        if c in ("DEPA",):
            continue
        s, jarg = say_item(c, q, hb, rng)
        if kind == "heatpump" and "defrost" in s[0]:
            s = ("Replaced the supply temperature sensor.", "Bytte framledningsgivaren.")
        segs.append(s)
        if jarg:
            jargon_codes.append(c)
        if hb.style == "rambler" and rng.random() < 0.25:
            d = rng.choice(DISTRACT)
            segs.append(fmt(d, n=num_txt(rng.choice([2, 3, 4, 5]), hb.digits, rng)))
    if job_type == "exp_valve" and rng.random() < 0.6:
        segs.append(rng.choice(VALVE_NOT_SAID))           # "sorted it": said whether or not a valve went in
    # said out loud that something typical was not used
    for g in list(decoys):
        if g in NEGATE and decoys[g] in ("not used", "normal hours") and rng.random() < hb.negate:
            segs.append(NEGATE[g])
            decoys[g] = "said not used"
    if rng.random() < 0.12 + 0.2 * (hb.style == "rambler"):
        cands = [g for g in MENTION_UNUSED if g not in {group(c) for c, _ in used}]
        if cands:
            g = rng.choice(cands)
            segs.append(MENTION_UNUSED[g])
            decoys[g] = "mentioned, not used"
    if not time_first:
        segs.append(time_seg)
    depot = next((q for c, q in used if c == "DEPA"), 0)
    if depot and not forget.get("DEPA"):
        if rng.random() < hb.jargon * 0.6:
            segs.append(rng.choice(DEPOT_LOOSE))
            jargon_codes.append("DEPA")
        else:
            segs.append(fmt(rng.choice(DEPOT), h=hours_txt(depot, hb.digits, rng)))
    if hb.style == "rambler" and rng.random() < 0.5:
        segs.append(fmt(rng.choice(DISTRACT), n=num_txt(rng.choice([2, 3, 4]), hb.digits, rng)))
    nexts = NEXT[job_type]
    if kind == "heatpump":
        nexts = [n for n in nexts if not re.search(r"condenser|defrost|icing", n[0])] or [NONE]
    nxt = rng.choice(nexts)
    if hb.style == "terse" and rng.random() < 0.6:
        nxt = NONE
    if nxt[0]:
        segs.append(nxt)
    note, note_sv = render(segs, hb, rng)

    true_lines = [mk_line("ARB", billed_hours)] + ([] if contract else [mk_line("RESA", 1)])
    true_lines += [mk_line(c, q) for c, q in billable]
    if depot:
        true_lines.append(mk_line("MILJ", 1))
    for g in {group(c) for c, _ in billable}:          # a billed item is never a decoy
        decoys.pop(g, None)
    return dict(site=site, plant=plant, job_type=job_type, tech=tid, hb=hb, date=when,
                note=note, note_sv=note_sv, next=nxt[0], true_lines=true_lines, omitted=omitted,
                said=[c for c, _ in said if c in {b for b, _ in billable}], jargon=[c for c in jargon_codes if c in {b for b, _ in billable}],
                decoys=[{"code": g, "reason": r} for g, r in sorted(decoys.items())], hours=billed_hours)


HABITS: dict[str, Habits] = {}
REAL_HABITS: dict[str, Habits] = {}
TIDY = Habits("tidy", 1.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.4, 0.0, 0.0, 1.0)


def setup():
    """The company: sites, technicians and each site's regular technician. Also used by
    scripts/simulate_answers.py to draw more jobs from the same company."""
    rng = random.Random(SEED)
    sites = build_sites(rng)
    techs = []
    for i, (n, hb) in enumerate(TECHS, 1):
        t = Technician(technician_id=f"T-{i:02d}", name=n)
        techs.append(t)
        HABITS[t.technician_id] = TIDY if "speech" in OFF else hb
        REAL_HABITS[t.technician_id] = hb
    regular = {s.site_id: rng.choice(techs).technician_id for s in sites}   # each customer has a regular technician
    return sites, techs, regular


def main() -> None:
    sites, techs, regular = setup()

    history: list[PastJob] = []
    for i in range(1, N_HISTORY + 1):
        j = one_job(f"J{i}", sites, techs, regular)
        mrng = random.Random(f"{SEED}:J{i}:manager")
        summer = j["date"].month in (6, 7, 8)
        no_diff = j["site"].city in NO_DIFF_CITIES and "nodiff" not in OFF
        lines = []
        for l in j["true_lines"]:
            forgot = l.code in j["omitted"] or (l.code == "MILJ" and "DEPA" in j["omitted"])
            if forgot:
                # The service manager patches invoices from experience: big
                # misses are noticed more than a can of spray, and in the
                # summer rush much less gets patched at all.
                p = (0.85 if l.amount_sek >= 1000 else 0.55) * (0.6 if summer else 1.0)
                if "manager" in OFF:
                    p = 0.70
                if mrng.random() > p:
                    continue
                l.source = "history" if no_diff else "manager"
            lines.append(l)
        if any(l.code == "MILJ" for l in lines) and not any(l.code == "DEPA" for l in lines):
            lines = [l for l in lines if l.code != "MILJ"]
        jt = j["job_type"] if mrng.random() > 0.08 or "mislabel" in OFF else "alarm"   # some jobs are filed as "felsökning"
        history.append(PastJob(job_id=f"J-{i:04d}", date=j["date"].isoformat(), technician_id=j["tech"],
                               site_id=j["site"].site_id, plant_id=j["plant"].plant_id, job_type=jt,
                               note=j["note"], lines=lines, total_sek=round(sum(l.amount_sek for l in lines), 2)))
    history.sort(key=lambda j: j.date)

    holdout: list[HoldoutJob] = []
    for i in range(1, N_HOLDOUT + 1):
        j = one_job(f"H{i}", sites, techs, regular)
        holdout.append(HoldoutJob(job_id=f"H-{i:03d}", date=(date(2026, 12, 1) + timedelta(days=i % 9)).isoformat(),
                                  technician_id=j["tech"], site_id=j["site"].site_id,
                                  plant_id=j["plant"].plant_id, job_type=j["job_type"], note=j["note"], note_sv=j["note_sv"],
                                  true_lines=j["true_lines"], omitted_codes=j["omitted"], next_step=j["next"],
                                  said_codes=j["said"], jargon_codes=j["jargon"], decoys=j["decoys"],
                                  style=j["hb"].style, true_labour_hours=j["hours"]))

    # Demo notes for the app: the clearer speakers, one to three per job type,
    # preferring jobs with a planted miss so the demo shows a catch.
    demo, seen = [], {}
    for h in sorted(holdout, key=lambda h: (-len(h.omitted_codes), h.job_id)):
        if h.style in ("tidy", "clock", "l2") and seen.get(h.job_type, 0) < 3 and len(demo) < 18:
            seen[h.job_type] = seen.get(h.job_type, 0) + 1
            demo.append({"job_id": h.job_id, "site_id": h.site_id, "plant_id": h.plant_id,
                         "technician_id": h.technician_id, "job_type": h.job_type, "note": h.note, "note_sv": h.note_sv})
    # Swedish test notes to read aloud for speech-to-text: every speaking style.
    test_notes, per_style = [], {}
    for h in holdout:
        if per_style.get(h.style, 0) < 4 and len(test_notes) < 20:
            per_style[h.style] = per_style.get(h.style, 0) + 1
            test_notes.append({"job_id": h.job_id, "style": h.style, "technician": next(t.name for t in techs if t.technician_id == h.technician_id),
                               "note_sv": h.note_sv, "note_en": h.note, "planted_misses": h.omitted_codes,
                               "decoys": [d["code"] for d in h.decoys]})

    OUT.mkdir(exist_ok=True)
    dump = lambda name, objs: (OUT / name).write_text(
        json.dumps([o.model_dump() if hasattr(o, "model_dump") else o for o in objs], ensure_ascii=False, indent=1), encoding="utf-8")
    dump("price_list.json", PRICE_ITEMS)
    dump("sites.json", sites)
    dump("technicians.json", techs)
    dump("technician_habits.json", [{"technician_id": t.technician_id, "name": t.name, **asdict(HABITS[t.technician_id])} for t in techs])
    dump("history.json", history)
    dump("holdout.json", holdout)
    dump("demo_notes.json", demo)
    dump("test_notes_sv.json", test_notes)

    missed = sum(l.amount_sek for h in holdout for l in h.true_lines if l.code in h.omitted_codes or (l.code == "MILJ" and "DEPA" in h.omitted_codes))
    print(f"sites={len(sites)} plants={sum(len(s.plants) for s in sites)} technicians={len(techs)}")
    print(f"history={len(history)} jobs, {sum(j.total_sek for j in history):,.0f} SEK billed, "
          f"{sum(l.source == 'manager' for j in history for l in j.lines)} manager-added lines visible")
    print(f"holdout={len(holdout)} jobs, {sum(len(h.omitted_codes) for h in holdout)} planted misses worth {missed:,.0f} SEK, "
          f"{sum(len(h.decoys) for h in holdout)} decoys, {sum(len(h.jargon_codes) for h in holdout)} items said in jargon")


if __name__ == "__main__":
    main()

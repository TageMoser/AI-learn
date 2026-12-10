"""Synthetic data generator.

Makes one fictional refrigeration service company: sites, plants, technicians,
about 300 past jobs with invoices, and 60 held-back jobs where the engineer's
note leaves out things we know were done (the "planted misses").

Run:  python -m data.generate          (from the repo root)
Output goes to data/generated/*.json and is committed, so the deployed app and
the catch-rate numbers are reproducible. Everything is seeded.

Nothing here is real customer data. Names of sites and people are made up.
"""
from __future__ import annotations

import json
import random
from datetime import date, timedelta
from pathlib import Path

from app.catalog import PRICE, PRICE_ITEMS, line_amount
from app.models import HoldoutJob, InvoiceLine, PastJob, Plant, Site, Technician

SEED = 20261210
OUT = Path(__file__).parent / "generated"
N_HISTORY = 300
N_HOLDOUT = 100

# ---------------------------------------------------------------- the company

TECH_NAMES = ["Johan Lindqvist", "Emil Sandberg", "Sara Öhman", "Mattias Berglund", "Oskar Nyström",
              "Amir Haddad", "Linnea Forsberg", "Peter Hellström", "Jonas Ek", "Karin Wallin",
              "Daniel Sjöberg", "Marko Nieminen"]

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

PLANTS_BY_SEGMENT = {
    "livsmedel": [("Kylaggregat mejerikyl", ["R449A", "R744", "R744"]), ("Frysaggregat frysgondoler", ["R449A", "R744", "R404A"]),
                  ("Kylmöbel chark", ["R290", "R449A"]), ("Kylrum frukt och grönt", ["R449A", "R744"])],
    "fastighet": [("Kylmaskin komfortkyla", ["R449A", "R290"]), ("Kylaggregat serverrum", ["R449A", "R290"]),
                  ("Kylrum restaurangkök", ["R449A", "R404A"])],
    "industri": [("Frysrum lager", ["R449A", "R744", "R404A"]), ("Processkyla linje 1", ["R449A", "R744"]),
                 ("Kylrum råvaror", ["R449A", "R404A"]), ("Processkyla linje 2", ["R449A", "R744"])],
}
MANUFACTURERS = ["Carrier", "Bitzer", "Danfoss", "Advansor", "Copeland"]

# ---------------------------------------------------------------- job recipes
# item = (code, probability it was really used, qty choices, probability the
#         engineer forgets to say it, code it depends on or None)
# "REF" = the plant's refrigerant. "VALVE" = TXV or EXV.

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

# ---------------------------------------------------------------- Swedish text

NUM_SV = {1: "en", 2: "två", 3: "tre", 4: "fyra", 5: "fem", 6: "sex", 7: "sju", 8: "åtta", 9: "nio",
          10: "tio", 11: "elva", 12: "tolv"}


def hours_sv(h: float, rng: random.Random) -> str:
    whole, half = int(h), (h % 1) >= 0.5
    if rng.random() < 0.4:                                   # digits, as STT often writes them
        return f"{str(h).replace('.', ',') if half else whole} {'timme' if h == 1 else 'timmar'}"
    if h == 0.5:
        return "en halvtimme"
    if half:
        return f"{NUM_SV[whole]} och en halv timme"
    return "en timme" if whole == 1 else f"{NUM_SV[whole]} timmar"


def qty_sv(q: float, unit_word: str, rng: random.Random) -> str:
    q = int(q)
    return f"{q} {unit_word}" if rng.random() < 0.4 else f"{NUM_SV.get(q, str(q))} {unit_word}"


REF_SPOKEN = {"R449A": ["R449A", "449"], "R404A": ["R404A", "404"], "R744": ["koldioxid", "CO2"], "R290": ["propan", "R290"]}

INTRO = {
    "leak_search": ["Läcksökning på {plant} hos {site}.", "Var hos {site}, {plant} tappade tryck så jag gjorde en läcksökning.",
                    "{site}, {plant}. Lågt tryck i systemet, gjorde läcksökning."],
    "exp_valve": ["Dålig kyleffekt på {plant} hos {site}, överhettningen var alldeles för hög.",
                  "{plant} på {site} höll inte temperaturen, hög överhettning på förångaren.",
                  "Var hos {site}. {plant} gav för dålig kyleffekt, överhettningen låg fel."],
    "compressor": ["Kompressorhaveri på {plant} hos {site}.", "{site}, {plant}. Kompressorn hade skurit."],
    "fan_motor": ["Fläkten i förångaren på {plant} hos {site} stod still.", "{site}, {plant}. Förångarfläkten gick inte, lagret hade skurit."],
    "sensor": ["Avfrostningsfel på {plant} hos {site}.", "{site}, {plant}. Avfrostningen fungerade inte och det var is på förångaren."],
    "preventive": ["Förebyggande underhåll på {plant} hos {site}. Gick igenom anläggningen och kollade tryck och temperaturer.",
                   "Årsservice på {plant} hos {site}. Kontrollerade drifttryck, temperaturer och elkopplingar."],
    "alarm": ["Larmutryckning till {site}, högtryckslarm på {plant}.", "Larm från {plant} hos {site}, anläggningen hade löst ut.",
              "Utryckning på larm till {site}, {plant} stod still."],
}
FINDING = {
    "leak_search": ["Hittade läckage vid en lödskarv på sugledningen.", "Läckan satt i en flänskoppling vid kondensorn.",
                    "Hittade en läcka på en schraderventil.", "Det läckte vid en koppling på vätskeledningen."],
    "alarm": ["Återställde larmet och kontrollerade driften.", "Felsökte i elskåpet och fick igång anläggningen igen.",
              "Kondensorn var igensatt, gjorde rent och startade om."],
}
SAID = {  # how the engineer mentions an item, when they remember to
    "LSPR": ["Sprejade skarvarna med läckspray.", "Använde läcksökningsspray på kopplingarna.", "Gick över kopplingarna med läckspray."],
    "KVAV": ["Tryckprovade med kvävgas.", "Tryckprovade systemet med kväve."],
    "LOD": ["Lödde om skarven med silverlod.", "Lödde in det nya med silverlod."],
    "RENG": ["Rengjorde kondensorn med rengöringsmedel.", "Tvättade kondensorn med rengöringsmedel."],
    "FILT": ["Bytte torkfilter.", "Satte i ett nytt torkfilter."],
    "TXV": ["Bytte expansionsventilen.", "Bytte den termostatiska expansionsventilen."],
    "EXV": ["Bytte den elektroniska expansionsventilen."],
    "FMOT": ["Bytte fläktmotorn.", "Monterade en ny fläktmotor."],
    "KOMP": ["Bytte kompressorn.", "Monterade en ny kompressor."],
    "KONT": ["Bytte kontaktorn till kompressorn.", "Kontaktorn var bränd så jag bytte den."],
    "PRESS": ["Bytte pressostaten.", "Högtryckspressostaten var trasig, bytte den."],
    "MAGV": ["Bytte spolen på magnetventilen."],
}
VALVE_NOT_SAID = ["Fick ordning på överhettningen och nu håller den temperaturen.", "Efter åtgärd ligger överhettningen rätt igen."]
VALVE_NOT_USED = ["Justerade överhettningen på ventilen och rengjorde silen, sen gick den bra.",
                  "Ventilen satt bara fel inställd, justerade överhettningen."]
TIME = ["Tog {h}.", "Var på plats i {h}.", "Totalt {h} arbete.", "Det blev {h} på plats."]
DEPOT = ["Åkte förbi depån efteråt och lämnade spilloljan och skrotet, det tog {h}.",
         "Sen {h} på depån med skrot och spillolja.", "Lämnade de gamla delarna och spilloljan på depån, {h}."]
NEXT = {
    "leak_search": ["Om det läcker igen behöver hela rörsträckan bytas.", "Föreslår uppföljande läckkontroll om en månad.", ""],
    "exp_valve": ["Håller den inte temperaturen får vi titta på förångaren.", "Kolla överhettningen igen vid nästa service.", ""],
    "compressor": ["Oljeprov bör tas om tre månader.", "Återbesök om en vecka för att kontrollera oljenivån."],
    "fan_motor": ["Den andra fläktmotorn låter också illa och bör bytas snart.", ""],
    "sensor": ["Om isbildningen kommer tillbaka får vi kolla avfrostningselementet.", ""],
    "preventive": ["Kondensorfläkten börjar bli sliten, byte bör planeras.", "Inga anmärkningar, nästa service om ett år.", ""],
    "alarm": ["Kommer larmet tillbaka behöver kondensorn tvättas ordentligt.", "Kunden bör hålla rent runt aggregatet.", ""],
}


def make_note(rng, job_type, site, plant, said_items, hours, depot_hours_said, valve_truth, valve_said) -> tuple[str, str]:
    p = [rng.choice(INTRO[job_type]).format(plant=plant.name_sv.lower(), site=site.name)]
    if job_type in FINDING:
        p.append(rng.choice(FINDING[job_type]))
    if job_type == "exp_valve" and not valve_truth:
        p.append(rng.choice(VALVE_NOT_USED))
    for code, qty in said_items:
        if code in ("ARB", "RESA", "MILJ", "DEPA"):
            continue
        if code in REF_SPOKEN:
            p.append(f"Fyllde på {qty_sv(qty, 'kilo', rng)} {rng.choice(REF_SPOKEN[code])}.")
        elif code == "POE":
            p.append(f"Fyllde på {qty_sv(qty, 'liter', rng)} ny POE-olja.")
        elif code == "GIV":
            p.append("Bytte två givare." if qty == 2 else rng.choice(["Bytte avfrostningsgivaren.", "Bytte temperaturgivaren."]))
        else:
            p.append(rng.choice(SAID[code]))
    if job_type == "exp_valve" and valve_truth and not valve_said:
        p.append(rng.choice(VALVE_NOT_SAID))
    p.append(rng.choice(TIME).format(h=hours_sv(hours, rng)))
    if depot_hours_said:
        p.append(rng.choice(DEPOT).format(h=hours_sv(depot_hours_said, rng)))
    nxt = rng.choice(NEXT[job_type])
    if nxt:
        p.append(nxt)
    return " ".join(p), nxt


# ---------------------------------------------------------------- generation

def mk_line(code: str, qty: float, source="history") -> InvoiceLine:
    it = PRICE[code]
    return InvoiceLine(code=code, description=it.name_sv, qty=qty, unit=it.unit,
                       unit_price_sek=it.unit_price_sek, amount_sek=line_amount(code, qty), source=source)


def build_sites(rng) -> list[Site]:
    sites = []
    for i, (name, customer, segment, city) in enumerate(SITE_SEED, 1):
        sid = f"S-{i:03d}"
        plants = []
        for k, (pname, refs) in enumerate(rng.sample(PLANTS_BY_SEGMENT[segment], rng.choice([1, 2, 2, 3])), 1):
            plants.append(Plant(plant_id=f"{sid}-P{k}", site_id=sid, name_sv=pname, manufacturer=rng.choice(MANUFACTURERS),
                                refrigerant=rng.choice(refs), installed_year=rng.randint(2008, 2024)))
        sites.append(Site(site_id=sid, name=name, customer=customer, segment=segment, city=city, plants=plants))
    return sites


def random_date(rng) -> date:
    """12 months back from Dec 2026, with a summer peak (heatwaves break chillers)."""
    while True:
        d = date(2025, 12, 1) + timedelta(days=rng.randint(0, 364))
        weight = 1.0 + (1.2 if d.month in (6, 7, 8) else 0.0)
        if d.weekday() < 5 and rng.random() < weight / 2.2:
            return d


def one_job(rng, sites, techs):
    """Returns the ground truth for one job: what was done and what was said."""
    site = rng.choice(sites)
    plant = rng.choice(site.plants)
    job_type = rng.choices(list(RECIPES), weights=[r["weight"] for r in RECIPES.values()])[0]
    rec = RECIPES[job_type]
    hours = rng.randrange(int(rec["hours"][0] * 2), int(rec["hours"][1] * 2) + 1) / 2

    truth: list[tuple[str, float]] = []      # everything really used
    omitted: list[str] = []                  # really used, but not said
    present: set[str] = set()
    for code, p, qtys, forget, needs in rec["items"]:
        if needs and needs not in present:
            continue
        if isinstance(p, dict):
            p = p[site.segment]
        if rng.random() >= p:
            continue
        present.add(code)
        real = code
        if code == "REF":
            real = plant.refrigerant
        elif code == "VALVE":
            real = rng.choices(["TXV", "EXV"], weights=[0.7, 0.3])[0]
        qty = rng.choice(qtys)
        if real == "R744":
            qty *= 3                          # CO2 systems take much larger charges
        truth.append((real, qty))
        if rng.random() < forget:
            omitted.append(real)

    said = [(c, q) for c, q in truth if c not in omitted]
    depot = next((q for c, q in truth if c == "DEPA"), 0)
    depot_said = 0 if "DEPA" in omitted else depot
    valve_truth = any(c in ("TXV", "EXV") for c, _ in truth)
    valve_said = any(c in ("TXV", "EXV") for c, _ in said)
    note, nxt = make_note(rng, job_type, site, plant, said, hours, depot_said, valve_truth, valve_said)

    true_lines = [mk_line("ARB", hours), mk_line("RESA", 1)] + [mk_line(c, q) for c, q in truth]
    if depot:
        true_lines.append(mk_line("MILJ", 1))
    return dict(site=site, plant=plant, job_type=job_type, tech=rng.choice(techs), date=random_date(rng),
                note=note, next=nxt, true_lines=true_lines, omitted=omitted)


def main() -> None:
    rng = random.Random(SEED)
    sites = build_sites(rng)
    techs = [Technician(technician_id=f"T-{i:02d}", name=n) for i, n in enumerate(TECH_NAMES, 1)]

    history: list[PastJob] = []
    for i in range(1, N_HISTORY + 1):
        j = one_job(rng, sites, techs)
        # Real history is imperfect too: the service manager catches about 70%
        # of what the engineer forgot, the rest was never billed.
        # Lines the manager added afterwards are marked source="manager": a real
        # export has the same signal as the diff between work order and invoice.
        lost = {c for c in j["omitted"] if rng.random() > 0.70}
        lines = [l for l in j["true_lines"] if l.code not in lost and not (l.code == "MILJ" and "DEPA" in lost)]
        for l in lines:
            if l.code in j["omitted"] or (l.code == "MILJ" and "DEPA" in j["omitted"]):
                l.source = "manager"
        history.append(PastJob(job_id=f"J-{i:04d}", date=j["date"].isoformat(), technician_id=j["tech"].technician_id,
                               site_id=j["site"].site_id, plant_id=j["plant"].plant_id, job_type=j["job_type"],
                               note_sv=j["note"], lines=lines, total_sek=round(sum(l.amount_sek for l in lines), 2)))
    history.sort(key=lambda j: j.date)

    holdout: list[HoldoutJob] = []
    for i in range(1, N_HOLDOUT + 1):
        j = one_job(rng, sites, techs)
        holdout.append(HoldoutJob(job_id=f"H-{i:03d}", date=(date(2026, 12, 1) + timedelta(days=i % 9)).isoformat(),
                                  technician_id=j["tech"].technician_id, site_id=j["site"].site_id,
                                  plant_id=j["plant"].plant_id, job_type=j["job_type"], note_sv=j["note"],
                                  true_lines=j["true_lines"], omitted_codes=j["omitted"], next_step_sv=j["next"]))

    # 18 notes to read aloud when testing Swedish speech-to-text: a spread of
    # job types, preferring ones with a planted miss so the demo shows a catch.
    demo, seen = [], {}
    for h in sorted(holdout, key=lambda h: -len(h.omitted_codes)):
        if seen.get(h.job_type, 0) < 3 and len(demo) < 18:
            seen[h.job_type] = seen.get(h.job_type, 0) + 1
            demo.append({"job_id": h.job_id, "site_id": h.site_id, "plant_id": h.plant_id,
                         "technician_id": h.technician_id, "job_type": h.job_type, "note_sv": h.note_sv})

    OUT.mkdir(exist_ok=True)
    dump = lambda name, objs: (OUT / name).write_text(
        json.dumps([o.model_dump() if hasattr(o, "model_dump") else o for o in objs], ensure_ascii=False, indent=1), encoding="utf-8")
    dump("price_list.json", PRICE_ITEMS)
    dump("sites.json", sites)
    dump("technicians.json", techs)
    dump("history.json", history)
    dump("holdout.json", holdout)
    dump("demo_notes.json", demo)

    missed = sum(l.amount_sek for h in holdout for l in h.true_lines if l.code in h.omitted_codes or (l.code == "MILJ" and "DEPA" in h.omitted_codes))
    print(f"sites={len(sites)} plants={sum(len(s.plants) for s in sites)} technicians={len(techs)}")
    print(f"history={len(history)} jobs, {sum(j.total_sek for j in history):,.0f} SEK billed")
    print(f"holdout={len(holdout)} jobs, {sum(len(h.omitted_codes) for h in holdout)} planted misses worth {missed:,.0f} SEK")


if __name__ == "__main__":
    main()

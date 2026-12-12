"""Photos that build the site's memory.

A technician who has just finished a job can add one or two photos. A vision
model reads what the photo shows (what the unit is, the rating plate, visible
parts and faults) and where it is (roof, plant room, signs, room numbers). That
is saved on the job, so every job report also tells the next technician where
the unit is now and what it is. When the photo shows the unit somewhere else
than last time, it is marked as moved.

Customers that ban cameras can switch photos off per site. The job then still
feeds the memory from the voice note, if the technician says where the unit is.

With no AI key the demo stand-in fills in the analysis from the unit register
and from what the technician typed with the photo, so the flow and the site
memory can be shown without a key. It never looks at the image.
"""
from __future__ import annotations

import base64
import hashlib
import json
import re
from datetime import datetime

from . import config, store
from .catalog import PRICE
from .models import DraftWorkOrder, JobPhoto, PhotoAnalysis, Plant

MAX_PHOTO_BYTES = 6 * 1024 * 1024        # a phone photo is 2-5 MB; the app should shrink it first (see PR notes)

# --------------------------------------------------------------- image type
_HEIC = re.compile(rb"^....ftyp(heic|heix|hevc|mif1|msf1)")


def image_type(data: bytes) -> str | None:
    """The image type from its first bytes. The browser's own label is not trusted."""
    if data[:3] == b"\xff\xd8\xff":
        return "image/jpeg"
    if data[:8] == b"\x89PNG\r\n\x1a\n":
        return "image/png"
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "image/webp"
    return None


def is_heic(data: bytes) -> bool:
    return bool(_HEIC.match(data[:16]))


# ----------------------------------------------------------- vision model
SYSTEM = """You look at a photo a refrigeration or heat-pump technician took on site, right after a service job.
Reply with ONLY a JSON object with exactly these fields:
{"equipment_type": str, "manufacturer": str, "model": str, "serial_number": str, "refrigerant": str,
 "components": [str], "location": str, "location_cues": [str], "condition": [str], "plate_text": str,
 "confidence": number}

Rules:
- Report only what you can see in the photo. Use "" or [] for anything you cannot see. Never guess a brand, model or serial.
- equipment_type: what the main unit is, in a few English words (for example "condensing unit", "plug-in display case",
  "air-to-water heat pump", "CO2 booster rack", "chiller", "evaporator", "electrical panel").
- manufacturer, model, serial_number, refrigerant: only as printed on a rating plate or label you can read.
  Write refrigerants like R449A, R404A, R290, R744.
- plate_text: the readable text of the rating plate, verbatim, or "".
- components: visible parts worth knowing next time (compressor type, sight glass, filter drier, fans, valves, controller).
- location: one short line on where the unit is, from what the photo shows (roof, basement plant room, loading dock,
  back of shop, outdoors by a wall), plus any building, floor or room name you can read. "" if the photo does not show it.
- location_cues: the visible things the location is read from: signs, door numbers, labels, landmarks.
- condition: visible faults only (oil stains, ice build-up, corrosion, damaged insulation, loose cables), or [].
- confidence: 0 to 1, how clearly the photo shows the unit.
- The technician's own words about the photo, if any, come with it. Use them to understand the photo, but do not
  copy a brand, model or serial from them into the plate fields unless you can see it.
- Write in English, even if signs are in Swedish."""

_THINK = re.compile(r"<think>.*?</think>", re.DOTALL | re.IGNORECASE)


def _strs(v) -> list[str]:
    if isinstance(v, str):
        v = [v] if v.strip() else []
    return [str(x).strip() for x in (v or []) if str(x).strip()][:12]


def _refrigerant(v: str) -> str:
    """'R-449A', 'r449a' -> 'R449A', so it compares with the unit register."""
    t = re.sub(r"[\s\-]", "", str(v or "")).upper()
    if t in ("CO2", "R744"):
        return "R744"
    return t if re.fullmatch(r"R\d{2,4}[A-Z]?", t) else str(v or "").strip()


def parse_reply(text: str) -> PhotoAnalysis:
    """The model's reply as clean fields, repaired field by field like the note parser."""
    text = _THINK.sub("", text or "")
    start, end = text.find("{"), text.rfind("}")
    if start < 0 or end <= start:
        raise ValueError(f"no JSON object in reply: {text[:120]!r}")
    d = json.loads(text[start:end + 1])
    try:
        conf = float(d.get("confidence") or 0)
    except (TypeError, ValueError):
        conf = 0.0
    s = lambda k: str(d.get(k) or "").strip()[:300]
    return PhotoAnalysis(equipment_type=s("equipment_type"), manufacturer=s("manufacturer"), model=s("model"),
                         serial_number=s("serial_number"), refrigerant=_refrigerant(s("refrigerant")),
                         components=_strs(d.get("components")), location=s("location"),
                         location_cues=_strs(d.get("location_cues")), condition=_strs(d.get("condition")),
                         plate_text=str(d.get("plate_text") or "").strip()[:1000], confidence=max(0.0, min(conf, 1.0)))


def analyse(image: bytes, content_type: str, hint: str = "") -> tuple[PhotoAnalysis, int, int]:
    """One photo through the vision model. Returns (analysis, input tokens, output tokens)."""
    from .providers import _client
    url = f"data:{content_type};base64,{base64.b64encode(image).decode()}"
    user = [{"type": "image_url", "image_url": {"url": url}},
            {"type": "text", "text": f"The technician's words with the photo: {hint}" if hint else
             "No words from the technician with this photo."}]
    r = _client(config.AI_BASE_URL, config.AI_API_KEY).with_options(timeout=30, max_retries=0).chat.completions.create(
        model=config.VISION_MODEL, temperature=0, max_tokens=700, response_format={"type": "json_object"},
        messages=[{"role": "system", "content": SYSTEM}, {"role": "user", "content": user}])
    u = r.usage
    return parse_reply(r.choices[0].message.content or ""), (u.prompt_tokens if u else 0), (u.completion_tokens if u else 0)


def vision_sek(tokens_in: int, tokens_out: int) -> float:
    return (tokens_in * config.VISION_EUR_PER_M_IN + tokens_out * config.VISION_EUR_PER_M_OUT) / 1e6 * config.SEK_PER_EUR


# ------------------------------------------------------------- demo stand-in
_TYPES = [("heat pump", "heat pump", ["compressor", "plate heat exchanger", "circulation pump", "controller display"]),
          ("chiller", "chiller", ["scroll compressors", "condenser fans", "controller display"]),
          ("co2", "CO2 booster rack", ["transcritical compressors", "gas cooler piping", "high-pressure valve"]),
          ("ammonia", "ammonia compressor package", ["screw compressor", "oil separator", "pressure gauges"]),
          ("display", "plug-in display case", ["condensing unit in base", "evaporator fan", "temperature display"]),
          ("server", "close-control cooling unit", ["scroll compressor", "EC fans", "controller display"]),
          ("process", "process chiller", ["compressor", "plate heat exchanger", "pump"]),
          ("", "condensing unit", ["scroll compressor", "condenser fan", "sight glass", "filter drier"])]
_PLACES = ["Plant room, basement, next to the goods lift", "Roof, east side beside the ventilation housing",
           "Outdoors behind the loading dock", "Machine room off the back corridor, door marked 'Teknik'",
           "Technical room on floor 2, above the shop"]


def demo_analysis(plant: Plant, hint: str, last_location: str) -> PhotoAnalysis:
    """What the demo shows without a key. Built from the register and the
    technician's words, never from the image, and marked as demo on the job."""
    low = plant.name.lower()
    kind, parts = next((k, p) for key, k, p in _TYPES if key in low)
    said = location_in(hint) or (hint.strip() if hint and _looks_like_place(hint) else "")
    seed = int(hashlib.sha1(plant.plant_id.encode()).hexdigest(), 16)
    where = said or last_location or _PLACES[seed % len(_PLACES)]
    return PhotoAnalysis(equipment_type=kind, manufacturer=plant.manufacturer, refrigerant=plant.refrigerant,
                         components=parts, location=where, location_cues=[], condition=[], confidence=0.5)


# ------------------------------------------------------- location from words
_PLACE_WORDS = (r"roof|rooftop|basement|cellar|plant room|machine room|engine room|technical room|loading dock|"
                r"goods entrance|back yard|backyard|corridor|stairwell|attic|outdoors|"
                r"building (?:[a-z]|\d+[a-z]?)|house (?:[a-z]|\d+[a-z]?)|block (?:[a-z]|\d+[a-z]?)|floor \d+|level -?\d+|room \d+[a-z]?|"
                r"taket|tak|källaren|källare|maskinrum(?:met)?|teknikrum(?:met)?|fläktrum(?:met)?|lastkaj(?:en)?|"
                r"varumottagning(?:en)?|innergård(?:en)?|vinden|utomhus|hus (?:[a-z]|\d+[a-z]?)|byggnad (?:[a-z]|\d+[a-z]?)|"
                r"plan \d+|våning \d+|rum \d+[a-z]?")
_PLACE = re.compile(rf"\b({_PLACE_WORDS})\b", re.IGNORECASE)
_CLAUSE = re.compile(r"[^.;!?\n]*", re.UNICODE)


def _looks_like_place(text: str) -> bool:
    return bool(_PLACE.search(text or ""))


def location_in(text: str) -> str:
    """The first sentence part of a note that says where the unit is, or "".
    The free fallback for the language model's `location` field."""
    for sentence in re.split(r"(?<=[.;!?])\s+|\n", text or ""):
        m = _PLACE.search(sentence)
        if not m:
            continue
        # keep the clause around the place word, trimmed to a readable length
        parts = [p.strip() for p in re.split(r",| and | but | och | men ", sentence) if p.strip()]
        hit = next((p for p in parts if _PLACE.search(p)), sentence.strip())
        return hit.rstrip(".;!? ")[:120]
    return ""


# ---------------------------------------------------- same place or moved?
_STOP = set("the a an of on in at by to next beside behind above below near side unit is was it this that "
            "och i på vid bakom bredvid ovanför under nära sidan den det är var".split())
_ID = re.compile(r"\b(building|house|block|hus|byggnad|floor|level|plan|våning|room|rum)\s+(-?\d+[a-z]?|[a-z])\b", re.I)
_SYN = {"cellar": "basement", "källaren": "basement", "källare": "basement", "taket": "roof", "tak": "roof",
        "rooftop": "roof", "maskinrum": "plantroom", "maskinrummet": "plantroom", "teknikrum": "plantroom",
        "teknikrummet": "plantroom", "lastkaj": "dock", "lastkajen": "dock", "outdoors": "outside", "utomhus": "outside",
        "hus": "building", "byggnad": "building", "house": "building", "block": "building", "våning": "floor",
        "plan": "floor", "level": "floor", "rum": "room"}


def _norm(text: str) -> str:
    t = (text or "").lower().replace("plant room", "plantroom").replace("machine room", "plantroom") \
        .replace("engine room", "plantroom").replace("technical room", "plantroom").replace("loading dock", "dock")
    return " ".join(_SYN.get(w, w) for w in re.findall(r"[a-z0-9åäö\-]+", t))


def same_place(a: str, b: str) -> bool | None:
    """True if two descriptions name the same place, False if they clearly
    do not, None if one is empty. Named buildings, floors and rooms decide
    first ("building A" vs "building B" is a move whatever else matches);
    otherwise the descriptions must share enough of their words."""
    a, b = _norm(a), _norm(b)
    if not a or not b:
        return None
    ids_a, ids_b = dict(_ID.findall(a)), dict(_ID.findall(b))
    for k in ids_a.keys() & ids_b.keys():
        if ids_a[k] != ids_b[k]:
            return False
    wa = {w for w in a.split() if w not in _STOP}
    wb = {w for w in b.split() if w not in _STOP}
    if not wa or not wb:
        return None
    if ids_a.keys() & ids_b.keys():
        return True
    overlap = len(wa & wb) / min(len(wa), len(wb))
    return overlap >= 0.5


# ------------------------------------------------------- register checks
def register_checks(a: PhotoAnalysis, plant: Plant) -> list[str]:
    """Where the photo disagrees with the unit register: either the register is
    out of date or the technician picked the wrong unit. Shown, never fixed silently."""
    out = []
    if a.manufacturer and plant.manufacturer and plant.manufacturer.lower() not in a.manufacturer.lower() \
            and a.manufacturer.lower() not in plant.manufacturer.lower():
        out.append(f"Plate says {a.manufacturer}, register says {plant.manufacturer}.")
    if a.refrigerant and plant.refrigerant and a.refrigerant != plant.refrigerant and re.fullmatch(r"R\d+[A-Z]?", a.refrigerant):
        known = " (not on the price list)" if a.refrigerant not in PRICE else ""
        out.append(f"Plate says {a.refrigerant}{known}, register says {plant.refrigerant}.")
    return out


# ----------------------------------------------------------- site memory
def _jobs_for_site(site_id: str) -> list[DraftWorkOrder]:
    return sorted((j for j in store.JOBS.values() if j.site_id == site_id), key=lambda j: j.created_at)


def sightings(plant_id: str, before: DraftWorkOrder | None = None) -> list[dict]:
    """Every time a job said or showed where this unit is, oldest first.
    before: only what was known before that job (not the job itself)."""
    plant = store.PLANTS[plant_id]
    out = []
    for j in _jobs_for_site(plant.site_id):
        if before and (j.job_id == before.job_id or j.created_at > before.created_at):
            continue
        for p in j.photos:
            if p.plant_id == plant_id and p.analysis.location:
                out.append({"date": p.taken_at, "job_id": j.job_id, "technician_id": j.technician_id,
                            "location": p.analysis.location, "source": "photo", "photo_id": p.photo_id})
        if j.plant_id == plant_id and j.location_said and not any(p.plant_id == plant_id and p.analysis.location for p in j.photos):
            out.append({"date": j.created_at, "job_id": j.job_id, "technician_id": j.technician_id,
                        "location": j.location_said, "source": "voice"})
    return sorted(out, key=lambda s: s["date"])


def last_location(plant_id: str, before: DraftWorkOrder | None = None) -> str:
    s = sightings(plant_id, before)
    return s[-1]["location"] if s else ""


def plant_memory(plant_id: str) -> dict:
    """What the site memory knows about one unit: where it is now, how that
    was learned, when it moved, what its plate says and what photos exist."""
    plant = store.PLANTS[plant_id]
    seen = sightings(plant_id)
    moves, prev = [], None
    for s in seen:
        if prev and same_place(prev["location"], s["location"]) is False:
            moves.append({"date": s["date"][:10], "job_id": s["job_id"], "from": prev["location"], "to": s["location"]})
        prev = s
    photos, identity, condition = [], {}, []
    for j in _jobs_for_site(plant.site_id):
        for p in j.photos:
            if p.plant_id != plant_id:
                continue
            a = p.analysis
            photos.append({"photo_id": p.photo_id, "job_id": j.job_id, "date": p.taken_at[:10],
                           "image_kept": p.image_kept, "analysed_by": p.analysed_by, "location": a.location,
                           "equipment_type": a.equipment_type, "condition": a.condition, "checks": p.checks})
            for k in ("equipment_type", "manufacturer", "model", "serial_number", "refrigerant", "plate_text"):
                if getattr(a, k):
                    identity[k] = getattr(a, k)              # the latest photo that shows it wins
            if a.components:
                identity["components"] = a.components
            condition = a.condition or condition
    checks = register_checks(PhotoAnalysis(**{k: v for k, v in identity.items() if k != "components"}), plant)
    now = seen[-1] if seen else None
    return {"plant_id": plant_id, "plant_name": plant.name,
            "location": now["location"] if now else "", "location_date": now["date"][:10] if now else "",
            "location_source": now["source"] if now else "", "moves": moves,
            "identity": identity, "last_condition": condition, "register_checks": checks,
            "photos": list(reversed(photos)), "sightings": list(reversed(seen))}


def photos_allowed(site_id: str) -> bool:
    s = store.site_settings(site_id)
    if "photos_allowed" in s:
        return bool(s["photos_allowed"])
    return site_id not in config.NO_PHOTO_SITES


def site_memory(site_id: str) -> dict:
    site = store.SITES[site_id]
    return {"site_id": site_id, "site_name": site.name, "customer": site.customer, "city": site.city,
            "photos_allowed": photos_allowed(site_id), "photo_policy_note": store.site_settings(site_id).get("note", ""),
            "plants": [plant_memory(p.plant_id) for p in site.plants]}


def new_photo_id(job: DraftWorkOrder) -> str:
    return f"{job.job_id}-P{len(job.photos) + 1}-{datetime.now().strftime('%H%M%S%f')[:8]}"

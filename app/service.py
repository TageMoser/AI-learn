"""What the app can do, as plain functions.

Two front doors call these: the FastAPI server (app/main.py) and the in-browser
build (app/browser.py), which runs this same Python inside the web page so the
demo can be hosted as a static site with no server at all.
"""
from __future__ import annotations

import json
import re
from datetime import datetime

from . import config, matching, photos, pipeline, pricebook, providers, rules, store, tenant
from .catalog import PRICE, PRICE_ITEMS
from .matching import _group
from .models import JOB_TYPE_LABEL, DraftWorkOrder, PlantRecordEntry

MAX_AUDIO_BYTES = 8 * 1024 * 1024          # a 2 minute phone recording is well under 2 MB


# ---------------------------------------------------------------- AI budget
# A ceiling on paid calls, so a public link can't run up a bill. Counted per
# company, so one company can't use up another's budget. Without Postgres it is
# per instance too (a hard cap times the few instances a demo ever gets).
_spent: dict[tuple[str, str], float] = {}
_BYTES_PER_AUDIO_SECOND = 4000       # ~32 kbit/s Opus; the client's own duration is not trusted for billing


def _today() -> str:
    return datetime.now().date().isoformat()


def spent_today() -> float:
    if store.PG:                         # one budget for all instances, not one each
        return store.db.spent(_today())
    return _spent.get((tenant.current(), _today()), 0.0)


def _charge(sek: float) -> None:
    if store.PG:
        if sek > 0:
            store.db.charge(_today(), sek)
        return
    _spent[(tenant.current(), _today())] = spent_today() + max(0.0, sek)


def _ai_ok() -> bool:
    return not config.MOCK and spent_today() < config.AI_BUDGET_SEK_PER_DAY


def _stt_sek(seconds: float) -> float:
    return seconds / 60 * config.STT_EUR_PER_MIN * config.SEK_PER_EUR


def _audio_seconds(reported: float, audio: bytes) -> float:
    return max(float(reported or 0), len(audio) / _BYTES_PER_AUDIO_SECOND)


def _need_ai_budget() -> None:
    if not _ai_ok():
        raise ServiceError(429, "The AI budget for today is used up. Type the note or tap instead.")


def deploy_warnings() -> list[str]:
    out = []
    if store.storage() == "memory-per-instance":
        out.append("Jobs are kept per server instance: a job made on one device may be missing on another. "
                   "Set DATABASE_URL (Supabase Postgres, see docs/eu-hosting.md).")
    if store.PG and config.KEEP_PHOTOS and not store.filestore.ENABLED:
        out.append("Postgres is on but Supabase Storage is not: photos are read but not kept. "
                   "Set SUPABASE_URL and SUPABASE_SECRET_KEY.")
    if store.PG and store.SHARED:
        out.append("Both Postgres and Upstash Redis are set. Postgres is used; remove the KV_/UPSTASH_ variables.")
    if not config.MOCK and not config.DEMO_KEY:
        out.append("An AI key is set but DEMO_KEY is not: anyone with the link can spend AI money up to the daily budget.")
    if not config.DEMO_KEY:
        out.append("No DEMO_KEY: anyone with the link can reset the demo.")
    return out


class ServiceError(Exception):
    def __init__(self, status: int, message: str):
        super().__init__(message)
        self.status, self.message = status, message


def seed_demo_jobs() -> None:
    """Three finished drafts so the manager view is not empty on first open."""
    store.refresh()
    if store.JOBS:
        return
    # Three different job types, each with a planted miss, and none of them a
    # sample the phone offers: otherwise the first sample tapped in a demo shows
    # up twice in the manager's list.
    samples = {n["job_id"] for n in store.DEMO_NOTES}
    picks, types = [], set()
    for h in store.HOLDOUT:
        if h.job_id not in samples and h.omitted_codes and h.job_type not in types and len(picks) < 3:
            picks.append(h); types.add(h.job_type)
    for i, h in enumerate(picks):
        job = pipeline.create_job(technician_id=h.technician_id, site_id=h.site_id, plant_id=h.plant_id,
                                  transcript=h.note, audio_seconds=round(len(h.note.split()) / 2.3 + 2, 1),
                                  use_llm=False, job_id=f"N-{1001 + i}")
        used = {_group(l.code) for l in h.true_lines}
        while job.status == "questions":
            q = next(q for q in job.questions if q.answer is None)
            pipeline.answer(job, q.question_id, _group(q.code) in used, "tap")
        store.save(job)


def _job(job_id: str) -> DraftWorkOrder:
    job = store.get(job_id)
    if job is None:
        raise ServiceError(404, "Job not found")
    return job


def _view(job: DraftWorkOrder) -> dict:
    """A job plus the names a screen needs, so screens never join data themselves."""
    site, plant = store.SITES[job.site_id], store.PLANTS[job.plant_id]
    return {**job.model_dump(), "site_name": site.name, "customer": site.customer, "plant_name": plant.name,
            "technician_name": store.TECHS[job.technician_id].name, "job_type_label": JOB_TYPE_LABEL[job.job_type],
            "mock": config.MOCK, "photos_allowed": photos.photos_allowed(job.site_id),
            "place_choices": [{"plant_id": p, "label": f"{_site_of(p).name} · {store.PLANTS[p].name}"}
                              for p in job.place_options if p in store.PLANTS],
            "flags": [{"line": i, "flag": l.flag, "note": l.flag_note, "blocking": l.flag in pricebook.BLOCKING}
                      for i, l in enumerate(job.lines) if l.flag],
            "can_approve": not any(l.flag in pricebook.BLOCKING for l in job.lines)}


def _site_of(plant_id: str):
    return next(s for s in store.SITES.values() if any(p.plant_id == plant_id for p in s.plants))



def meta() -> dict:
    return {
        "company": tenant.current(), "mock": config.MOCK, "stt_model": config.STT_MODEL, "llm_model": config.LLM_MODEL,
        "technicians": [t.model_dump() for t in store.TECHS.values()],
        "sites": [{**s.model_dump(), "photos_allowed": photos.photos_allowed(s.site_id)} for s in store.SITES.values()],
        "vision_model": config.VISION_MODEL, "max_photos_per_job": config.MAX_PHOTOS_PER_JOB,
        "price_list": [p.model_dump(exclude={"spoken"}) for p in PRICE_ITEMS],
        "price_book": pricebook.book().summary(),
        "demo_notes": [{**n, "site_name": store.SITES[n["site_id"]].name, "plant_name": store.PLANTS[n["plant_id"]].name,
                        "job_type_label": JOB_TYPE_LABEL[n["job_type"]]} for n in store.DEMO_NOTES],
    }


def create_job(technician_id: str, site_id: str, plant_id: str, text: str = "", duration_seconds: float = 0,
               audio: bytes | None = None, filename: str = "note.webm") -> dict:
    """Create a draft from a voice note (audio) or from text (typed, or a demo note in mock mode)."""
    if technician_id not in store.TECHS or site_id not in store.SITES or plant_id not in store.PLANTS:
        raise ServiceError(400, "Unknown technician, site or unit")
    transcript, seconds = text.strip(), max(0.0, min(float(duration_seconds or 0), 600))
    paid = 0.0
    if audio is not None and not config.MOCK:
        if len(audio) > MAX_AUDIO_BYTES:
            raise ServiceError(413, "The recording is too long")
        _need_ai_budget()
        seconds = _audio_seconds(seconds, audio)
        paid += _stt_sek(seconds)
        try:
            transcript = providers.transcribe(audio, filename)
        except Exception as e:
            print(f"[stt] failed: {e!r}")
            _charge(paid)
            raise ServiceError(502, "Could not transcribe. Try again or type the note.")
    if not transcript:
        raise ServiceError(400, "No note yet: record, pick a sample or type")
    if not seconds:
        seconds = round(len(transcript.split()) / 2.3 + 2, 1)        # typed text: estimate speaking time
    _check_is_a_note(transcript)
    job = pipeline.create_job(technician_id=technician_id, site_id=site_id, plant_id=plant_id,
                              transcript=transcript, audio_seconds=seconds, use_llm=_ai_ok())
    _charge(paid + (job.cost.llm_sek if job.structured_by == "llm" else 0))
    _place_check(job)
    return _view(store.save(job))


# ---- "I went to ICA's cold store" on a job filed under a preschool's heat pump.
# The engineer picks the unit before talking, and picks wrong sometimes. If the
# note names a place that shares no word with the chosen site, ask, and offer
# the units that do match. Words that say nothing about which site it is are ignored.
_PLACE_NOISE = {"the", "and", "store", "shop", "site", "unit", "room", "their", "our", "butik", "butiken", "hos", "på", "cold", "ab"}


def _place_words(*texts: str) -> set[str]:
    return {w for t in texts for w in re.findall(r"[a-zåäö0-9]{3,}", re.sub(r"['’]s\b", "", t.lower()))} - _PLACE_NOISE


def _place_check(job: DraftWorkOrder) -> None:
    site, plant = store.SITES[job.site_id], store.PLANTS[job.plant_id]
    said = job.place_said
    if not said:                                    # no model: a site's full name in the note is enough to go on
        low = job.transcript.lower()
        named = [s for s in store.SITES.values() if s.name.lower() in low]
        said = named[0].name if named and site not in named else ""
    words = _place_words(said)
    if not words or words & _place_words(site.name, site.customer, site.city, plant.name):
        job.place_said, job.place_options = "", []
        return
    scored = []
    for s in store.SITES.values():
        hit = len(words & _place_words(s.name, s.customer, s.city))
        for p in s.plants:
            if hit:
                scored.append((hit * 2 + len(words & _place_words(p.name)) + 0.5 * (p.name == plant.name), p.plant_id))
    scored.sort(reverse=True)
    job.place_said, job.place_options = said, [pid for _, pid in scored[:3]]


def place(job_id: str, plant_id: str = "", ok: bool = True) -> dict:
    """The engineer's answer to "right unit?": yes, another unit, or no (flag it for the manager)."""
    job = _job(job_id)
    if job.status == "approved":
        raise ServiceError(400, "Already approved")
    if plant_id:
        if plant_id not in job.place_options or plant_id not in store.PLANTS:
            raise ServiceError(400, "Pick one of the units offered")
        job.plant_id = plant_id
        job.site_id = next(s.site_id for s in store.SITES.values() if any(p.plant_id == plant_id for p in s.plants))
        # questions from the old unit's history no longer apply; the model's own follow-ups still do
        job.questions = [q for q in job.questions if q.answer is not None or not q.evidence.similar_count]
        pipeline.add_questions(job)
        job.status = "questions" if any(q.answer is None for q in job.questions) else "review"
    elif not ok:
        job.work_done = f"{job.work_done.rstrip()} Engineer says this is the wrong unit: the note says \"{job.place_said}\"."
    job.place_said, job.place_options = "", []
    return _view(store.save(pipeline.recalc(job)))


# A note with no hours that opens like a question or ends in a question mark. Same test in static/engine.js.
_ONLY_A_QUESTION = re.compile(r"^(why|what|how come|who|which|are you|do you|did you|should i|varför|vad|vem|vilken|ska jag)\b|\?$", re.I)


def _check_is_a_note(text: str) -> None:
    """A note with no time, no materials and no known job words is not a work
    order ("hello", a pocket recording, Whisper's "Tack för att du tittade").
    Sending a 0-hour draft to the manager looks broken in a demo and wastes the
    manager's time in real use, so ask again instead."""
    fields = rules.extract(text)
    if not (fields.labour_hours or fields.depot_hours) and _ONLY_A_QUESTION.search(text.strip()):
        # "Why the hell would I use leak detection spray?" names a material, but it is not a job
        raise ServiceError(400, "That sounds like a question, not a job. Say what you did, what you used and how long it took.")
    if fields.labour_hours or fields.depot_hours or fields.materials:
        return
    words = re.findall(r"[a-zåäö]+", text.lower())
    if len(words) >= 8:                     # a real description with no numbers: let the manager fill in hours
        return
    raise ServiceError(400, "No job found in that note. Say what you did, what you used and how long it took.")


def get_job(job_id: str) -> dict:
    return _view(_job(job_id))


def _open_question(job_id: str, question_id: str) -> DraftWorkOrder:
    job = _job(job_id)
    if job.status == "approved" or not any(q.question_id == question_id for q in job.questions):
        raise ServiceError(400, "This question can't be answered")
    return job


def answer_tap(job_id: str, question_id: str, yes: bool) -> dict:
    job = _open_question(job_id, question_id)
    return _view(store.save(pipeline.answer(job, question_id, bool(yes), "tap")))


def answer_voice(job_id: str, question_id: str, duration_seconds: float, audio: bytes, filename: str = "answer.webm") -> dict:
    """A spoken ja/nej. Returns understood=false when unclear so the app asks for a tap."""
    if config.MOCK:
        raise ServiceError(400, "Voice answers need an API key. Tap Yes or No.")
    job = _open_question(job_id, question_id)
    if len(audio) > MAX_AUDIO_BYTES:
        raise ServiceError(413, "The recording is too long")
    _need_ai_budget()
    secs = _audio_seconds(duration_seconds, audio)
    _charge(_stt_sek(secs))
    try:
        heard = providers.transcribe(audio, filename)
    except Exception as e:
        print(f"[stt] failed: {e!r}")
        raise ServiceError(502, "Couldn't hear that. Tap Yes or No.")
    job.cost.stt_seconds += max(1.0, min(secs, 30))
    return _read_reply(job, question_id, heard, "voice")


def answer_text(job_id: str, question_id: str, text: str) -> dict:
    """A typed reply to a check question, in the engineer's own words."""
    job = _open_question(job_id, question_id)
    text = text.strip()[:400]
    if not text:
        raise ServiceError(400, "Tap Yes or No.")
    return _read_reply(job, question_id, text, "text")


def _read_reply(job: DraftWorkOrder, question_id: str, heard: str, via: str) -> dict:
    """Shared by typed and spoken replies. Unclear never adds a line: the app asks again."""
    q = next(q for q in job.questions if q.question_id == question_id)
    use_llm = _ai_ok()
    yes, tin, tout = pipeline.read_answer(q.text, heard, use_llm)
    before = job.cost.llm_sek
    job.cost.llm_input_tokens += tin
    job.cost.llm_output_tokens += tout
    if yes is None:
        out = _view(store.save(pipeline.recalc(job)))
        _charge(job.cost.llm_sek - before)
        ev = q.evidence
        return {**out, "understood": False, "heard": heard,
                "note": f"Asked because {pipeline._why(q)}. Tap Yes or No."}
    out = _view(store.save(pipeline.answer(job, question_id, yes, via)))
    _charge(job.cost.llm_sek - before)
    return {**out, "understood": True, "heard": heard}


def add_more(job_id: str, text: str = "", duration_seconds: float = 0, audio: bytes | None = None,
             filename: str = "more.webm") -> dict:
    """Something the engineer adds after the questions ("I also replaced the filter drier")."""
    job = _job(job_id)
    if job.status == "approved":
        raise ServiceError(400, "Already approved")
    text, seconds = text.strip(), max(0.0, min(float(duration_seconds or 0), 600))
    if audio is not None and not config.MOCK:
        if len(audio) > MAX_AUDIO_BYTES:
            raise ServiceError(413, "The recording is too long")
        _need_ai_budget()
        seconds = _audio_seconds(seconds, audio)
        _charge(_stt_sek(seconds))
        try:
            text = providers.transcribe(audio, filename)
        except Exception as e:
            print(f"[stt] failed: {e!r}")
            raise ServiceError(502, "Could not transcribe. Try again or type it.")
    if not text:
        raise ServiceError(400, "Nothing to add")
    before = job.cost.llm_sek
    use_llm = _ai_ok()
    added = pipeline.add_more(job, text, seconds or round(len(text.split()) / 2.3 + 1, 1), use_llm=use_llm)
    if use_llm:
        _charge(job.cost.llm_sek - before)
    return {**_view(store.save(job)), "heard": text, "added_lines": [l.model_dump() for l in added]}


def chat(job_id: str, text: str = "", duration_seconds: float = 0, audio: bytes | None = None,
         filename: str = "say.webm", question_id: str = "") -> dict:
    """Anything the engineer says or types after the draft: an answer in their own
    words, something to add, a correction, a question back. See pipeline.chat."""
    job = _job(job_id)
    if job.status == "approved":
        raise ServiceError(400, "Already approved")
    text, seconds = text.strip()[:600], 0.0
    if audio is not None:
        if config.MOCK:
            raise ServiceError(400, "Voice needs an API key. Type instead.")
        if len(audio) > MAX_AUDIO_BYTES:
            raise ServiceError(413, "The recording is too long")
        _need_ai_budget()
        seconds = _audio_seconds(max(0.0, min(float(duration_seconds or 0), 600)), audio)
        _charge(_stt_sek(seconds))
        try:
            text = providers.transcribe(audio, filename).strip()[:600]
        except Exception as e:
            print(f"[stt] failed: {e!r}")
            raise ServiceError(502, "Couldn't hear that. Try again or type it.")
        job.cost.stt_seconds += seconds
    if not text:
        raise ServiceError(400, "Nothing heard. Try again or type it.")
    before = job.cost.llm_sek
    r = pipeline.chat(job, text, _ai_ok(), "voice" if audio is not None else "text", question_id)
    _charge(job.cost.llm_sek - before)
    return {**_view(store.save(job)), "heard": text, "reply": r["reply"], "added_lines": [l.model_dump() for l in r["added"]],
            "removed": r["removed"], "answered": r["answered"], "done": r["done"], "replied_by": r["by"]}


def manager_jobs() -> list[dict]:
    store.refresh()
    jobs = sorted(store.JOBS.values(), key=lambda j: j.created_at, reverse=True)
    # The conversation stays between the engineer and the app: the manager sees the work order, not the chat.
    return [{**_view(j), "chat": [], "ask_less": []} for j in jobs]


def recent_units(technician_id: str, limit: int = 8) -> list[dict]:
    """The units this engineer worked on most recently: the first thing their
    phone offers when they start a job, so they rarely have to search."""
    if technician_id not in store.TECHS:
        raise ServiceError(404, "Engineer not found")
    store.refresh()
    last: dict[str, str] = {}
    for j in store.HISTORY:
        if j.technician_id == technician_id:
            last[j.plant_id] = max(last.get(j.plant_id, ""), j.date)
    for j in store.JOBS.values():
        if j.technician_id == technician_id:
            last[j.plant_id] = max(last.get(j.plant_id, ""), j.created_at[:10])
    top = sorted(last.items(), key=lambda kv: kv[1], reverse=True)[:limit]
    return [{"plant_id": p, "site_id": store.PLANTS[p].site_id, "last": d} for p, d in top]


EXPORT_COLUMNS = ["invoice", "approved", "customer", "site", "unit", "code", "description", "qty", "unit_of_measure",
                  "unit_price_sek", "amount_sek"]


def export_invoices(job_ids: list[str]) -> dict:
    """Approved invoices as one CSV, a row per line, for the customer's invoicing
    system. Marks them as exported so they leave the 'ready' list."""
    import csv
    import io
    if not job_ids:
        raise ServiceError(400, "Choose at least one invoice")
    jobs = [_job(i) for i in dict.fromkeys(job_ids)]
    if any(j.status != "approved" for j in jobs):
        raise ServiceError(400, "Only approved invoices can be exported")
    out = io.StringIO()
    w = csv.writer(out)
    w.writerow(EXPORT_COLUMNS)
    now = datetime.now().isoformat(timespec="seconds")
    for j in jobs:
        site, plant = store.SITES[j.site_id], store.PLANTS[j.plant_id]
        for l in j.lines:
            w.writerow([j.job_id, (j.approved_at or "")[:10], site.customer, site.name, plant.name, l.code, l.description,
                        l.qty, l.unit, l.unit_price_sek, round(l.unit_price_sek * l.qty, 2)])
        j.exported_at = now
        store.save(j)
    return {"csv": out.getvalue(), "jobs": [_view(j) for j in jobs]}


def edit_lines(job_id: str, lines: list[dict]) -> dict:
    """The manager's edit. Unchanged lines keep their origin; changed or new ones become 'manager'.
    A line can be any article in the price book. A line with no code yet (an
    item that did not match) can be kept as it is, by sending it back with code
    "" and its description, until the manager picks the article."""
    job = _job(job_id)
    if job.status == "approved":
        raise ServiceError(400, "Already approved")
    customer = pipeline.customer_of(job.site_id)
    refrigerant = pipeline.refrigerant_of(job.plant_id)
    book = pricebook.book()
    old = {l.code: l for l in job.lines if l.code}
    unmatched = {l.description: l for l in job.lines if not l.code}
    new = []
    for l in lines:
        code, qty = str(l.get("code", "")).strip(), float(l.get("qty") or 0)
        price = l.get("unit_price_sek")
        if not code and str(l.get("description", "")) in unmatched:
            new.append(unmatched[str(l.get("description", ""))])
            continue
        a = book.get(code)
        if a is not None:
            code = a.code
        if (a is None and code not in PRICE) or qty <= 0 or qty > 1000:
            raise ServiceError(400, f"Invalid line: {code}")
        if price is not None and (float(price) < 0 or float(price) > 1_000_000):
            raise ServiceError(400, f"Invalid price: {code}")
        same_price = price is None or (code in old and abs(old[code].unit_price_sek - float(price)) < 0.005)
        if code in old and abs(old[code].qty - qty) < 1e-9 and same_price:
            new.append(old[code])
            continue
        line = pipeline.mk_line(code, qty, "manager", customer=customer, refrigerant=refrigerant)
        if price is not None:
            line.unit_price_sek, line.price_source = round(float(price), 2), "manager"
            line.amount_sek = round(line.unit_price_sek * qty, 2)
            if line.flag == pricebook.NO_PRICE and line.unit_price_sek > 0:
                line.flag, line.flag_note = "", ""
            pipeline.check_price(line, customer)
        new.append(line)
    job.lines = new
    return _view(store.save(pipeline.recalc(job)))


def approve(job_id: str) -> dict:
    job = _job(job_id)
    blocking = [l for l in job.lines if l.flag in pricebook.BLOCKING]
    if job.status != "approved" and blocking:
        names = ", ".join(l.said_as or l.description for l in blocking)
        raise ServiceError(400, f"Fix the lines with no known article or price first: {names}")
    if job.status != "approved":
        # Learn from what was finally billed, not from the tap alone: if the
        # engineer said "no" and the manager added the item anyway, that is a
        # "yes". Learning from taps alone let lazy "no"s switch questions off
        # (40% lazy "no"s cut the catch rate from 73% to 56% in a simulation).
        billed = {_group(l.code) for l in job.lines}
        for q in job.questions:
            if q.answer is not None:
                matching.record_answer(job.job_type, q.code, _group(q.code) in billed)
    for q in job.questions:                       # unanswered questions do not block the manager
        if q.answer is None:
            q.answer = False
    job.status, job.approved_at = "approved", datetime.now().isoformat(timespec="seconds")
    return _view(store.save(pipeline.recalc(job)))


def plant_record(plant_id: str) -> dict:
    """The plant's service history: past jobs plus everything approved here."""
    if plant_id not in store.PLANTS:
        raise ServiceError(404, "Unit not found")
    plant = store.PLANTS[plant_id]
    store.refresh()
    entries = [PlantRecordEntry(job_id=j.job_id, date=j.approved_at[:10], technician_id=j.technician_id, job_type=j.job_type,
                                work_done=j.work_done, next_step=j.next_step, total_sek=j.total_sek)
               for j in store.JOBS.values() if j.plant_id == plant_id and j.status == "approved"]
    entries += [PlantRecordEntry(job_id=j.job_id, date=j.date, technician_id=j.technician_id, job_type=j.job_type,
                                 work_done=j.note, next_step="", total_sek=j.total_sek)
                for j in store.HISTORY if j.plant_id == plant_id]
    entries.sort(key=lambda e: e.date, reverse=True)
    return {"plant": plant.model_dump(), "site_name": store.SITES[plant.site_id].name,
            "memory": photos.plant_memory(plant_id),
            "entries": [{**e.model_dump(), "job_type_label": JOB_TYPE_LABEL[e.job_type],
                         "technician_name": store.TECHS[e.technician_id].name} for e in entries]}



# ------------------------------------------------------------ photos and site memory
def add_photo(job_id: str, image: bytes, hint: str = "", plant_id: str = "") -> dict:
    """A photo taken with the job report. The vision model reads what and where
    the unit is; the result goes on the job and into the site's memory.
    plant_id: another unit on the same site, when the photo shows that one."""
    job = _job(job_id)
    if job.status == "approved":
        raise ServiceError(400, "Already approved")
    if not photos.photos_allowed(job.site_id):
        raise ServiceError(403, "This customer doesn't allow photos. Say where the unit is in the note instead.")
    if len(job.photos) >= config.MAX_PHOTOS_PER_JOB:
        raise ServiceError(400, f"At most {config.MAX_PHOTOS_PER_JOB} photos per job")
    plant_id = plant_id or job.plant_id
    if plant_id not in store.PLANTS or store.PLANTS[plant_id].site_id != job.site_id:
        raise ServiceError(400, "Unknown unit on this site")
    if not image:
        raise ServiceError(400, "No photo")
    if len(image) > photos.MAX_PHOTO_BYTES:
        raise ServiceError(413, "The photo is too large")
    kind = photos.image_type(image)
    if kind is None:
        if photos.is_heic(image):
            raise ServiceError(415, "HEIC photos aren't supported yet. Take the photo from the app, or set the camera to JPEG.")
        raise ServiceError(415, "Send a JPEG, PNG or WebP photo")
    hint = (hint or "").strip()[:500]
    plant = store.PLANTS[plant_id]
    # Where the unit was before this job; for a second photo in the same job,
    # where the first photo put it.
    same_job = [p.analysis.location for p in job.photos if p.plant_id == plant_id and p.analysis.location]
    before = same_job[-1] if same_job else photos.last_location(plant_id, before=job)
    analysis, by = None, "demo"
    if _ai_ok():
        try:
            analysis, tin, tout = photos.analyse(image, kind, hint)
            job.cost.vision_input_tokens += tin
            job.cost.vision_output_tokens += tout
            job.cost.vision_model = config.VISION_MODEL
            _charge(photos.vision_sek(tin, tout))
            by = "vision"
        except Exception as e:
            print(f"[vision] failed: {e!r}")
            if not config.MOCK:
                raise ServiceError(502, "Couldn't read the photo. Try again, or say where the unit is.")
    if analysis is None:
        if not config.MOCK:                      # a key but no budget: don't pretend
            _need_ai_budget()
        analysis = photos.demo_analysis(plant, hint, before)
    photo_id = photos.new_photo_id(job)
    kept = config.KEEP_PHOTOS and store.save_photo(photo_id, image, kind, job.job_id)
    moved = before if before and photos.same_place(before, analysis.location) is False else ""
    photo = photos.JobPhoto(photo_id=photo_id, taken_at=datetime.now().isoformat(timespec="seconds"), plant_id=plant_id,
                            hint=hint, analysis=analysis, analysed_by=by, checks=photos.register_checks(analysis, plant),
                            moved_from=moved, image_kept=bool(kept))
    job.photos.append(photo)
    return {**_view(store.save(pipeline.recalc(job))), "photo": photo.model_dump(),
            "last_location": before, "moved": bool(moved)}


def delete_photo(job_id: str, photo_id: str) -> dict:
    """The technician takes a photo back (wrong photo, or the customer objected)."""
    job = _job(job_id)
    if job.status == "approved":
        raise ServiceError(400, "Already approved")
    if not any(p.photo_id == photo_id for p in job.photos):
        raise ServiceError(404, "Photo not found")
    job.photos = [p for p in job.photos if p.photo_id != photo_id]
    store.delete_photo(photo_id)
    return _view(store.save(job))


def get_photo(photo_id: str) -> tuple[bytes, str]:
    if not re.fullmatch(r"[\w-]+", photo_id or ""):
        raise ServiceError(404, "Photo not found")
    got = store.load_photo(photo_id)
    if got is None:
        raise ServiceError(404, "Photo not found")
    return got


def site_memory(site_id: str) -> dict:
    if site_id not in store.SITES:
        raise ServiceError(404, "Site not found")
    store.refresh()
    return photos.site_memory(site_id)


def set_photo_policy(site_id: str, allowed: bool, note: str = "") -> dict:
    if site_id not in store.SITES:
        raise ServiceError(404, "Site not found")
    store.save_site_settings(site_id, {"photos_allowed": bool(allowed), "note": (note or "").strip()[:200]})
    return {"site_id": site_id, "photos_allowed": photos.photos_allowed(site_id), "note": store.site_settings(site_id).get("note", "")}


def catchrate() -> dict:
    f = store.GEN / "catch_rate.json"
    if not f.exists():
        raise ServiceError(404, "Run python -m scripts.catch_rate first")
    return json.loads(f.read_text(encoding="utf-8"))


def demo_reset() -> dict:
    if not tenant.is_demo():                     # a real company's jobs are never wiped from a button
        raise ServiceError(403, "Reset only works on the demo. A company's own jobs are never wiped from the app.")
    store.reset()
    seed_demo_jobs()
    return {"ok": True, "jobs": len(store.JOBS)}


def startup() -> None:
    with tenant.use(tenant.DEMO):                # other companies load on their first request
        store.load_jobs()
        seed_demo_jobs()


MAX_IMPORT_BYTES = 30 * 1024 * 1024


def prices(q: str = "", customer: str = "", limit: int = 20) -> dict:
    book = pricebook.book()
    out = {"summary": book.summary()}
    if q:
        best, score, others = book.match(q)
        hits = ([best] if best and score >= 0.5 else []) + others
        out["matches"] = [{"code": a.code, "article_no": a.article_no, "name": a.name, "unit": a.unit,
                           "category": a.category, "score": score if i == 0 else None,
                           **dict(zip(("unit_price_sek", "price_source", "price_note"), book.usual_price(a.code, customer)))}
                          for i, a in enumerate(hits[:max(1, min(limit, 50))])]
    return out


def import_prices(files: dict[str, list[tuple[str, bytes]]], dry_run: bool = False) -> dict:
    """Build the price book from uploaded files, report what was found, and
    (unless dry_run) start using it straight away."""
    import tempfile
    from pathlib import Path
    from . import price_import
    if not files["prices"] and not files["invoices"]:
        raise ServiceError(400, "Choose a price list or invoice file")
    with tempfile.TemporaryDirectory() as d:
        paths: dict[str, list[Path]] = {"prices": [], "invoices": []}
        for kind, items in files.items():
            for i, (name, data) in enumerate(items):
                if len(data) > MAX_IMPORT_BYTES:
                    raise ServiceError(413, f"{name} is too large (max 30 MB)")
                suffix = Path(name).suffix.lower()
                if suffix not in (".csv", ".txt", ".xlsx", ".xlsm"):
                    raise ServiceError(400, f"{name}: use Excel (.xlsx) or CSV")
                p = Path(d) / f"{kind}{i}{suffix}"
                p.write_bytes(data)
                paths[kind].append(p)
        try:
            book, report = price_import.build(paths["prices"], paths["invoices"])
        except Exception as e:                              # a broken file must give a message, not a 500
            raise ServiceError(400, f"Could not read the file: {e}")
    names = [n for kind in ("prices", "invoices") for n, _ in files[kind]]
    for f, n in zip(report["files"], names):
        f["file"] = n
    if not book.articles:
        raise ServiceError(400, "No articles found. Check that the file has an article or description column and a price.")
    if not dry_run:
        try:
            pricebook.save(book)                            # this company's, in the database when there is one
        except Exception as e:
            raise ServiceError(500, f"Could not save the price list: {e}")
    return {"saved": not dry_run, "report": report}

"""Data shapes shared by the generator, the pipeline, the API and the screens.

Everything that crosses a boundary (file on disk, HTTP response, LLM output)
is one of these Pydantic models, so a wrong field fails loudly in one place.
"""
from __future__ import annotations

from typing import Literal, Optional

from pydantic import BaseModel, Field

JobType = Literal[
    "leak_search",      # Läcksökning och påfyllning
    "exp_valve",        # Byte av expansionsventil
    "compressor",       # Kompressorbyte
    "fan_motor",        # Byte av fläktmotor
    "sensor",           # Givarbyte / avfrostningsfel
    "preventive",       # Förebyggande underhåll
    "alarm",            # Larmutryckning / felsökning
    "other",            # anything else: no guessing, and no check questions without similar jobs
]

JOB_TYPE_LABEL: dict[str, str] = {
    "leak_search": "Leak search and top-up",
    "exp_valve": "Poor cooling / expansion valve",
    "compressor": "Compressor replacement",
    "fan_motor": "Fan motor replacement",
    "sensor": "Sensor / defrost fault",
    "preventive": "Preventive maintenance",
    "alarm": "Alarm call-out",
    "other": "Service visit",
}

LineSource = Literal["note", "auto", "check_question", "manager", "history"]


class PriceItem(BaseModel):
    code: str
    name: str
    unit: str                       # h, pcs, kg, l
    unit_price_sek: float
    category: Literal["labour", "travel", "depot", "material", "refrigerant", "part", "fee"]
    spoken: list[str] = []          # how engineers say it (English and Swedish)


class Plant(BaseModel):
    plant_id: str
    site_id: str
    name: str                       # "Dairy cooler unit"
    name_sv: str = ""
    manufacturer: str
    refrigerant: str                # price code, e.g. R449A
    installed_year: int


class Site(BaseModel):
    site_id: str
    name: str
    customer: str
    segment: Literal["livsmedel", "fastighet", "industri"]
    city: str
    plants: list[Plant]


class Technician(BaseModel):
    technician_id: str
    name: str


class InvoiceLine(BaseModel):
    code: str
    description: str
    qty: float
    unit: str
    unit_price_sek: float
    amount_sek: float
    source: LineSource = "note"
    question_id: Optional[str] = None   # set when a check question added the line
    # Where the price came from (see app/pricebook.py): "customer" (this customer's
    # agreement price from past invoices), "list", "history", "manager" or "none".
    price_source: str = "list"
    price_note: str = ""                # e.g. "ICA Maxi's price on 3 of their last 3 invoices (list price 2,450 kr)"
    article_no: str = ""                # the company's own article number, when imported
    said_as: str = ""                   # what the engineer said, when it had to be matched
    # For the manager: "" (fine), "unmatched" or "no_price" (must be fixed before
    # approval), "unsure_match", "off_price" or "wrong_refrigerant" (check it).
    flag: str = ""
    flag_note: str = ""
    suggestions: list[dict] = []        # [{"code", "name", "unit_price_sek"}]: likely articles for a flagged line


class PastJob(BaseModel):
    """One historical job with the invoice as it was finally billed."""
    job_id: str
    date: str
    technician_id: str
    site_id: str
    plant_id: str
    job_type: JobType
    note: str
    lines: list[InvoiceLine]
    total_sek: float


class HoldoutJob(BaseModel):
    """A held-back synthetic job where we know what the engineer left out."""
    job_id: str
    date: str
    technician_id: str
    site_id: str
    plant_id: str
    job_type: JobType
    note: str                            # what the engineer says (with gaps), English
    note_sv: str = ""                    # the same note in Swedish, for speech tests
    true_lines: list[InvoiceLine]        # what should be billed
    omitted_codes: list[str]             # planted misses: done but not said
    next_step: str = ""
    # Added with the realistic data (all optional, for the reports):
    said_codes: list[str] = []           # billable items the note does mention, in any wording
    jargon_codes: list[str] = []         # of those, said in slang/brand/garbled words a keyword list may miss
    decoys: list[dict] = []              # [{"code", "reason"}]: typical items NOT billable here; asking is a false question
    style: str = ""                      # the technician's speaking style
    true_labour_hours: float = 0.0


class Evidence(BaseModel):
    similar_count: int                   # similar past jobs looked at
    with_item_count: int                 # of those, how many billed the item
    manager_added_count: int = 0         # of those, how many the manager had to add
    example_job_ids: list[str]
    example_text: str                 # "J-0231, Matbutiken Solna, 2026-08-14"
    typical_qty: float
    typical_amount_sek: float


class CheckQuestion(BaseModel):
    question_id: str
    code: str                            # price item the question is about
    text: str
    evidence: Evidence
    answer: Optional[bool] = None
    answered_via: Optional[Literal["voice", "tap", "text"]] = None


class CostBreakdown(BaseModel):
    stt_seconds: float = 0.0
    stt_sek: float = 0.0
    llm_input_tokens: int = 0
    llm_output_tokens: int = 0
    llm_sek: float = 0.0
    total_sek: float = 0.0
    stt_model: str = ""
    llm_model: str = ""
    # Photo analysis (app/photos.py). Zero on jobs without photos.
    vision_input_tokens: int = 0
    vision_output_tokens: int = 0
    vision_sek: float = 0.0
    vision_model: str = ""


class WorkOrderExtraction(BaseModel):
    """What the structuring step (LLM or rules) must return."""
    job_type: JobType
    work_done: str
    labour_hours: float = Field(ge=0)
    depot_hours: float = Field(default=0, ge=0)
    materials: list[dict] = []           # [{"code": "LSPR", "qty": 1}] or [{"name": "what was said", "qty": 1}]
    next_step: str = ""
    location: str = ""                   # where the unit is, if the note says it ("roof of building B")
    unpriced: list[str] = []             # parts or work the note names that are not on the price list
    likely: list[dict] = []              # [{"code", "question", "why"}]: items this work usually needs, not mentioned
    clarify: str = ""                    # one open question when the note is vague about what was done
    place_said: str = ""                 # the customer or site named in the note, as said


class PhotoAnalysis(BaseModel):
    """What the vision model (or the demo stand-in) reads off one photo.
    Every field is optional: a photo of a dark corner may give only a location."""
    equipment_type: str = ""             # "condensing unit", "plug-in display case"
    manufacturer: str = ""
    model: str = ""
    serial_number: str = ""
    refrigerant: str = ""                # as a price code when it is one we know, e.g. R449A
    components: list[str] = []           # visible parts: "scroll compressor", "sight glass"
    location: str = ""                   # one line: where the unit is
    location_cues: list[str] = []        # what the location is read from: signs, room numbers
    condition: list[str] = []            # visible faults: oil stains, ice, corrosion
    plate_text: str = ""                 # text read off the rating plate, verbatim
    confidence: float = 0.0              # 0-1, the model's own view of the photo


class JobPhoto(BaseModel):
    photo_id: str
    taken_at: str
    plant_id: str
    hint: str = ""                       # what the engineer typed or said with the photo
    analysis: PhotoAnalysis
    analysed_by: Literal["vision", "demo"] = "demo"
    checks: list[str] = []               # where the photo disagrees with the unit register
    moved_from: str = ""                 # last known location, when this photo shows another
    image_kept: bool = False             # False when storage was off or the image too big


JobStatus = Literal["questions", "review", "approved"]


class DraftWorkOrder(BaseModel):
    job_id: str
    created_at: str
    status: JobStatus
    technician_id: str
    site_id: str
    plant_id: str
    transcript: str
    job_type: JobType
    work_done: str
    next_step: str
    lines: list[InvoiceLine]
    questions: list[CheckQuestion]
    cost: CostBreakdown
    total_sek: float = 0.0
    added_sek: float = 0.0               # SEK from check questions
    approved_at: Optional[str] = None
    exported_at: Optional[str] = None    # when the invoice went to the billing system (CSV export)
    structured_by: str = ""              # "llm" or "rules"
    location_said: str = ""              # where the unit is, from the note (site memory without photos)
    photos: list[JobPhoto] = []
    unpriced: list[str] = []             # named in the note, not on the price list: the manager prices it
    chat: list[dict] = []                # the conversation after the draft: [{"who": "engineer"|"app", "text": ...}]
    ask_less: list[str] = []             # items this engineer said they rarely use (matching.py asks them less)
    clarify: str = ""                    # an open question to the engineer when the note was vague
    place_said: str = ""                 # the note names a place that does not match the chosen unit: confirm it
    place_options: list[str] = []        # plant ids that do match what was said


class PlantRecordEntry(BaseModel):
    job_id: str
    date: str
    technician_id: str
    job_type: JobType
    work_done: str
    next_step: str
    total_sek: float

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
]

JOB_TYPE_SV: dict[str, str] = {
    "leak_search": "Läcksökning och påfyllning",
    "exp_valve": "Byte av expansionsventil",
    "compressor": "Kompressorbyte",
    "fan_motor": "Byte av fläktmotor",
    "sensor": "Givarbyte / avfrostningsfel",
    "preventive": "Förebyggande underhåll",
    "alarm": "Larmutryckning / felsökning",
}

LineSource = Literal["note", "auto", "check_question", "manager", "history"]


class PriceItem(BaseModel):
    code: str
    name_sv: str
    unit: str                       # tim, st, kg, liter
    unit_price_sek: float
    category: Literal["labour", "travel", "depot", "material", "refrigerant", "part", "fee"]
    spoken_sv: list[str] = []       # how engineers say it; used by rules + STT prompt


class Plant(BaseModel):
    plant_id: str
    site_id: str
    name_sv: str                    # "Kylaggregat mejeri"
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


class PastJob(BaseModel):
    """One historical job with the invoice as it was finally billed."""
    job_id: str
    date: str
    technician_id: str
    site_id: str
    plant_id: str
    job_type: JobType
    note_sv: str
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
    note_sv: str                         # what the engineer says (with gaps)
    true_lines: list[InvoiceLine]        # what should be billed
    omitted_codes: list[str]             # planted misses: done but not said
    next_step_sv: str = ""


class Evidence(BaseModel):
    similar_count: int                   # similar past jobs looked at
    with_item_count: int                 # of those, how many billed the item
    manager_added_count: int = 0         # of those, how many the manager had to add
    example_job_ids: list[str]
    example_text_sv: str                 # "J-0231, Matbutiken Solna, 2026-08-14"
    typical_qty: float
    typical_amount_sek: float


class CheckQuestion(BaseModel):
    question_id: str
    code: str                            # price item the question is about
    text_sv: str
    evidence: Evidence
    answer: Optional[bool] = None
    answered_via: Optional[Literal["voice", "tap"]] = None


class CostBreakdown(BaseModel):
    stt_seconds: float = 0.0
    stt_sek: float = 0.0
    llm_input_tokens: int = 0
    llm_output_tokens: int = 0
    llm_sek: float = 0.0
    total_sek: float = 0.0
    stt_model: str = ""
    llm_model: str = ""


class WorkOrderExtraction(BaseModel):
    """What the structuring step (LLM or rules) must return."""
    job_type: JobType
    work_done_sv: str
    labour_hours: float = Field(ge=0)
    depot_hours: float = Field(default=0, ge=0)
    materials: list[dict] = []           # [{"code": "LSPR", "qty": 1}]
    next_step_sv: str = ""


JobStatus = Literal["questions", "review", "approved"]


class DraftWorkOrder(BaseModel):
    job_id: str
    created_at: str
    status: JobStatus
    technician_id: str
    site_id: str
    plant_id: str
    transcript_sv: str
    job_type: JobType
    work_done_sv: str
    next_step_sv: str
    lines: list[InvoiceLine]
    questions: list[CheckQuestion]
    cost: CostBreakdown
    total_sek: float = 0.0
    added_sek: float = 0.0               # SEK from check questions
    approved_at: Optional[str] = None
    structured_by: str = ""              # "llm" or "rules"


class PlantRecordEntry(BaseModel):
    job_id: str
    date: str
    technician_id: str
    job_type: JobType
    work_done_sv: str
    next_step_sv: str
    total_sek: float

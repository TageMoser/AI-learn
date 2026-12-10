"""The two paid steps: speech-to-text and the LLM that structures the note.

Both go through the OpenAI-compatible API that Scaleway (and most open-weight
hosts) expose, so switching provider or model is a change of environment
variables, not code.
"""
from __future__ import annotations

import io
import json

from . import config
from .catalog import PRICE_ITEMS, STT_VOCAB
from .models import JOB_TYPE_LABEL, WorkOrderExtraction

_clients: dict = {}


def _client(base_url: str, key: str):
    from openai import OpenAI
    if (base_url, key) not in _clients:
        _clients[(base_url, key)] = OpenAI(base_url=base_url, api_key=key, timeout=60, max_retries=1)
    return _clients[(base_url, key)]


def transcribe(audio: bytes, filename: str) -> str:
    """Speech to text. `prompt` biases Whisper towards our vocabulary."""
    f = io.BytesIO(audio)
    f.name = filename
    r = _client(config.STT_BASE_URL, config.STT_API_KEY).audio.transcriptions.create(
        model=config.STT_MODEL, file=f, prompt=STT_VOCAB, temperature=0,
        **({"language": config.STT_LANGUAGE} if config.STT_LANGUAGE else {}))
    return r.text.strip()


_CODES = "\n".join(f"- {p.code}: {p.name} ({p.unit})" for p in PRICE_ITEMS
                   if p.category in ("material", "refrigerant", "part"))
_TYPES = "\n".join(f"- {k}: {v}" for k, v in JOB_TYPE_LABEL.items())

SYSTEM = f"""You turn a refrigeration engineer's spoken note about a finished service job into a work order.
The note is transcribed speech, in English or Swedish, and may contain mishearings.
Reply with ONLY a JSON object with exactly these fields:
{{"job_type": str, "work_done": str, "labour_hours": number, "depot_hours": number,
  "materials": [{{"code": str, "qty": number}}], "next_step": str}}

Rules:
- Include only what the engineer says they did or used. Never guess materials.
- job_type is one of:
{_TYPES}
- materials.code is one of (skip materials that are not in the list):
{_CODES}
- labour_hours is time on site in hours. depot_hours is time at the depot handling waste oil or scrap, otherwise 0.
- Refrigerant is in kg, oil in litres, everything else in pieces.
- work_done: one or two short, factual sentences in English.
- next_step: the follow-up the engineer suggests, in English, or an empty string.
- Read trade terms generously (for example "leak sprej" is leak-detection spray, "four four nine" is R449A)."""


def structure(transcript: str) -> tuple[WorkOrderExtraction, int, int]:
    """Transcript to work-order fields. Returns (fields, input tokens, output tokens)."""
    r = _client(config.AI_BASE_URL, config.AI_API_KEY).chat.completions.create(
        model=config.LLM_MODEL, temperature=0, max_tokens=700,
        response_format={"type": "json_object"},
        messages=[{"role": "system", "content": SYSTEM}, {"role": "user", "content": transcript}])
    data = json.loads(r.choices[0].message.content)
    return WorkOrderExtraction(**data), r.usage.prompt_tokens, r.usage.completion_tokens

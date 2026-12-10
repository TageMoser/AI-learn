"""The two paid steps: speech-to-text and the LLM that structures the note.

Both go through the OpenAI-compatible API that Scaleway (and most open-weight
hosts) expose, so switching provider or model is a change of environment
variables, not code.
"""
from __future__ import annotations

import io
import json

from . import config
from .catalog import PRICE_ITEMS, STT_VOCAB_SV
from .models import JOB_TYPE_SV, WorkOrderExtraction

_clients: dict = {}


def _client(base_url: str, key: str):
    from openai import OpenAI
    if (base_url, key) not in _clients:
        _clients[(base_url, key)] = OpenAI(base_url=base_url, api_key=key, timeout=60, max_retries=1)
    return _clients[(base_url, key)]


def transcribe(audio: bytes, filename: str) -> str:
    """Swedish speech to text. `prompt` biases Whisper towards our vocabulary."""
    f = io.BytesIO(audio)
    f.name = filename
    r = _client(config.STT_BASE_URL, config.STT_API_KEY).audio.transcriptions.create(
        model=config.STT_MODEL, file=f, language="sv", prompt=STT_VOCAB_SV, temperature=0)
    return r.text.strip()


_CODES = "\n".join(f"- {p.code}: {p.name_sv} ({p.unit})" for p in PRICE_ITEMS
                   if p.category in ("material", "refrigerant", "part"))
_TYPES = "\n".join(f"- {k}: {v}" for k, v in JOB_TYPE_SV.items())

SYSTEM = f"""Du strukturerar en kylteknikers inpratade anteckning efter ett servicejobb till en arbetsorder.
Svara ENDAST med ett JSON-objekt med exakt dessa fält:
{{"job_type": str, "work_done_sv": str, "labour_hours": number, "depot_hours": number,
  "materials": [{{"code": str, "qty": number}}], "next_step_sv": str}}

Regler:
- Ta bara med det teknikern faktiskt säger att hen har gjort eller använt. Gissa aldrig material.
- job_type är en av:
{_TYPES}
- materials.code är en av (hoppa över material som inte finns i listan):
{_CODES}
- labour_hours är arbetstid på plats i timmar. depot_hours är tid på depån för spillolja eller skrot, annars 0.
- Köldmedium anges i kg, olja i liter, övrigt i antal.
- work_done_sv: en kort och saklig sammanfattning på svenska av vad som gjordes.
- next_step_sv: förslag på uppföljning om teknikern nämner något, annars tom sträng.
- Anteckningen är transkriberat tal och kan innehålla felhörningar. Tolka facktermer välvilligt
  (t.ex. "läck sprej" = läcksökningsspray, "fyra fyra nio" = R449A)."""


def structure(transcript: str) -> tuple[WorkOrderExtraction, int, int]:
    """Transcript to work-order fields. Returns (fields, input tokens, output tokens)."""
    r = _client(config.AI_BASE_URL, config.AI_API_KEY).chat.completions.create(
        model=config.LLM_MODEL, temperature=0, max_tokens=700,
        response_format={"type": "json_object"},
        messages=[{"role": "system", "content": SYSTEM}, {"role": "user", "content": transcript}])
    data = json.loads(r.choices[0].message.content)
    return WorkOrderExtraction(**data), r.usage.prompt_tokens, r.usage.completion_tokens

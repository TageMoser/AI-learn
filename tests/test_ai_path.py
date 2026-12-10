"""The paid path end to end: phone audio -> Whisper -> Qwen -> draft -> voice answer,
against a fake Scaleway over real HTTP (tests/fake_scaleway.py)."""
import json

import pytest
from fastapi.testclient import TestClient

from app import config, main, providers, service, store
from tests.fake_scaleway import Fake

NOTE_SV = ("Läcksökning på frysrum lager. Hittade läckan vid en lödskarv, lödde om den och tryckprovade med kväve. "
           "Fyllde på fyra kilo R449A. Två och en halv timme.")
GOOD = json.dumps({"job_type": "leak_search", "work_done": "Found and re-brazed a leaking joint, nitrogen test.",
                   "labour_hours": 2.5, "depot_hours": 0,
                   "materials": [{"code": "LOD", "qty": 1}, {"code": "KVAV", "qty": 1}, {"code": "R449A", "qty": 4}],
                   "next_step": ""})


@pytest.fixture
def live(monkeypatch, tmp_path):
    fake = Fake()
    for k, v in dict(MOCK=False, AI_API_KEY="test-key", STT_API_KEY="test-key", AI_BASE_URL=fake.url,
                     STT_BASE_URL=fake.url, STT_LANGUAGE="sv", DEMO_KEY="").items():
        monkeypatch.setattr(config, k, v)
    monkeypatch.setattr(providers, "_clients", {})
    monkeypatch.setattr(service, "_spent", {})
    monkeypatch.setattr(store, "RUNTIME", tmp_path)
    monkeypatch.setattr(store, "_file", tmp_path / "jobs.json")
    yield fake
    fake.close()


def _site():
    for s in store.SITES.values():
        for p in s.plants:
            return "T-01", s.site_id, p.plant_id


def _post_note(c, audio=b"\x1aE\xdf\xa3" + b"0" * 160_000):
    t, s, p = _site()
    return c.post("/api/jobs", data={"technician_id": t, "site_id": s, "plant_id": p, "duration_seconds": "40"},
                  files={"audio": ("note.webm", audio, "audio/webm")})


def test_voice_note_to_draft_through_the_language_model(live):
    live.transcripts = [NOTE_SV]
    live.chat_reply = GOOD
    with TestClient(main.app) as c:
        r = _post_note(c)
    assert r.status_code == 200, r.text
    job = r.json()
    assert job["transcript"] == NOTE_SV and job["structured_by"] == "llm"
    assert {l["code"]: l["qty"] for l in job["lines"]}["R449A"] == 4
    assert job["cost"]["llm_input_tokens"] == 812 and job["cost"]["total_sek"] > 0
    stt, chat = live.requests[0], live.requests[1]
    assert stt["auth"] == "Bearer test-key" and b"whisper-large-v3" in stt["body"] and b'name="language"' in stt["body"]
    assert b"silverlod" in stt["body"]                          # the vocabulary hint reaches Whisper
    assert chat["json"]["model"] == config.LLM_MODEL and chat["json"]["response_format"] == {"type": "json_object"}
    assert service.spent_today() > 0                            # the budget counts it


def test_messy_reply_from_a_reasoning_model_is_still_used(live):
    live.transcripts = [NOTE_SV]
    live.chat_reply = "<think>The engineer found a leak...</think>\n```json\n" + GOOD.replace('"leak_search"', '"Leak search"').replace("2.5", '"2,5"') + "\n```"
    with TestClient(main.app) as c:
        job = _post_note(c).json()
    assert job["structured_by"] == "llm" and job["job_type"] == "leak_search"
    assert next(l["qty"] for l in job["lines"] if l["code"] == "ARB") == 2.5


def test_model_down_falls_back_to_rules(live):
    live.transcripts = [NOTE_SV]
    live.chat_status = 500
    with TestClient(main.app) as c:
        job = _post_note(c).json()
    assert job["structured_by"] == "rules"
    assert {"LOD", "KVAV", "R449A"} <= {l["code"] for l in job["lines"]}


def test_speech_to_text_down_says_so(live):
    live.stt_status = 503
    with TestClient(main.app) as c:
        r = _post_note(c)
    assert r.status_code == 502 and "type" in r.json()["detail"]


def test_spoken_answer_to_a_check_question(live):
    live.transcripts = [NOTE_SV]
    live.chat_reply = GOOD
    with TestClient(main.app) as c:
        job = _post_note(c).json()
        if not job["questions"]:
            pytest.skip("no check question on this job")
        q = job["questions"][0]
        live.transcripts = ["Ja, det gjorde jag."]
        r = c.post(f"/api/jobs/{job['job_id']}/questions/{q['question_id']}/voice",
                   data={"duration_seconds": "2"}, files={"audio": ("a.webm", b"0" * 8000, "audio/webm")}).json()
        assert r["understood"] and r["questions"][0]["answer"] is True
        live.transcripts = ["öh, vet inte"]
        if len(r["questions"]) > 1:
            q2 = r["questions"][1]
            r2 = c.post(f"/api/jobs/{job['job_id']}/questions/{q2['question_id']}/voice",
                        data={"duration_seconds": "2"}, files={"audio": ("a.webm", b"0" * 8000, "audio/webm")}).json()
            assert r2["understood"] is False                     # unsure: ask for a tap

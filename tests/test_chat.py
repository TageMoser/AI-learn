"""The conversation after the draft (pipeline.chat): the language model writes
the replies, the code decides what reaches the invoice. Runs against the fake
Scaleway (tests/fake_scaleway.py), and once more with no model at all."""
import json

import pytest
from fastapi.testclient import TestClient

from app import main, rules, store
from app.catalog import PRICE, PRICE_ITEMS
from tests.test_ai_path import GOOD, NOTE_SV, _post_note
from tests.test_ai_path import live as _live  # noqa: F401  (a fixture)


@pytest.fixture
def live(_live):
    store.JOBS.clear()                 # an earlier test's "ask me less" must not hide this test's question
    yield _live
    store.JOBS.clear()


def _say(c, job, text):
    r = c.post(f"/api/jobs/{job['job_id']}/chat", data={"text": text})
    assert r.status_code == 200, r.text
    return r.json()


def _job(c, live):
    live.transcripts = [NOTE_SV]
    live.chat_reply = GOOD
    job = _post_note(c).json()
    if not job["questions"]:
        pytest.skip("no check question on this job")
    return job, job["questions"][0]


def _model(live, **k):
    live.chat_reply = json.dumps({"reply": "", "answer": "none", "add": [], "remove": [], "labour_hours": None,
                                  "ask_less": [], "done": False, **k})


def test_why_do_you_always_ask_gets_a_real_answer_and_is_asked_less(live):
    with TestClient(main.app) as c:
        job, q = _job(c, live)
        _model(live, reply="Fair point. It was on 14 of 25 similar jobs, so I check. I'll ask you less often.",
               answer="no", ask_less=[q["code"]])
        r = _say(c, job, "Why do you always ask about that, I almost never use it")
        assert r["reply"].startswith("Fair point") and r["replied_by"] == "llm"
        assert r["answered"] == {"question_id": q["question_id"], "yes": False}
        assert len(r["lines"]) == len(job["lines"]) and q["code"] in r["ask_less"]
        sent = json.loads(live.requests[-1]["json"]["messages"][1]["content"])
        assert sent["open_question"]["code"] == q["code"] and "similar jobs" in sent["open_question"]["why"]
        assert sent["engineer_says"].startswith("Why do you always ask")
        # the next job of the same kind by the same engineer no longer asks it
        live.transcripts = [NOTE_SV]
        live.chat_reply = GOOD
        again = _post_note(c).json()
        assert q["code"] not in [x["code"] for x in again["questions"]]
        assert all(not j["chat"] and not j["ask_less"] for j in c.get("/api/manager/jobs").json())   # the chat is not the manager's


def test_model_cannot_add_from_a_question_or_overrule_a_no(live):
    with TestClient(main.app) as c:
        job, q = _job(c, live)
        _model(live, reply="Added the leak spray for you!", answer="yes", add=[{"code": "LSPR", "qty": 1}])
        r = _say(c, job, "Why the hell would I use it?")
        assert r["answered"] is None and r["added_lines"] == [] and len(r["lines"]) == len(job["lines"])
        assert "Tap Yes or No" in r["reply"] and "Added" not in r["reply"]         # the model's claim is dropped too
        _model(live, reply="Added a gold-plated valve, that will be 9 999 kr.", add=[{"code": "GOLD", "qty": 1}])
        r = _say(c, job, "I also fitted a gold valve")
        assert r["added_lines"] == [] and "kr" not in r["reply"] and "manager" in r["reply"]


def test_model_adds_from_the_price_list_and_corrects_the_time(live):
    with TestClient(main.app) as c:
        job, q = _job(c, live)
        have = {l["code"] for l in job["lines"]}
        code = next(p.code for p in PRICE_ITEMS if p.category == "material" and p.code not in have and p.code != q["code"])
        _model(live, reply="Got it, added.", add=[{"code": code, "qty": 2}], labour_hours=3)
        r = _say(c, job, "I also used two of those, and it was 3 hours not 2.5")
        by = {l["code"]: l for l in r["lines"]}
        assert by[code]["qty"] == 2 and by[code]["unit_price_sek"] == PRICE[code].unit_price_sek   # our price, not the model's
        assert by["ARB"]["qty"] == 3 and r["reply"] == "Got it, added." and r["answered"] is None
        _model(live, reply="Removed it.", remove=[code])
        r = _say(c, job, "actually scrap that, I didn't use them")
        assert code not in {l["code"] for l in r["lines"]} and r["removed"] == [code]


def test_without_a_model_the_rules_still_answer(live):
    with TestClient(main.app) as c:
        job, q = _job(c, live)
        live.chat_status = 500
        r = _say(c, job, "Why do you always ask about that, I almost never use it")
        assert r["replied_by"] == "rules" and "similar jobs" in r["reply"] and "less often" in r["reply"]
        assert r["answered"]["yes"] is False and q["code"] in r["ask_less"]
        assert c.post(f"/api/jobs/{job['job_id']}/chat", data={"text": " "}).status_code == 400


def test_a_note_that_is_not_a_fault_call_is_not_called_an_alarm():
    note = ("Today I went to e-car and then I fixed a couple different things but most importantly "
            "I changed their cooling vent system thing and it took me around two hours")
    f = rules.extract(note)
    assert f.job_type == "other" and f.labour_hours == 2
    assert rules.classify("High pressure alarm, reset the pressostat, one hour") == "alarm"

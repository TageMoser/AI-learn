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


def _say(c, job, text, q=None):
    r = c.post(f"/api/jobs/{job['job_id']}/chat", data={"text": text, "question_id": q["question_id"] if q else ""})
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
        _model(live, reply="Fair point. It was on 14 of 25 similar jobs. You'll be asked less often.",
               answer="no", ask_less=[q["code"]])
        r = _say(c, job, "Why do you always ask about that, I almost never use it", q)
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
        r = _say(c, job, "Why the hell would I use it?", q)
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
        r = _say(c, job, "Why do you always ask about that, I almost never use it", q)
        assert r["replied_by"] == "rules" and "similar jobs" in r["reply"] and "less often" in r["reply"]
        assert r["answered"]["yes"] is False and q["code"] in r["ask_less"]
        assert c.post(f"/api/jobs/{job['job_id']}/chat", data={"text": " "}).status_code == 400


def test_a_note_that_is_not_a_fault_call_is_not_called_an_alarm():
    note = ("Today I went to e-car and then I fixed a couple different things but most importantly "
            "I changed their cooling vent system thing and it took me around two hours")
    f = rules.extract(note)
    assert f.job_type == "other" and f.labour_hours == 2
    assert rules.classify("High pressure alarm, reset the pressostat, one hour") == "alarm"


VENT = ("So today I went to Ica's cold store and I actually did a couple things but most importantly "
        "I changed their vent system thing and it took me around two hours")
VENT_REPLY = json.dumps({
    "job_type": "other", "work_done": "Replaced part of the ventilation system.", "labour_hours": 2, "depot_hours": 0,
    "materials": [], "next_step": "", "location": "", "unpriced": ["vent system"], "place_said": "Ica's cold store",
    "clarify": "Which part of the vent system did you change, the fan motor or something else?",
    "likely": [{"code": "FMOT", "question": "You changed the vent system: did you fit a new fan motor?", "why": "usual for a fan replacement"},
               {"code": "KONT", "question": "Did you replace the contactor too?", "why": "often fails with the fan"},
               {"code": "GOLD", "question": "Gold?", "why": "x"},
               {"code": "RENG", "question": "Costs 500 kr, used it?", "why": "coils are usually cleaned"}]})


def test_vague_note_gets_specific_follow_ups_and_a_unit_check(live):
    """Verdan, 12 Dec: 'It should ask me follow up based on what I have said.'"""
    with TestClient(main.app) as c:
        live.transcripts = [VENT]
        live.chat_reply = VENT_REPLY
        job = _post_note(c).json()
        qs = {q["code"]: q for q in job["questions"] if not q["evidence"]["similar_count"]}
        assert qs["FMOT"]["text"].startswith("You changed the vent system") and qs["FMOT"]["evidence"]["example_text"] == "usual for a fan replacement"
        assert "KONT" in qs and "GOLD" not in qs                                   # only items on the price list
        assert "kr" not in qs.get("RENG", {"text": ""})["text"]                    # the model never words a price
        assert job["clarify"].startswith("Which part") and job["unpriced"] == ["vent system"]
        assert "Not on the price list: vent system" in job["work_done"]            # the manager sees it
        assert job["place_said"] == "Ica's cold store"                             # no site of ours shares a word with it
        assert [l["code"] for l in job["lines"]] == ["ARB", "RESA", ""]            # nothing billed on a guess:
        flagged = job["lines"][2]                                                   # the unknown item waits for the manager
        assert flagged["flag"] == "unmatched" and flagged["amount_sek"] == 0 and not job["can_approve"]
        # a yes adds the item at our price and usual quantity
        r = c.post(f"/api/jobs/{job['job_id']}/questions/{qs['FMOT']['question_id']}/answer", json={"yes": True}).json()
        line = next(l for l in r["lines"] if l["code"] == "FMOT")
        assert line["unit_price_sek"] == PRICE["FMOT"].unit_price_sek and line["source"] == "check_question"
        # "no, wrong unit" flags it for the manager
        r = c.post(f"/api/jobs/{job['job_id']}/place", json={"ok": False}).json()
        assert r["place_said"] == "" and "wrong unit" in r["work_done"]


def test_asking_for_follow_ups_gets_questions_not_a_promise(live):
    with TestClient(main.app) as c:
        live.transcripts = [VENT]
        live.chat_reply = json.dumps({**json.loads(VENT_REPLY), "likely": [], "clarify": ""})
        job = _post_note(c).json()
        assert not [q for q in job["questions"] if q["answer"] is None]
        _model(live, reply="Sure. A couple of things that usually go with a fan job:",
               ask=[{"code": "FMOT", "question": "Did you fit a new fan motor?", "why": "usual for a vent job"},
                    {"code": "ARB", "question": "More labour?", "why": "x"}])
        r = _say(c, job, "This is where it would be helpful if you ask me follow up questions relevant to what I've said")
        open_ = [q for q in r["questions"] if q["answer"] is None]
        assert [q["code"] for q in open_] == ["FMOT"] and r["status"] == "questions" and r["added_lines"] == []


def test_note_naming_another_of_our_sites_offers_its_units(live):
    with TestClient(main.app) as c:
        live.transcripts = ["Was at Hotell Strandvik, cleaned the condenser, one hour"]
        live.chat_reply = json.dumps({"job_type": "preventive", "work_done": "Cleaned the condenser.", "labour_hours": 1,
                                      "materials": [], "place_said": "Hotell Strandvik"})
        job = _post_note(c).json()                                                 # filed under the first site, not the hotel
        labels = [o["label"] for o in job["place_choices"]]
        assert labels and all(l.startswith("Hotell Strandvik") for l in labels)
        r = c.post(f"/api/jobs/{job['job_id']}/place", json={"plant_id": job["place_choices"][0]["plant_id"]}).json()
        assert r["site_name"] == "Hotell Strandvik" and r["place_said"] == ""
        assert c.post(f"/api/jobs/{job['job_id']}/place", json={"plant_id": "nope"}).status_code == 400


ASK_BACK = "I mean, what do you think would I typically use this early just extra spray or not"


def test_asking_for_the_apps_view_is_not_a_no(live):
    """Verdan, 13 Dec: the question back was read as "no" ("OK, left off.")."""
    from app import pipeline
    assert pipeline.yes_no("no I did not") is False
    with TestClient(main.app) as c:
        job, q = _job(c, live)
        _model(live, reply="OK, left off.", answer="no")                           # the model gets it wrong
        r = _say(c, job, ASK_BACK, q)
        assert r["answered"] is None and r["questions"][0]["answer"] is None and "Did you use it this time?" in r["reply"]
        _model(live, reply="On a leak search, usually yes. Did you use it this time?", answer="none")
        r = _say(c, job, ASK_BACK, q)
        assert r["answered"] is None and r["reply"].startswith("On a leak search")  # a good reply is kept
        live.chat_status = 500                                                     # and with no model at all
        r = _say(c, job, ASK_BACK, q)
        assert r["answered"] is None and "Did you use it this time?" in r["reply"]
        # said no, then changes their mind in their own words: the answer flips, one line, our price
        live.chat_status = 200
        c.post(f"/api/jobs/{job['job_id']}/questions/{q['question_id']}/answer", json={"yes": False})
        _model(live, reply="Got it, added.", add=[{"code": q["code"], "qty": 1}])
        r = _say(c, job, "No, I would typically use it. Come on now.")
        mine = [l for l in r["lines"] if l["code"] == q["code"]]
        assert len(mine) == 1 and mine[0]["question_id"] == q["question_id"] and r["questions"][0]["answer"] is True
        assert [l["code"] for l in r["added_lines"]] == [q["code"]]

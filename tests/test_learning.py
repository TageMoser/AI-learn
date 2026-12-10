"""Learning from past answers (app/matching.py)."""
from app import config, matching, pipeline, service, store
from app.matching import _group


def _first_job_with_questions():
    for h in store.HOLDOUT:
        job = pipeline.create_job(technician_id=h.technician_id, site_id=h.site_id, plant_id=h.plant_id,
                                  transcript=h.note, audio_seconds=60, use_llm=False, job_id="T-1")
        if job.questions:
            return h, job


def test_a_question_that_keeps_getting_no_stops_being_asked(monkeypatch):
    monkeypatch.setattr(matching, "ANSWERS", {})
    h, job = _first_job_with_questions()
    g = _group(job.questions[0].code)
    for _ in range(100):
        matching.record_answer(job.job_type, job.questions[0].code, False)
    again = pipeline.create_job(technician_id=h.technician_id, site_id=h.site_id, plant_id=h.plant_id,
                                transcript=h.note, audio_seconds=60, use_llm=False, job_id="T-2")
    assert g not in {_group(q.code) for q in again.questions}


def test_no_answers_means_no_change(monkeypatch):
    monkeypatch.setattr(matching, "ANSWERS", {})
    assert matching.learned("leak_search", "LSPR", 0.3) == 0.3


def test_approve_learns_from_the_final_invoice_not_the_tap(monkeypatch, tmp_path):
    monkeypatch.setattr(matching, "ANSWERS", {})
    monkeypatch.setattr(store, "RUNTIME", tmp_path)
    monkeypatch.setattr(store, "_file", tmp_path / "jobs.json")
    h, job = _first_job_with_questions()
    job.job_id = "N-9999"
    q = job.questions[0]
    pipeline.answer(job, q.question_id, False, "tap")          # the engineer says no...
    store.save(job)
    lines = [{"code": l.code, "qty": l.qty} for l in job.lines] + [{"code": q.code, "qty": 1}]
    service.edit_lines(job.job_id, lines)                         # ...the manager adds it anyway
    service.approve(job.job_id)
    asked, yes = matching.ANSWERS[(job.job_type, _group(q.code))]
    assert yes >= 1
    store.JOBS.pop(job.job_id, None)

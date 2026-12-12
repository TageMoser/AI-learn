"""Two-device demo on shared storage, the demo key, and the AI budget."""
import json

import pytest
from fastapi.testclient import TestClient

from app import config, main, service, store


class FakeKV:
    """Just enough of Redis for store._kv: HSET, HGET, HGETALL, DEL, INCR."""
    def __init__(self):
        self.h, self.n = {}, {}

    def __call__(self, cmd, *a):
        if cmd == "HSET":
            self.h.setdefault(a[0], {})[a[1]] = a[2]; return 1
        if cmd == "HGET":
            return self.h.get(a[0], {}).get(a[1])
        if cmd == "HGETALL":
            return [x for kv in self.h.get(a[0], {}).items() for x in kv]
        if cmd == "DEL":
            self.h.pop(a[0], None); return 1
        if cmd == "INCR":
            self.n[a[0]] = self.n.get(a[0], 0) + 1; return self.n[a[0]]
        raise ValueError(cmd)


@pytest.fixture
def shared(monkeypatch, tmp_path):
    kv = FakeKV()
    monkeypatch.setattr(store, "SHARED", True)
    monkeypatch.setattr(store, "_kv", kv)
    store.JOBS.clear()
    yield kv
    store.JOBS.clear()


def other_instance():
    """A second server instance: same shared storage, empty memory."""
    store.JOBS.clear()


def test_phone_and_laptop_on_different_instances(shared):
    service.seed_demo_jobs()
    n = store.DEMO_NOTES[0]
    job = service.create_job(n["technician_id"], n["site_id"], n["plant_id"], n["note"])     # phone, instance A
    other_instance()
    assert any(j["job_id"] == job["job_id"] for j in service.manager_jobs())                # laptop, instance B
    if job["questions"]:
        q = job["questions"][0]["question_id"]
        other_instance()
        service.answer_tap(job["job_id"], q, True)                                          # phone again, instance C
        other_instance()
        assert service.get_job(job["job_id"])["questions"][0]["answer"] is True             # laptop sees the answer
    other_instance()
    assert service.approve(job["job_id"])["status"] == "approved"


def test_ids_never_collide_across_instances(shared):
    ids = set()
    for _ in range(5):
        other_instance()
        ids.add(store.next_job_id())
    assert len(ids) == 5


def test_demo_key_blocks_changes_but_not_viewing(monkeypatch, tmp_path):
    monkeypatch.setattr(config, "DEMO_KEY", "s3cret")
    with TestClient(main.app) as c:
        assert c.get("/api/manager/jobs").status_code == 200
        assert c.post("/api/demo/reset").status_code == 403
        assert c.post("/api/demo/reset", headers={"x-demo-key": "wrong"}).status_code == 403
        c.get("/manager?key=s3cret")                                   # opening the link with the key sets a cookie
        assert c.post("/api/demo/reset").status_code == 200


def test_ai_budget_stops_paid_calls(monkeypatch):
    monkeypatch.setattr(config, "MOCK", False)
    monkeypatch.setattr(config, "AI_BUDGET_SEK_PER_DAY", 1.0)
    monkeypatch.setattr(service, "_spent", {("demo", service._today()): 1.0})
    n = store.DEMO_NOTES[0]
    with pytest.raises(service.ServiceError) as e:
        service.create_job(n["technician_id"], n["site_id"], n["plant_id"], audio=b"x" * 1000)
    assert e.value.status == 429
    # typed notes still work, on the free rules
    called = []
    monkeypatch.setattr(service.providers, "structure", lambda t: called.append(t))
    job = service.create_job(n["technician_id"], n["site_id"], n["plant_id"], n["note"])
    assert job["structured_by"] == "rules" and not called


def test_audio_length_is_not_taken_from_the_client():
    assert service._audio_seconds(1, b"x" * 400_000) >= 100


def test_nonsense_note_is_refused_not_sent_to_the_manager():
    n = store.DEMO_NOTES[0]
    for text in ("hello", "Tack för att du tittade!", "test test"):
        with pytest.raises(service.ServiceError) as e:
            service.create_job(n["technician_id"], n["site_id"], n["plant_id"], text)
        assert e.value.status == 400
    # short but real notes still go through
    for text in ("Swapped the TX valve", "Bytte givare, 1 timme"):
        service.create_job(n["technician_id"], n["site_id"], n["plant_id"], text)


def test_seeded_manager_jobs_are_not_phone_samples(monkeypatch):
    monkeypatch.setattr(store, "SHARED", False)
    store.JOBS.clear()
    monkeypatch.setattr(store, "save", lambda j: store.JOBS.__setitem__(j.job_id, j) or j)
    service.seed_demo_jobs()
    samples = {n["note"] for n in store.DEMO_NOTES}
    assert len(store.JOBS) == 3 and not any(j.transcript in samples for j in store.JOBS.values())
    store.JOBS.clear()

"""Photos that build the site memory (app/photos.py): the demo stand-in, the
paid vision path against the fake Scaleway, moved units, camera bans, privacy."""
import json

import pytest
from fastapi.testclient import TestClient

from app import config, main, photos, providers, service, store
from tests.fake_scaleway import Fake

JPEG = b"\xff\xd8\xff\xe0" + b"\x00" * 2000
PNG = b"\x89PNG\r\n\x1a\n" + b"\x00" * 500
HEIC = b"\x00\x00\x00\x18ftypheic" + b"\x00" * 500
NOTE = "Replaced the fan motor on the condenser, 2 hours."


@pytest.fixture
def mock(monkeypatch, tmp_path):
    for k, v in dict(MOCK=True, AI_API_KEY="", DEMO_KEY="", NO_PHOTO_SITES=set(), KEEP_PHOTOS=True).items():
        monkeypatch.setattr(config, k, v)
    monkeypatch.setattr(store, "SHARED", False)
    monkeypatch.setattr(store, "RUNTIME", tmp_path)
    monkeypatch.setattr(store, "_file", tmp_path / "jobs.json")
    store.JOBS.clear()
    store.SITE_SETTINGS.clear()
    yield
    store.JOBS.clear()
    store.SITE_SETTINGS.clear()


@pytest.fixture
def live(mock, monkeypatch):
    fake = Fake()
    for k, v in dict(MOCK=False, AI_API_KEY="test-key", AI_BASE_URL=fake.url).items():
        monkeypatch.setattr(config, k, v)
    monkeypatch.setattr(providers, "_clients", {})
    monkeypatch.setattr(service, "_spent", {})
    yield fake
    fake.close()


def _plant():
    s = store.SITES["S-001"]
    return s.site_id, s.plants[0]


def _job(c, text=NOTE):
    site, plant = _plant()
    r = c.post("/api/jobs", data={"technician_id": "T-01", "site_id": site, "plant_id": plant.plant_id, "text": text})
    assert r.status_code == 200, r.text
    return r.json()


def _photo(c, job, image=JPEG, hint="", **extra):
    return c.post(f"/api/jobs/{job['job_id']}/photos", data={"hint": hint, **extra},
                  files={"image": ("p.jpg", image, "image/jpeg")})


def test_demo_photo_goes_into_the_site_memory(mock):
    with TestClient(main.app) as c:
        job = _job(c)
        r = _photo(c, job, hint="unit is on the roof of building A")
        assert r.status_code == 200, r.text
        p = r.json()["photo"]
        assert p["analysed_by"] == "demo" and "building A" in p["analysis"]["location"]
        assert p["image_kept"] and c.get(f"/api/photos/{p['photo_id']}").content == JPEG
        mem = c.get("/api/sites/S-001/memory").json()
        unit = mem["plants"][0]
        assert unit["location"].endswith("building A") and unit["location_source"] == "photo"
        assert unit["identity"]["manufacturer"] == _plant()[1].manufacturer
        assert c.get(f"/api/plants/{unit['plant_id']}/record").json()["memory"]["photos"]


def test_a_moved_unit_is_noticed(mock):
    with TestClient(main.app) as c:
        _photo(c, _job(c), hint="on the roof of building A")
        r = _photo(c, _job(c), hint="moved to the basement plant room in building B").json()
        assert r["moved"] and "building A" in r["photo"]["moved_from"]
        unit = c.get("/api/sites/S-001/memory").json()["plants"][0]
        assert len(unit["moves"]) == 1 and "building B" in unit["location"]
        # a third visit to the same place is not another move
        _photo(c, _job(c), hint="plant room in the basement, building B")
        assert len(c.get("/api/sites/S-001/memory").json()["plants"][0]["moves"]) == 1


def test_the_voice_note_feeds_the_memory_without_a_photo(mock):
    with TestClient(main.app) as c:
        job = _job(c, "Replaced the fan motor, 2 hours. The condensing unit is now on the roof of building C.")
        assert "building C" in job["location_said"]
        unit = c.get("/api/sites/S-001/memory").json()["plants"][0]
        assert unit["location_source"] == "voice" and "building C" in unit["location"]


def test_sites_that_ban_cameras(mock, monkeypatch):
    with TestClient(main.app) as c:
        job = _job(c)
        assert c.put("/api/sites/S-001/photo-policy", json={"allowed": False, "note": "No cameras on site"}).status_code == 200
        r = _photo(c, job)
        assert r.status_code == 403 and "note" in r.json()["detail"]
        assert c.get(f"/api/jobs/{job['job_id']}").json()["photos_allowed"] is False
        assert c.get("/api/sites/S-001/memory").json()["photo_policy_note"] == "No cameras on site"
        c.put("/api/sites/S-001/photo-policy", json={"allowed": True})
        assert _photo(c, job).status_code == 200
    store.SITE_SETTINGS.clear()
    store._settings_file().unlink()
    monkeypatch.setattr(config, "NO_PHOTO_SITES", {"S-001"})
    assert photos.photos_allowed("S-001") is False


def test_only_real_images_are_taken(mock):
    with TestClient(main.app) as c:
        job = _job(c)
        assert _photo(c, job, image=b"not an image").status_code == 415
        r = _photo(c, job, image=HEIC)
        assert r.status_code == 415 and "JPEG" in r.json()["detail"]
        assert _photo(c, job, image=PNG).status_code == 200
        assert _photo(c, job, image=b"\xff\xd8\xff" + b"0" * (photos.MAX_PHOTO_BYTES + 10)).status_code == 413


def test_photo_can_be_taken_back_and_need_not_be_kept(mock, monkeypatch):
    with TestClient(main.app) as c:
        job = _job(c)
        pid = _photo(c, job).json()["photo"]["photo_id"]
        assert c.delete(f"/api/jobs/{job['job_id']}/photos/{pid}").json()["photos"] == []
        assert c.get(f"/api/photos/{pid}").status_code == 404
        monkeypatch.setattr(config, "KEEP_PHOTOS", False)
        p = _photo(c, job, hint="roof").json()["photo"]
        assert not p["image_kept"] and p["analysis"]["location"]
        assert c.get(f"/api/photos/{p['photo_id']}").status_code == 404


def test_photo_of_another_unit_on_the_same_site(mock):
    with TestClient(main.app) as c:
        job = _job(c)
        other = store.SITES["S-001"].plants[1].plant_id
        assert _photo(c, job, plant_id=other).json()["photo"]["plant_id"] == other
        assert _photo(c, job, plant_id="S-002-P1").status_code == 400


def test_photos_need_the_demo_key_to_be_viewed(mock, monkeypatch):
    with TestClient(main.app) as c:
        pid = _photo(c, _job(c)).json()["photo"]["photo_id"]
        monkeypatch.setattr(config, "DEMO_KEY", "s3cret")
        assert c.get(f"/api/photos/{pid}").status_code == 403
        assert c.get(f"/api/photos/{pid}", headers={"x-demo-key": "s3cret"}).status_code == 200


VISION = json.dumps({"equipment_type": "condensing unit", "manufacturer": "Bitzer", "model": "LH64E/4DES-5Y",
                     "serial_number": "1234567", "refrigerant": "r-404a", "components": "semi-hermetic compressor",
                     "location": "Roof, next to the lift motor room, sign 'Hus B'", "location_cues": ["sign 'Hus B'"],
                     "condition": ["oil stain under the compressor"], "plate_text": "BITZER LH64E R404A",
                     "confidence": "0.8"})


def test_photo_through_the_vision_model(live):
    live.chat_reply = "<think>a rooftop unit</think>```json\n" + VISION + "\n```"
    with TestClient(main.app) as c:
        job = _job(c)
        r = _photo(c, job, hint="the one that keeps tripping")
        assert r.status_code == 200, r.text
        out = r.json()
    p = out["photo"]
    assert p["analysed_by"] == "vision" and p["analysis"]["refrigerant"] == "R404A"
    assert p["analysis"]["components"] == ["semi-hermetic compressor"] and p["analysis"]["confidence"] == 0.8
    # the register says Copeland / R449A: the photo disagrees, and that is shown
    assert any("Bitzer" in x for x in p["checks"]) and any("R404A" in x for x in p["checks"])
    assert out["cost"]["vision_input_tokens"] == 812 and out["cost"]["vision_sek"] > 0
    assert out["cost"]["total_sek"] >= out["cost"]["vision_sek"]
    sent = live.requests[-1]["json"]
    assert sent["model"] == config.VISION_MODEL
    img = sent["messages"][1]["content"][0]["image_url"]["url"]
    assert img.startswith("data:image/jpeg;base64,")
    assert "keeps tripping" in sent["messages"][1]["content"][1]["text"]


def test_vision_model_down_says_so_and_does_not_make_things_up(live):
    live.chat_status = 500
    with TestClient(main.app) as c:
        job = _job(c)
        r = _photo(c, job)
    assert r.status_code == 502 and "where the unit is" in r.json()["detail"]


def test_same_place():
    assert photos.same_place("Roof of building A", "roof, building A, by the lift room")
    assert photos.same_place("Roof of building A", "Roof of building B") is False
    assert photos.same_place("basement plant room", "Plant room in the cellar")
    assert photos.same_place("maskinrummet i källaren", "basement plant room")
    assert photos.same_place("roof", "basement plant room") is False
    assert photos.same_place("", "roof") is None


def test_location_from_words():
    assert photos.location_in("Bytte fläktmotor. Aggregatet står nu på taket i hus B. Två timmar.") == "Aggregatet står nu på taket i hus B"
    assert photos.location_in("Cold room, fruit and veg: replaced the sensor, 1 hour.") == ""
    assert photos.location_in("parking was a nightmare as usual") == ""

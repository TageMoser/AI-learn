"""Regression tests for problems found in the red-team review.

Run:  python -m pytest tests      (or: python -m tests.test_redteam)
"""
from app import pipeline, rules
from app.catalog import PRICE, QUESTION
from app.store import HOLDOUT
from tests.messy_notes import MESSY


def test_every_part_has_a_question():
    # A compressor job whose note did not parse used to crash with KeyError('KOMP').
    for code, item in PRICE.items():
        if item.category in ("material", "part", "depot") and code not in ("TXV", "EXV"):
            assert code in QUESTION, code


def test_run_on_note_keeps_hours_and_materials():
    # Speech-to-text often has no full stops. One "should" used to make the
    # whole note a "next step": no labour, no materials.
    note = ("compressor failure on the process cooling line at the dairy fitted a new compressor topped up five "
            "litres of new poe oil pressure-tested with nitrogen eight hours of work in total left the old parts "
            "and the waste oil at the depot 1 hour oil sample should be taken in three months")
    e = rules.extract(note)
    assert e.labour_hours == 8 and e.depot_hours == 1
    assert {m["code"] for m in e.materials} >= {"KOMP", "POE", "KVAV"}
    assert "should" in e.next_step


def test_holdout_without_punctuation_parses_like_with():
    import re
    for h in HOLDOUT:
        a, b = rules.extract(h.note), rules.extract(re.sub(r"[.!?](?=\s|$)", "", h.note))
        assert (a.labour_hours, a.depot_hours) == (b.labour_hours, b.depot_hours), h.job_id
        assert {m["code"] for m in a.materials} == {m["code"] for m in b.materials}, h.job_id


def test_compressor_jobs_from_any_phrasing():
    assert rules.classify("compressor was dead, swapped it for a new one, eight hours") == "compressor"
    assert rules.classify("kompressorn hade gått sönder bytte den mot en ny") == "compressor"
    assert rules.classify("Replaced the contactor for the compressor. 1 hour.") != "compressor"
    assert rules.classify("the compressor was running fine but the evaporator fan failed") != "compressor"


def test_unsure_or_mixed_answer_asks_for_a_tap():
    for t in ("not sure", "I'm not sure", "vet inte", "kanske", "ja, det gjorde jag inte", "yes, but not the spray"):
        assert pipeline.yes_no(t) is None, t
    for t, want in (("yes", True), ("ja", True), ("sure", True), ("no", False), ("nej", False), ("nope, never", False)):
        assert pipeline.yes_no(t) is want, t


def test_sarcastic_or_rhetorical_answer_is_a_no():
    """Asked "did you use leak-detection spray?", "why the hell would I use it?" is a no,
    never a yes and never a new line on the invoice."""
    for t in ("Why the hell would I use leak detection spray?", "Why the hell would I use it?", "yeah right",
              "what for?", "varför skulle jag det", "no need", "didn't need it", "of course not", "no way", "nah"):
        assert pipeline.yes_no(t) is False, t
    for t in ("which spray do you mean?", "what spray?", "the one in the van"):
        assert pipeline.yes_no(t) is None, t                     # a real question back: ask again
    for t in ("of course", "I did yeah", "Why? yes I did"):
        assert pipeline.yes_no(t) is True, t


def test_messy_notes_score():
    """Not a pass/fail on every note: the rules are a fallback, and two of
    these need a language model. This pins the floor so it can't silently drop."""
    ok = 0
    for note, labour, depot, mats in MESSY:
        e = rules.extract(note)
        ok += e.labour_hours == labour and e.depot_hours == depot and {m["code"] for m in e.materials} == mats
    assert ok >= 8, f"{ok}/{len(MESSY)}"


if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_"):
            fn(); print("ok", name)

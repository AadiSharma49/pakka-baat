"""Tests for changes, missing-term questions and saved deals. No network."""

import json
from types import SimpleNamespace

import pytest

from pakkabaat import deals
from pakkabaat.changes import build_change_summary, find_changes, relabel
from pakkabaat.stt import Transcript, TranscriptionError, Turn, transcribe_answer
from pakkabaat.summary import ASK, INFO, REDO, Person, build_question, open_questions
from pakkabaat.terms import Term, Terms, extract_answer, verify
from tests.test_step2 import FakeClient as FakeModel
from tests.test_step2 import checked, promise, reply, term
from tests.test_step3 import FakeClient as FakeVoice

PEOPLE = (Person("0", "Ramesh", "hi-IN"), Person("1", "Murugan", "ta-IN"))
OLD = Terms(
    price=Term("8000 for painting 2 rooms.", ("8000",)),
    date=Term("Start on Monday.", ("सोमवार",)),
    work=Term("Painting 2 rooms.", ("2 कमरे",)),
    conditions=(Term("Buy the paint.", ("पेंट",), who="0"), Term("Bring the ladder.", ("सीढ़ी",), who="1")),
)
NOTHING = Terms(None, None, None, ())


def compare(new, *answers):
    results = [{"new": n, "reason": "", "old": o, "relation": r} for n, o, r in answers]
    return find_changes(OLD, new, client=FakeModel(json.dumps({"results": results})))


def test_terms_not_mentioned_again_stay():
    assert compare(NOTHING) == ((), OLD)


def test_rewording_is_not_a_change():
    new = Terms(Term("8000 in total.", ("8000",)), None, None, (Term("Purchase paint.", ("x",), who="0"),))
    assert compare(new, (1, 1, "same"), (2, 4, "same")) == ((), OLD)


@pytest.mark.parametrize(
    "new",
    [
        Terms(Term("9000 for painting 2 rooms.", ("9000",)), None, None, ()),
        Terms(None, Term("Start on Tuesday.", ("x",)), None, ()),
        Terms(None, None, Term("Painting 3 rooms.", ("x",)), ()),
        Terms(None, None, None, (Term("Buy the paint.", ("x",), who="1"),)),
    ],
)
def test_model_cannot_hide_a_different_number_day_or_person(new):
    old_number = 4 if new.conditions else {"price": 1, "date": 2, "work": 3}[
        next(f for f in ("price", "date", "work") if getattr(new, f))
    ]
    changes, _ = compare(new, (1, old_number, "same"))
    assert len(changes) == 1 and changes[0].old


def test_no_usable_reply_means_everything_mentioned_is_a_change():
    changes, _ = find_changes(OLD, OLD, client=FakeModel("garbage"))
    assert len(changes) == 5


def test_change_replaces_only_that_term():
    new = Terms(None, None, None, (Term("Rent a ladder.", ("x",), who="1"),))
    (change,), merged = compare(new, (1, 5, "replaces"))
    assert change.old.meaning == "Bring the ladder."
    assert merged.conditions == (OLD.conditions[0], new.conditions[0])
    assert merged.price == OLD.price


def test_extra_work_keeps_the_old_work():
    (change,), merged = compare(Terms(None, None, Term("Painting the kitchen.", ("x",)), ()), (1, 3, "adds"))
    assert merged.work.meaning == "Painting 2 rooms. Also: Painting the kitchen."
    assert change.new == merged.work


def test_new_promise_is_added():
    (change,), merged = compare(Terms(None, None, None, (Term("Clear the room.", ("x",), who="0"),)), (1, 0, "adds"))
    assert change.old is None and len(merged.conditions) == 3


def test_change_is_read_as_before_and_now():
    changes, _ = compare(Terms(Term("9000 in total.", ("9000",)), None, None, ()), (1, 1, "replaces"))
    change, rest = build_change_summary(changes, PEOPLE, PEOPLE[0], "hi-IN", client=FakeVoice())
    assert change.status == ASK and rest.status == INFO
    assert change.text.index("8000") < change.text.index("9000")


def test_unclear_change_cannot_be_confirmed():
    changes, _ = compare(Terms(Term("", ("x",), "why"), None, None, ()))
    assert build_change_summary(changes, PEOPLE, PEOPLE[0], None, client=FakeVoice())[0].status == REDO


def test_voices_are_mapped_to_the_saved_people():
    spoken = Transcript("x", None, (Turn("0", "a", 0, 1), Turn("1", "b", 1, 2)))
    assert [t.speaker for t in relabel(spoken, {"0": "1", "1": "0"}).turns] == ["1", "0"]


def test_bare_repeats_are_dropped_and_real_conditions_kept():
    said = ["9000 लगेंगे", "9000 दे दूँगा", "9000 काम के बाद दूँगा", "2000 एडवांस दूँगा", "2000 एडवांस दे देना"]
    transcript = Transcript(" ".join(said), None, tuple(Turn(str(i % 2), s, i, i) for i, s in enumerate(said)))
    data = reply(
        price=term("9000 for the job.", said[0]),
        conditions=[
            promise("me", "Pay 9000.", said[1]),
            promise("me", "Pay 9000 after the work.", said[2]),
            promise("unclear", "Accept 2000 advance.", said[4]),
            promise("me", "Pay 2000 in advance.", said[3]),
        ],
    )
    conditions = verify(data, transcript).conditions
    assert [c.meaning for c in conditions] == ["Pay 9000 after the work.", "Pay 2000 in advance."]
    assert conditions[1].who == "1"


def test_two_people_for_one_promise_are_both_kept():
    transcript = Transcript("x", None, (Turn("0", "पेंट मैं लाऊँगा", 0, 1), Turn("1", "पेंट मैं लूँगा", 1, 2)))
    both = [promise("me", "Buy the paint.", "पेंट मैं लाऊँगा"), promise("me", "Buy the paint.", "पेंट मैं लूँगा")]
    assert len(verify(reply(conditions=both), transcript).conditions) == 2


def answer(text):
    return Transcript(text, "hi-IN", (Turn("1", text, 0, 0),))


def test_questions_only_for_missing_or_unclear_terms():
    terms = Terms(None, OLD.date, Term("", ("x",), "why"), ())
    assert open_questions(terms) == ("price", "work")
    assert "साफ़ नहीं" in build_question("work", terms, "hi-IN", client=FakeVoice()).text
    assert open_questions(OLD) == ()


def test_answer_fills_the_term_with_the_real_words():
    model = FakeModel(json.dumps({"mentioned": True, "meaning": "8000 for the job.", "unclear": ""}), checked(True))
    # "for the job" goes: it adds nothing and was translated as employment
    assert extract_answer("price", answer("8000 रुपये"), client=model) == Term("8000.", ("8000 रुपये",), said_by="1")


def test_not_an_answer_stays_missing():
    model = FakeModel(json.dumps({"mentioned": False, "meaning": "", "unclear": ""}))
    assert extract_answer("price", answer("पता नहीं"), client=model) is None


def test_number_not_in_the_answer_is_never_shown():
    model = FakeModel(json.dumps({"mentioned": True, "meaning": "9000 for the job.", "unclear": ""}))
    assert extract_answer("price", answer("8000 रुपये"), client=model).meaning == ""


def test_spoken_answer_belongs_to_the_chosen_person():
    client = SimpleNamespace(speech_to_text=SimpleNamespace(
        transcribe=lambda **k: SimpleNamespace(transcript=" सोमवार ", language_code="hi-IN")))
    assert transcribe_answer(b"RIFF", "1", "hi-IN", client=client).turns == (Turn("1", "सोमवार", 0.0, 0.0),)
    client.speech_to_text.transcribe = lambda **k: SimpleNamespace(transcript="", language_code=None)
    with pytest.raises(TranscriptionError):
        transcribe_answer(b"RIFF", "1", None, client=client)


@pytest.fixture
def folder(tmp_path, monkeypatch):
    monkeypatch.setenv("DEALS_DIR", str(tmp_path))
    return tmp_path


def test_deal_survives_saving_and_keeps_its_history(folder):
    deal = deals.save_new(PEOPLE, OLD)
    assert deals.load(f" {deal.code[:4].lower()}-{deal.code[4:]} ") == deal
    changed = deals.save_change(deal, NOTHING)
    assert deals.load(deal.code) == changed
    assert [v.terms for v in changed.versions] == [OLD, NOTHING]
    with pytest.raises(deals.DealError):
        deals.save_change(deal, OLD)  # made from an outdated copy


@pytest.mark.parametrize("code", ["", "../../.env", "ABC", "AAAAAAAA"])
def test_wrong_codes_are_refused(folder, code):
    with pytest.raises(deals.DealError):
        deals.load(code)

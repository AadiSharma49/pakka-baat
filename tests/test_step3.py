"""Step 3 tests. No network: translation and speech are faked."""

import base64
import io
import wave
from pathlib import Path
from types import SimpleNamespace

import pytest
import streamlit as st
from streamlit.testing.v1 import AppTest

from pakkabaat import stt, summary, terms
from pakkabaat.stt import Transcript, Turn
from pakkabaat.summary import AGREED, ASK, DISPUTED, INCOMPLETE, MISSING, REDO, WAITING, Item, Person
from pakkabaat.summary import build_summary, join_audio, outcome
from pakkabaat.terms import Term, Terms

APP = str(Path(__file__).parent.parent / "app.py")
RAMESH = Person("0", "Ramesh", "hi-IN")
MURUGAN = Person("1", "", "ta-IN")
PEOPLE = (RAMESH, MURUGAN)

DEAL = Terms(
    price=Term("8000 for painting 2 rooms.", ("8000 रुपये",)),
    date=None,
    work=Term("Painting 2 rooms.", ("2 कमरों की पुताई",)),
    conditions=(Term("Buy the paint.", ("पेंट आप लाओगे",), who="0", said_by="1"),),
)


def wav(frames=100):
    out = io.BytesIO()
    with wave.open(out, "wb") as f:
        f.setparams((1, 2, 22050, 0, "NONE", ""))
        f.writeframes(b"\1\0" * frames)
    return out.getvalue()


class FakeClient:
    """Repeats the English text back unless told how to translate it."""

    def __init__(self, translations=None):
        self.translations = translations or {}
        self.text = self.text_to_speech = self
        self.translated, self.spoken = [], []

    def translate(self, *, input, **params):
        self.translated.append(input)
        return SimpleNamespace(translated_text=self.translations.get(input, input))

    def convert(self, *, text, **params):
        self.spoken.append((text, params["language_code"]))
        return SimpleNamespace(audios=[base64.b64encode(wav()).decode()])


def by_key(items):
    return {i.key: i for i in items}


def test_who_does_what_never_reaches_the_translator():
    client = FakeClient()
    items = by_key(build_summary(DEAL, PEOPLE, MURUGAN, "hi-IN", client=client))
    assert "Buy the paint." in client.translated
    assert not any("Ramesh" in text or "Speaker" in text for text in client.translated)
    assert "Ramesh" in items["condition-0"].text


def test_real_words_are_added_only_for_a_listener_who_speaks_that_language():
    hindi = by_key(build_summary(DEAL, PEOPLE, RAMESH, "hi-IN", client=FakeClient()))
    tamil = by_key(build_summary(DEAL, PEOPLE, MURUGAN, "hi-IN", client=FakeClient()))
    assert "“पेंट आप लाओगे”। क्या यह सही है?" in hindi["condition-0"].text
    assert "पेंट आप लाओगे" not in tamil["condition-0"].text


def test_unsaid_term_is_announced_and_not_asked():
    item = by_key(build_summary(DEAL, PEOPLE, RAMESH, "hi-IN", client=FakeClient()))["date"]
    assert item.status == MISSING and item.audio


@pytest.mark.parametrize(
    "english, translated, status",
    [
        ("8000 for painting 2 rooms.", "दो कमरों के लिए 8000", ASK),
        ("8000 for painting 2 rooms.", "2 कमरों के लिए 800", REDO),
        ("8000 for painting 2 rooms.", "2 कमरों के लिए 8000, 500 अलग", REDO),
        ("Start on Monday.", "सोमवार से शुरू करें।", ASK),
        ("Start on Monday.", "मंगलवार से शुरू करें।", REDO),
        ("Start on Monday.", "திங்கட்கிழமை தொடங்கவும்.", ASK),
    ],
)
def test_translation_that_changes_a_fact_is_not_read_out(english, translated, status):
    deal = Terms(Term(english, ("x",)), None, None, ())
    item = build_summary(deal, PEOPLE, RAMESH, None, client=FakeClient({english: translated}))[0]
    assert item.status == status
    assert (translated in item.text) == (status == ASK)


@pytest.mark.parametrize("term", [Term("", ("x",), "why"), Term("Buy the paint.", ("x",), "who?")])
def test_unclear_condition_cannot_be_confirmed(term):
    items = build_summary(Terms(None, None, None, (term,)), PEOPLE, RAMESH, None, client=FakeClient())
    assert items[-1].status == REDO


def test_joined_audio_holds_every_line():
    items = tuple(Item(str(i), ASK, "", wav(100)) for i in range(3))
    with wave.open(io.BytesIO(join_audio(items, pause_seconds=0))) as joined:
        assert joined.getnframes() == 300


def test_outcome_needs_a_yes_from_both_on_everything():
    items = (Item("price", ASK, "", b""), Item("date", MISSING, "", b""))
    both = {"0": items, "1": items}
    yes = {("0", "price"): True, ("1", "price"): True}
    assert outcome(both, yes) == AGREED
    assert outcome(both, {}) == WAITING
    assert outcome(both, {**yes, ("1", "price"): None}) == WAITING
    assert outcome(both, {**yes, ("1", "price"): False}) == DISPUTED
    assert outcome({"0": items}, yes) == INCOMPLETE
    assert outcome({"0": items, "1": (items[0], Item("work", REDO, "", b""))}, yes) == INCOMPLETE
    assert outcome({"0": (), "1": ()}, {}) == INCOMPLETE


@pytest.fixture
def app(monkeypatch):
    turns = (Turn("0", "2 कमरों की पुताई का कितना?", 0, 1), Turn("1", "8000 रुपये, पेंट आप लाओगे", 1, 2))
    transcript = Transcript("x", "hi-IN", turns)
    monkeypatch.setattr(st, "audio_input", lambda *a, **k: io.BytesIO(b"RIFF"))
    monkeypatch.setattr(stt, "transcribe", lambda *a, **k: transcript)
    monkeypatch.setattr(terms, "extract_terms", lambda *a, **k: DEAL)
    monkeypatch.setattr(summary, "make_client", FakeClient)
    at = AppTest.from_file(APP, default_timeout=20).run()
    at.checkbox(key="consent_1").check()
    at.checkbox(key="consent_2").check().run()
    for label in ("Write it down", "Find the terms", "Read it to both people"):
        press(at, label)
    return at


def press(at, label):
    next(b for b in at.button if b.label == label).click().run()
    assert not at.exception, at.exception


def answers(at):
    return [r for r in at.radio if (r.key or "").startswith("answer_")]


def test_both_people_confirm_on_screen(app):
    assert len(answers(app)) == 6  # price, work and one condition for each person
    for i in range(5):
        answers(app)[i].set_value(True)
    app.run()
    assert not any("Pakka!" in s.value for s in app.success), "one answer is still missing"
    answers(app)[5].set_value(True).run()
    assert any("Pakka!" in s.value for s in app.success)
    assert any("date" in w.value for w in app.warning)


def test_a_no_stops_the_deal_and_changes_drop_old_answers(app):
    for radio in answers(app):
        radio.set_value(True)
    answers(app)[0].set_value(False)
    app.run()
    assert any("Not agreed" in e.value for e in app.error)

    app.selectbox(key="language_1").set_value("ta-IN").run()
    assert not answers(app), "a summary in the old language must not be confirmable"
    press(app, "Read it to both people")
    assert [r.value for r in answers(app)] == [None] * 6

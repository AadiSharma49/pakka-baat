"""The whole app on screen: save a deal, answer a missing term, change the deal later. No network."""

import pytest

from pakkabaat import changes, deals, stt, terms
from pakkabaat.changes import Change
from pakkabaat.terms import Term
from tests.test_step3 import DEAL, FakeClient, answers, app, press  # noqa: F401  (app is a fixture)


@pytest.fixture(autouse=True)
def folder(tmp_path, monkeypatch):
    monkeypatch.setenv("DEALS_DIR", str(tmp_path))


def say_yes(at):
    for radio in answers(at):
        radio.set_value(True)
    at.run()
    assert not at.exception, at.exception


def test_deal_is_saved_only_after_both_agree(app):  # noqa: F811
    assert not any(b.label == "Save this deal" for b in app.button)
    say_yes(app)
    press(app, "Save this deal")
    assert deals.load(app.code[0].value).terms.price.meaning == DEAL.price.meaning
    assert not any(b.label == "Save this deal" for b in app.button), "must not save twice"


def test_missing_date_is_asked_and_filled(app, monkeypatch):  # noqa: F811
    say_yes(app)
    press(app, "🔊 Ask aloud")
    app.radio(key="who_answers").set_value(_person(app, 1)).run()

    monkeypatch.setattr(stt, "transcribe_answer", lambda *a, **k: stt.Transcript("पता नहीं", None, ()))
    monkeypatch.setattr(terms, "extract_answer", lambda *a, **k: None)
    press(app, "Add this answer")
    assert any("stays empty" in w.value for w in app.warning)

    monkeypatch.setattr(terms, "extract_answer", lambda *a, **k: Term("Start on Friday.", ("शुक्रवार",), said_by="1"))
    press(app, "Add this answer")
    assert any("Start on Friday." in s.value for s in app.success)
    assert not answers(app), "a new term needs a new confirmation"
    assert not any(b.label == "🔊 Ask aloud" for b in app.button)


def _person(at, index):
    return at.session_state["summaries"][0][0][index]


def test_saved_deal_is_changed_after_both_agree(app, monkeypatch):  # noqa: F811
    say_yes(app)
    press(app, "Save this deal")
    code = app.code[0].value
    new = Term("9000 for the job.", ("9000",))
    merged = terms.Terms(new, DEAL.date, DEAL.work, DEAL.conditions)
    monkeypatch.setattr(changes, "find_changes", lambda *a, **k: ((Change("price", "price", DEAL.price, new),), merged))
    monkeypatch.setattr(changes, "make_client", FakeClient)

    app.radio(key="mode").set_value("Change a saved deal").run()
    app.text_input[0].set_value(code)
    press(app, "Open")
    app.checkbox(key="consent_1").check()
    app.checkbox(key="consent_2").check().run()
    press(app, "Write it down")
    voice = next(r for r in app.radio if (r.key or "").startswith("voice_"))
    voice.set_value(deals.load(code).people[1]).run()
    press(app, "Find what changed")
    press(app, "Read it to both people")
    assert len(answers(app)) == 2, "only the change is asked"
    assert deals.load(code).terms.price.meaning == DEAL.price.meaning, "nothing changes before both agree"
    say_yes(app)
    press(app, "Save this deal")
    assert [v.terms.price.meaning for v in deals.load(code).versions] == [DEAL.price.meaning, new.meaning]


def test_merged_voices_do_not_block_the_deal(app, monkeypatch):  # noqa: F811
    seen = []
    merged = stt.Transcript("8000, ठीक है", "hi-IN", (stt.Turn("0", "8000, ठीक है", 0, 1),))
    monkeypatch.setattr(stt, "transcribe", lambda *a, **k: merged)
    monkeypatch.setattr(terms, "extract_terms", lambda t, **k: seen.append(t) or terms.Terms(DEAL.price, None, None, ()))
    for label in ("Write it down", "Find the terms", "Read it to both people"):
        press(app, label)
    assert seen[0].turns == (), "words must not be pinned on one person"
    assert any("told apart" in w.value for w in app.warning)
    say_yes(app)
    assert any("Pakka!" in s.value for s in app.success)

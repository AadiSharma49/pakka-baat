"""Step 2 tests. No network: the model's reply is faked."""

import json
from types import SimpleNamespace

import pytest

from pakkabaat.stt import Transcript, Turn
from pakkabaat.terms import ExtractionError, extract_terms, verify

LINES = [
    "भैया, 2 कमरों की पुताई का कितना लोगे?",
    "8,000 रुपये लगेंगे।",
    "ठीक है, सोमवार से शुरू कर दो।",
    "पेंट अप लाओगे, मजदूरी मेरी।",
]
TRANSCRIPT = Transcript(
    text=" ".join(LINES),
    language_code="hi-IN",
    turns=tuple(Turn(str(i % 2), line, i, i + 1) for i, line in enumerate(LINES)),
)


def term(meaning, *quotes, unclear=""):
    return {"meaning": meaning, "quotes": list(quotes), "unclear": unclear}


def promise(who, meaning, *quotes):
    return {**term(meaning, *quotes), "who": who}


def reply(**fields):
    return {"price": None, "date": None, "work": None, "conditions": [], **fields}


def test_honest_terms_are_kept_despite_punctuation():
    terms = verify(
        reply(
            price=term("The price is 8000 rupees.", "8000 रुपये लगेंगे"),
            date=term("Work starts Monday.", "सोमवार से शुरू कर दो"),
            work=term("Speaker 1 will paint 2 rooms.", "2 कमरों की पुताई"),
        ),
        TRANSCRIPT,
    )
    assert terms.price.meaning == "The price is 8000 rupees."
    assert terms.price.unclear == ""
    assert terms.date and terms.work


def test_invented_term_shows_none_of_the_models_words():
    terms = verify(
        reply(conditions=[term("An advance of 2000 is paid.", "2000 रुपये एडवांस")]),
        TRANSCRIPT,
    )
    (condition,) = terms.conditions
    assert condition.meaning == "" and condition.quotes == ()
    assert condition.unclear
    assert terms.price is None  # never mentioned by the model: "not said"


def test_part_of_a_number_is_not_a_quote():
    assert verify(reply(price=term("800 rupees.", "800")), TRANSCRIPT).price.quotes == ()


def test_wrong_number_with_a_real_quote_is_not_shown():
    price = verify(reply(price=term("The price is 9000 rupees.", "8000 रुपये")), TRANSCRIPT).price
    assert price.meaning == ""
    assert price.unclear


def test_quote_may_not_stitch_two_speakers_together():
    assert verify(reply(work=term("x", "कितना लोगे 8000 रुपये")), TRANSCRIPT).work.quotes == ()


def checked(*verdicts):
    return json.dumps({"results": [{"claim": i, "supported": v} for i, v in enumerate(verdicts, 1)]})


class FakeClient:
    def __init__(self, *contents):
        self.contents, self.chat, self.calls = contents, self, 0

    def completions_v2(self, **params):
        self.params = params
        content = self.contents[min(self.calls, len(self.contents) - 1)]
        self.calls += 1
        message = SimpleNamespace(content=content)
        return SimpleNamespace(choices=[SimpleNamespace(message=message)])


def test_speakers_are_sent_to_the_model():
    client = FakeClient(json.dumps(reply()))
    extract_terms(TRANSCRIPT, client=client)
    assert client.params["model"] == "sarvam-105b"
    assert client.calls == 1  # nothing was claimed, so there is nothing to check
    assert f"Speaker 1: {LINES[1]}" in client.params["messages"][1]["content"]


@pytest.mark.parametrize("content", [None, "not json", "[]"])
def test_unreadable_reply_is_an_error(content):
    with pytest.raises(ExtractionError):
        extract_terms(TRANSCRIPT, client=FakeClient(content))


def test_bad_replies_are_retried():
    good = reply(price=term("8000 rupees.", "8000 रुपये"))
    empty = reply(price=term("8000 rupees."))
    client = FakeClient("\n\n", json.dumps(empty), json.dumps(good), checked(True))
    assert extract_terms(TRANSCRIPT, client=client).price.quotes == ("8000 रुपये",)
    assert client.calls == 4


def test_good_reply_is_not_retried():
    client = FakeClient(json.dumps(reply()))
    extract_terms(TRANSCRIPT, client=client)
    assert client.calls == 1


def test_claim_not_confirmed_by_second_pass_loses_its_wording():
    extracted = reply(conditions=[term("Payment is made after the work.", "8000 रुपये")])
    result = extract_terms(TRANSCRIPT, client=FakeClient(json.dumps(extracted), checked(False)))
    assert result.conditions[0].meaning == ""
    assert result.conditions[0].unclear


def test_broken_second_pass_confirms_nothing():
    extracted = reply(price=term("The price is 8000 rupees.", "8000 रुपये"))
    result = extract_terms(TRANSCRIPT, client=FakeClient(json.dumps(extracted), "garbage"))
    assert result.price.meaning == ""


def test_term_marked_not_mentioned_is_not_said():
    missing = {**term("No price was mentioned.", "ठीक है"), "mentioned": False}
    assert verify(reply(price=missing), TRANSCRIPT).price is None


def test_number_from_elsewhere_in_the_talk_does_not_flag_the_price():
    price = verify(reply(price=term("8000 rupees for 2 rooms.", "8000 रुपये")), TRANSCRIPT).price
    assert price.meaning and not price.unclear


def test_number_spoken_as_a_word_is_recognised():
    transcript = Transcript("இரண்டு அறைக்கு", "ta-IN", ())
    work = verify(reply(work=term("Painting 2 rooms.", "இரண்டு அறைக்கு")), transcript).work
    assert work.meaning and not work.unclear


def test_objection_found_by_second_pass_marks_the_term_unclear():
    extracted = reply(price=term("8000 rupees.", "8000 रुपये"))
    check = json.dumps({"results": [{"claim": 1, "supported": True, "objected": True}]})
    price = extract_terms(TRANSCRIPT, client=FakeClient(json.dumps(extracted), check)).price
    assert price.meaning and price.unclear


def test_me_and_you_become_the_right_people():
    # Speaker 1 says: "you will bring the paint, the labour is mine"
    paint = promise("you", "Bring the paint.", "पेंट अप लाओगे")
    labour = promise("me", "Do the labour.", "मजदूरी मेरी")
    terms = verify(reply(conditions=[paint, labour]), TRANSCRIPT)
    assert [c.who for c in terms.conditions] == ["0", "1"]
    assert not any(c.unclear for c in terms.conditions)


@pytest.mark.parametrize("who", ["unclear", None, "nonsense"])
def test_unknown_doer_is_flagged(who):
    paint = promise(who, "Bring the paint.", "पेंट अप लाओगे")
    (condition,) = verify(reply(conditions=[paint]), TRANSCRIPT).conditions
    assert condition.who == "" and condition.unclear


@pytest.mark.parametrize("doer, who", [("you", "0"), ("me", ""), ("unclear", ""), ("none", "")])
def test_both_passes_must_agree_on_the_doer(doer, who):
    extracted = reply(conditions=[promise("you", "Bring the paint.", "पेंट अप लाओगे")])
    check = json.dumps({"results": [{"claim": 1, "supported": True, "objected": False, "doer": doer}]})
    (condition,) = extract_terms(TRANSCRIPT, client=FakeClient(json.dumps(extracted), check)).conditions
    assert condition.who == who
    assert bool(condition.unclear) == (who == "")


def test_lone_advance_is_not_the_price():
    transcript = Transcript("2000 रुपये एडवांस दूँगा", "hi-IN", ())
    price = verify(reply(price=term("2000 as advance.", "2000 रुपये एडवांस")), transcript).price
    assert price.meaning == "" and "advance" in price.unclear

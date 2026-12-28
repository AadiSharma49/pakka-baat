"""Step 3: read the terms to each person in their language, and collect their answers.

The translator only ever sees the bare fact ("Buy the paint."). It is never given
who must do it: in tests it swapped the two people. Who does what is put in by the
fixed sentences below. Numbers and weekdays are compared after translation, and a
line that does not match is not read out as a fact.
"""

import base64
import io
import wave
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass

from sarvamai import SarvamAI
from sarvamai.core.api_error import ApiError

from pakkabaat.stt import _api_error_message, make_client
from pakkabaat.terms import BOTH, FIELDS, Term, Terms, numbers_in, spoken_numbers

TRANSLATE_MODEL = "sarvam-translate:v1"
SPEECH_MODEL = "bulbul:v4-flash"
SAMPLE_RATE = 22050
RETRY = {"max_retries": 4}

ASK = "ask"  # read out, needs a yes or no
REDO = "redo"  # too unclear to confirm; talk about it again
MISSING = "missing"  # nobody mentioned it
INFO = "info"  # read out, nothing to answer

PHRASES = {
    "hi-IN": {
        "voice": "ritu_hi_customer",
        "people": ("पहले व्यक्ति", "दूसरे व्यक्ति"),
        "both": "दोनों",
        "price": "कीमत",
        "date": "समय",
        "work": "काम",
        "condition": "शर्त",
        "fact": "{label}: {text}",
        "promise": "{who} को यह करना है: {text}",
        "words": "बातचीत में कहा गया था: “{quote}”।",
        "not_agreed": "इस पर अभी साफ़ हाँ नहीं हुई थी।",
        "question": "क्या यह सही है?",
        "redo": "{label} साफ़ नहीं है। इस पर दोबारा बात कीजिए।",
        "missing": "{label} के बारे में कोई बात नहीं हुई।",
        "unclear": "{label} साफ़ नहीं है।",
        "ask_price": "इस काम के कुल कितने रुपये लगेंगे?",
        "ask_date": "काम कब शुरू होगा, या कब तक पूरा होगा?",
        "ask_work": "कौन सा काम करना है?",
        "before": "पहले यह तय था। {text}",
        "now": "अब यह होगा। {text}",
        "added": "यह नई बात जुड़ी है।",
        "rest": "बाकी सब पहले जैसा ही रहेगा।",
        "yes": "✅ हाँ, सही है",
        "no": "❌ नहीं, गलत है",
    },
    "ta-IN": {
        "voice": "vijay_ta_narration",
        "people": ("முதல் நபர்", "இரண்டாவது நபர்"),
        "both": "இருவரும்",
        "price": "விலை",
        "date": "நேரம்",
        "work": "வேலை",
        "condition": "நிபந்தனை",
        "fact": "{label}: {text}",
        "promise": "{who} செய்ய வேண்டியது: {text}",
        "words": "பேச்சில் சொன்னது: “{quote}”.",
        "not_agreed": "இதற்கு இன்னும் தெளிவாக சம்மதம் சொல்லவில்லை.",
        "question": "இது சரியா?",
        "redo": "{label} தெளிவாக இல்லை. இதைப் பற்றி மீண்டும் பேசுங்கள்.",
        "missing": "{label} பற்றி எதுவும் பேசவில்லை.",
        "unclear": "{label} தெளிவாக இல்லை.",
        "ask_price": "இந்த வேலைக்கு மொத்தம் எவ்வளவு ரூபாய் ஆகும்?",
        "ask_date": "வேலை எப்போது தொடங்கும், அல்லது எப்போது முடியும்?",
        "ask_work": "என்ன வேலை செய்ய வேண்டும்?",
        "before": "முன்பு முடிவு செய்தது இது. {text}",
        "now": "இனி இப்படி இருக்கும். {text}",
        "added": "இது புதிதாக சேர்ந்தது.",
        "rest": "மற்ற எல்லாம் முன்பு போலவே இருக்கும்.",
        "yes": "✅ ஆம், சரி",
        "no": "❌ இல்லை, தவறு",
    },
}

# Word stems per weekday, Monday first, in English, Hindi and Tamil.
WEEKDAYS = (
    ("monday", "सोमवार", "திங்க"),
    ("tuesday", "मंगलवार", "செவ்வா"),
    ("wednesday", "बुधवार", "புதன்"),
    ("thursday", "गुरुवार", "गुरूवार", "बृहस्पतिवार", "வியாழ"),
    ("friday", "शुक्रवार", "வெள்ளி"),
    ("saturday", "शनिवार", "சனி"),
    ("sunday", "रविवार", "इतवार", "ஞாயி"),
)


class SummaryError(Exception):
    """A failure with a message that is safe to show to the user."""


@dataclass(frozen=True)
class Person:
    speaker: str  # diarization label
    name: str  # may be ""
    language: str  # key of PHRASES


@dataclass(frozen=True)
class Item:
    key: str  # "price", "condition-0"...; the same for both people
    status: str
    text: str
    audio: bytes  # WAV


def weekdays(text: str) -> set[int]:
    text = text.casefold()
    return {day for day, stems in enumerate(WEEKDAYS) if any(stem in text for stem in stems)}


def _same_facts(english: str, translated: str) -> bool:
    wanted = numbers_in(english)
    return (
        wanted <= spoken_numbers(translated)
        and numbers_in(translated) <= wanted
        and weekdays(english) == weekdays(translated)
    )


def _translate(text: str, language: str, client: SarvamAI) -> str | None:
    """None if the translation changed a number or a day."""
    response = client.text.translate(
        input=text,
        source_language_code="en-IN",
        target_language_code=language,
        model=TRANSLATE_MODEL,
        request_options=RETRY,
    )
    translated = response.translated_text.strip()
    return translated if translated and _same_facts(text, translated) else None


def speak(text: str, language: str, client: SarvamAI) -> bytes:
    response = client.text_to_speech.convert(
        text=text[:2500],
        language_code=language,
        model=SPEECH_MODEL,
        speaker=PHRASES[language]["voice"],
        speech_sample_rate=SAMPLE_RATE,
        enable_preprocessing=True,  # reads 8000 as a number, not digit by digit
        request_options=RETRY,
    )
    return base64.b64decode(response.audios[0])


def display_name(speaker: str, people: tuple[Person, ...], language: str) -> str:
    phrases = PHRASES[language]
    if speaker == BOTH:
        return phrases["both"]
    for i, person in enumerate(people):
        if person.speaker == speaker:
            return person.name.strip() or phrases["people"][i]
    raise ValueError(f"unknown speaker {speaker!r}")


def describe(
    kind: str,
    term: Term,
    people: tuple[Person, ...],
    language: str,
    spoken_language: str | None,
    client: SarvamAI,
) -> str | None:
    """One term as a sentence, or None if it is too unclear to state as a fact."""
    phrases = PHRASES[language]
    if not term.meaning or (kind == "condition" and not term.who):
        return None
    translated = _translate(term.meaning, language, client)
    if translated is None:
        return None
    if kind != "condition":
        return phrases["fact"].format(label=phrases[kind], text=translated)
    text = phrases["promise"].format(who=display_name(term.who, people, language), text=translated)
    if language == spoken_language:  # the listener can judge the real words too
        # The stop after the quote keeps the voice from running it into the question.
        quote = ", ".join(q.strip(" ।.,?!") for q in term.quotes)
        text += " " + phrases["words"].format(quote=quote)
    return text


def _line(kind, term, people, language, spoken_language, client) -> tuple[str, str]:
    """Status and sentence for one term."""
    phrases = PHRASES[language]
    if term is None:
        return MISSING, phrases["missing"].format(label=phrases[kind])
    text = describe(kind, term, people, language, spoken_language, client)
    if text is None:
        return REDO, phrases["redo"].format(label=phrases[kind])
    if term.unclear:
        text += " " + phrases["not_agreed"]
    return ASK, f"{text} {phrases['question']}"


def open_questions(terms: Terms) -> tuple[str, ...]:
    """Price, date or work that nobody said, or that could not be understood."""
    return tuple(name for name in FIELDS if not getattr(terms, name) or not getattr(terms, name).meaning)


def build_question(field: str, terms: Terms, language: str, *, client: SarvamAI | None = None) -> Item:
    """Step 5: ask aloud for a missing term. It only asks; it never suggests an answer."""
    phrases = PHRASES[language]
    opening = phrases["unclear" if getattr(terms, field) else "missing"].format(label=phrases[field])
    text = f"{opening} {phrases[f'ask_{field}']}"
    try:
        return Item(field, INFO, text, speak(text, language, client or make_client()))
    except ApiError as e:
        raise SummaryError(_api_error_message(e)) from e


def build_summary(
    terms: Terms,
    people: tuple[Person, ...],
    listener: Person,
    spoken_language: str | None,
    *,
    client: SarvamAI | None = None,
) -> tuple[Item, ...]:
    """Everything one person needs to hear, in their language."""
    client = client or make_client()
    rows = [(name, name, getattr(terms, name)) for name in FIELDS]
    rows += [(f"condition-{i}", "condition", c) for i, c in enumerate(terms.conditions)]

    def make(row) -> Item:
        key, kind, term = row
        status, text = _line(kind, term, people, listener.language, spoken_language, client)
        return Item(key, status, text, speak(text, listener.language, client))

    try:
        with ThreadPoolExecutor(3) as pool:
            return tuple(pool.map(make, rows))
    except ApiError as e:
        raise SummaryError(_api_error_message(e)) from e


def join_audio(items: tuple[Item, ...], pause_seconds: float = 0.7) -> bytes:
    """One WAV with every line, so a person can listen to the whole deal."""
    out = io.BytesIO()
    with wave.open(out, "wb") as joined:
        for i, item in enumerate(items):
            with wave.open(io.BytesIO(item.audio)) as clip:
                if i == 0:
                    joined.setparams(clip.getparams())
                size = clip.getsampwidth() * clip.getnchannels()
                joined.writeframes(clip.readframes(clip.getnframes()))
                joined.writeframes(b"\0" * (int(clip.getframerate() * pause_seconds) * size))
    return out.getvalue()


WAITING, DISPUTED, INCOMPLETE, AGREED = "waiting", "disputed", "incomplete", "agreed"


def outcome(summaries: dict[str, tuple[Item, ...]], answers: dict[tuple[str, str], bool | None]) -> str:
    """The deal is agreed only if both people said yes to every single term.

    answers is keyed by (speaker, item key). No answer never counts as a yes.
    """
    asked = [(speaker, i.key) for speaker, items in summaries.items() for i in items if i.status == ASK]
    given = [answers.get(a) for a in asked]
    if any(g is False for g in given):
        return DISPUTED
    if any(g is not True for g in given):
        return WAITING
    unclear = any(i.status == REDO for items in summaries.values() for i in items)
    if len(summaries) < 2 or not asked or unclear:
        return INCOMPLETE
    return AGREED

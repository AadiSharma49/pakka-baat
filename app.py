"""Pakka Baat: record a spoken deal, read it to both people, and keep what they agreed."""

import hashlib
from dataclasses import replace
from pathlib import Path

import streamlit as st
from dotenv import load_dotenv

from pakkabaat.changes import build_change_summary, find_changes, relabel
from pakkabaat.deals import DealError, load, save_change, save_new
from pakkabaat.stt import TranscriptionError, transcribe, transcribe_answer
from pakkabaat.summary import (
    AGREED,
    ASK,
    DISPUTED,
    INCOMPLETE,
    MISSING,
    PHRASES,
    Person,
    SummaryError,
    build_question,
    build_summary,
    join_audio,
    open_questions,
    outcome,
)
from pakkabaat.terms import BOTH, FIELDS, ExtractionError, extract_answer, extract_terms

load_dotenv(Path(__file__).with_name(".env"))

LANGUAGES = {"हिन्दी (Hindi)": "hi-IN", "தமிழ் (Tamil)": "ta-IN", "Auto-detect": "unknown"}
LISTENING = {code: label for label, code in LANGUAGES.items() if code in PHRASES}
NEW, CHANGE = "New deal", "Change a saved deal"
FAILURES = (TranscriptionError, ExtractionError, SummaryError, DealError)
state = st.session_state


def drop(*keys: str) -> None:
    for key in keys:
        state.pop(key, None)


def forget_answers() -> None:
    """New terms make every earlier summary and answer worthless."""
    drop("summaries", "saved")


def forget_terms() -> None:
    drop("terms", "questions", "changes")
    forget_answers()


def forget() -> None:
    """Drop everything derived from a recording."""
    drop("result")
    forget_terms()


def start_over() -> None:
    forget()
    drop("deal")


def show_term(label: str, term) -> None:
    if term is None:
        st.warning(f"**{label}:** not said")
        return
    if not term.quotes:
        st.warning(f"**{label}:** {term.unclear}")
        return
    box = st.warning if term.unclear else st.success
    box(f"**{label}:** {term.meaning or 'see the spoken words'}")
    st.text("Spoken: " + " / ".join(term.quotes))
    if term.unclear:
        st.caption(f"Needs checking: {term.unclear}")


def show_terms(terms, name_of) -> None:
    for field in FIELDS:
        show_term(field.capitalize(), getattr(terms, field))
    for condition in terms.conditions:
        doer = {"": "", BOTH: " (both)"}.get(condition.who, f" ({name_of(condition.who)})")
        show_term(f"Condition{doer}", condition)
    if not terms.conditions:
        st.info("No other conditions were said.")


def ask_consent() -> None:
    st.subheader("1. Consent")
    st.markdown(
        """
**Both people must agree before anything is recorded.**
Your voices will be sent to Sarvam AI to be turned into text, and the summary is read aloud by Sarvam AI.
If you save the deal, your names, the terms and the words spoken about them are kept. The recording is not.

**दोनों की सहमति के बिना रिकॉर्डिंग नहीं होगी।** आपकी आवाज़ लिखित रूप में बदलने के लिए Sarvam AI को भेजी जाएगी।
सौदा सेव करने पर नाम, शर्तें और उनसे जुड़े शब्द रखे जाएँगे, रिकॉर्डिंग नहीं।

**இருவரும் ஒப்புக்கொண்டால்தான் பதிவு செய்யப்படும்.** உங்கள் குரல் எழுத்தாக மாற்றப்பட Sarvam AI-க்கு அனுப்பப்படும்.
ஒப்பந்தத்தை சேமித்தால் பெயர்கள், நிபந்தனைகள், அவற்றைப் பற்றி பேசிய வார்த்தைகள் வைக்கப்படும்; குரல் பதிவு வைக்கப்படாது.
"""
    )
    agree = "I agree · मैं सहमत हूँ · நான் ஒப்புக்கொள்கிறேன்"
    first = st.checkbox(f"Person 1: {agree}", key="consent_1")
    second = st.checkbox(f"Person 2: {agree}", key="consent_2")
    if not (first and second):
        forget()  # withdrawing consent discards the transcript and terms
        st.info("Recording is off until both people agree.")
        st.stop()


def record(mode: str):
    """The transcript of the current recording. Stops the page until there is one."""
    st.subheader("2. Record the deal" if mode == NEW else "2. Record the new conversation")
    language = LANGUAGES[st.radio("Language being spoken", list(LANGUAGES), horizontal=True)]
    recording = st.audio_input("Press the microphone, talk about the deal, then press stop", key=f"recording_{mode}")
    if recording is None:
        forget()
        st.stop()

    audio = recording.getvalue()
    recording_id = (hashlib.sha256(audio).hexdigest(), language)
    # Never show a transcript or terms that belong to an earlier recording.
    if state.get("result", (None, None))[0] != recording_id:
        forget()

    if st.button("Write it down", type="primary"):
        forget()
        try:
            with st.spinner("Listening to the recording..."):
                state["result"] = (recording_id, transcribe(audio, language))
        except FAILURES as e:
            st.error(str(e))
    if "result" not in state:
        st.stop()

    transcript = state["result"][1]
    st.subheader("3. What was said")
    st.caption(f"Language: {transcript.language_code or 'not detected'}")
    for turn in transcript.turns:
        st.text(f"Speaker {turn.speaker}: {turn.text}")
    if not transcript.turns:
        st.text(transcript.text)
    if len({turn.speaker for turn in transcript.turns}) != 2:
        # Happens in very short talks. The words are still good and both people still confirm
        # every line, but nothing may be concluded about who said what.
        st.warning(
            "The two voices could not be told apart. You can go on, but a promise will be marked unclear, "
            "because it is not known who made it. To avoid this, record again and speak a little longer."
        )
        return replace(transcript, turns=())
    return transcript


def voices(transcript) -> list[tuple[str, str]]:
    """Each speaker label with the first thing that voice said."""
    if not transcript.turns:
        return [("0", ""), ("1", "")]
    labels = sorted({turn.speaker for turn in transcript.turns})
    return [(label, next(t.text for t in transcript.turns if t.speaker == label)) for label in labels]


def ask_people(transcript) -> tuple[Person, ...]:
    people = []
    for i, (column, (speaker, sample)) in enumerate(zip(st.columns(2), voices(transcript)), 1):
        with column:
            st.markdown(f"**Person {i}**" + (f" (Speaker {speaker})" if sample else ""))
            if sample:
                st.text(f"Said: {sample}")
            name = st.text_input("Name (optional)", key=f"name_{speaker}", max_chars=40)
            spoken = transcript.language_code
            listen = st.selectbox(
                "Listens in",
                list(LISTENING),
                index=list(LISTENING).index(spoken) if spoken in LISTENING else 0,
                format_func=LISTENING.get,
                key=f"language_{speaker}",
            )
            people.append(Person(speaker, name.strip(), listen))
    return tuple(people)


def label_of(person: Person, people: tuple[Person, ...]) -> str:
    return person.name or f"Person {people.index(person) + 1}"


def ask_missing(transcript, people: tuple[Person, ...]) -> None:
    """Ask aloud for a missing price, date or work, and listen to the answer."""
    fields = open_questions(state["terms"])
    if not fields:
        return
    st.subheader("Something is missing")
    st.caption("You can answer aloud, or leave it. Whatever is not said stays empty.")
    field = fields[0] if len(fields) == 1 else st.radio(
        "Ask about", fields, format_func=str.capitalize, horizontal=True, key="ask_about"
    )
    languages = tuple(dict.fromkeys(p.language for p in people))
    wanted = (field, languages)
    if st.button("🔊 Ask aloud", key="ask_aloud"):
        try:
            with st.spinner("Preparing the question..."):
                state["questions"] = (
                    wanted,
                    tuple(build_question(field, state["terms"], language) for language in languages),
                )
        except FAILURES as e:
            st.error(str(e))
    if state.get("questions", (None,))[0] != wanted:
        return

    questions = state["questions"][1]
    for question in questions:
        st.text(question.text)
    st.audio(join_audio(questions), format="audio/wav", autoplay=True)
    who = st.radio(
        "Who is answering?",
        people,
        index=None,
        format_func=lambda p: label_of(p, people),
        horizontal=True,
        key="who_answers",
    )
    # A new key after each accepted answer, so an old recording cannot answer the next question.
    clip = st.audio_input("Record the answer (up to 30 seconds)", key=f"answer_clip_{field}_{state.get('answered', 0)}")
    if st.button("Add this answer", disabled=who is None or clip is None):
        try:
            with st.spinner("Listening to the answer..."):
                answer = transcribe_answer(clip.getvalue(), who.speaker, transcript.language_code)
                term = extract_answer(field, answer)
        except FAILURES as e:
            st.error(str(e))
            return
        if term is None or not term.meaning:
            st.warning(f"Heard: “{answer.text}”. That did not clearly give the {field}, so it stays empty.")
            return
        state["terms"] = replace(state["terms"], **{field: term})
        state["answered"] = state.get("answered", 0) + 1
        drop("questions")
        forget_answers()
        st.rerun()


def confirm(people: tuple[Person, ...], basis, build, save) -> None:
    """Read the lines to both people and collect a yes or no from each for every line."""
    # A summary made from other names, languages or terms must not be confirmed.
    if state.get("summaries", (None,))[0] != basis:
        forget_answers()

    if st.button("Read it to both people", type="primary"):
        forget_answers()
        try:
            with st.spinner("Preparing the voices..."):
                made = {p.speaker: build(p) for p in people}
            # A new number gives the answer buttons new keys, so old answers cannot carry over.
            state["round"] = state.get("round", 0) + 1
            state["summaries"] = (basis, made)
        except FAILURES as e:
            st.error(str(e))
    if "summaries" not in state:
        return

    summaries = state["summaries"][1]
    answers = {}
    for column, person in zip(st.columns(2), people):
        phrases = PHRASES[person.language]
        items = summaries[person.speaker]
        with column, st.container(border=True):
            st.markdown(f"**{LISTENING[person.language]}**")
            st.text(person.name or phrases["people"][people.index(person)])
            st.caption("Listen to everything")
            st.audio(join_audio(items), format="audio/wav")
            for item in items:
                st.divider()
                st.text(item.text)
                st.audio(item.audio, format="audio/wav")
                if item.status == ASK:
                    answers[person.speaker, item.key] = st.radio(
                        phrases["question"],
                        [True, False],
                        index=None,
                        format_func=lambda yes, words=phrases: words["yes" if yes else "no"],
                        key=f"answer_{state['round']}_{person.speaker}_{item.key}",
                        label_visibility="collapsed",
                        disabled="saved" in state,
                    )

    result = outcome(summaries, answers)
    if result == DISPUTED:
        st.error("Not agreed. Someone said no. Talk about that term and record again.")
    elif result == INCOMPLETE:
        st.warning("Not final yet. Some terms were not clear. Talk about them and record again.")
    elif result != AGREED:
        st.info("Waiting for both people to answer every term.")
    if result != AGREED:
        return

    st.success("🤝 Pakka! Both people said yes to every term that was read out.")
    missing = [i.key for i in summaries[people[0].speaker] if i.status == MISSING]
    if missing:
        st.warning(f"Still never discussed: {', '.join(missing)}.")
    if "saved" not in state and st.button("Save this deal", type="primary"):
        try:
            state["saved"] = save().code
            st.rerun()
        except FAILURES as e:
            st.error(str(e))
    if "saved" in state:
        st.markdown("**Saved. Write down this code.** You need it to change the deal later.")
        st.code(f"{state['saved'][:4]}-{state['saved'][4:]}", language=None)


def new_deal() -> None:
    ask_consent()
    transcript = record(NEW)

    st.subheader("4. The deal")
    if st.button("Find the terms", type="primary"):
        forget_terms()
        try:
            with st.spinner("Reading the deal..."):
                state["terms"] = extract_terms(transcript)
        except FAILURES as e:
            st.error(str(e))
    if "terms" not in state:
        return
    show_terms(state["terms"], lambda speaker: f"Speaker {speaker}")

    st.subheader("5. Who is who")
    people = ask_people(transcript)
    ask_missing(transcript, people)

    st.subheader("6. Hear it and confirm")
    terms = state["terms"]
    confirm(
        people,
        (people, terms),
        lambda person: build_summary(terms, people, person, transcript.language_code),
        lambda: save_new(people, terms),
    )


def change_deal() -> None:
    with st.form("open_deal"):
        code = st.text_input("Deal code", max_chars=12)
        if st.form_submit_button("Open"):
            start_over()
            try:
                state["deal"] = load(code)
            except DealError as e:
                st.error(str(e))
    if "deal" not in state:
        return

    deal = state["deal"]
    people = deal.people
    names = {p.speaker: label_of(p, people) for p in people}
    st.subheader("Agreed so far")
    st.caption(f"Version {len(deal.versions)}, agreed {deal.versions[-1].agreed_at[:16].replace('T', ' ')} UTC")
    show_terms(deal.terms, names.get)

    ask_consent()
    transcript = record(CHANGE)

    who_is_who = {}
    if transcript.turns:
        st.subheader("4. Who is who")
        (first, sample), (second, _) = voices(transcript)
        st.text(f"Speaker {first} said: {sample}")
        chosen = st.radio(
            f"Who is Speaker {first}?",
            people,
            index=None,
            format_func=lambda p: names[p.speaker],
            horizontal=True,
            key=f"voice_{state['result'][0][0]}",
        )
        if chosen is None:
            return
        other = next(p for p in people if p != chosen)
        who_is_who = {first: chosen.speaker, second: other.speaker}

    st.subheader("5. What changed")
    if state.get("changes", (None,))[0] != who_is_who:
        drop("changes")
    if st.button("Find what changed", type="primary"):
        forget_terms()
        try:
            with st.spinner("Comparing with the saved deal..."):
                found = find_changes(deal.terms, extract_terms(relabel(transcript, who_is_who)))
                state["changes"] = (who_is_who, *found)
        except FAILURES as e:
            st.error(str(e))
    if "changes" not in state:
        return
    _, changes, merged = state["changes"]
    if not changes:
        st.success("Nothing changed. The saved deal still stands.")
        return
    for change in changes:
        with st.container(border=True):
            doer = lambda term: f" ({names[term.who]})" if term.who in names else ""  # noqa: E731
            if change.old:
                st.text(f"Before: {change.old.meaning}{doer(change.old)}")
            show_term(f"{'Now' if change.old else 'New'}, {change.kind}{doer(change.new)}", change.new)
    st.caption("The saved deal stays as it is until both people say yes.")

    st.subheader("6. Hear it and confirm")
    confirm(
        people,
        changes,
        lambda person: build_change_summary(changes, people, person, transcript.language_code),
        lambda: save_change(deal, merged),
    )


st.set_page_config(page_title="Pakka Baat", page_icon="🤝")
st.title("🤝 Pakka Baat")
st.caption("Record a spoken deal so both people remember it the same way.")
if st.radio("What do you want to do?", [NEW, CHANGE], horizontal=True, key="mode", on_change=start_over) == NEW:
    new_deal()
else:
    change_deal()

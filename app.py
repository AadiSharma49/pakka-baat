"""Pakka Baat. Ask consent, record, show the transcript and the terms of the deal."""

import hashlib
from pathlib import Path

import streamlit as st
from dotenv import load_dotenv

from pakkabaat.stt import TranscriptionError, transcribe
from pakkabaat.summary import (
    AGREED,
    ASK,
    DISPUTED,
    INCOMPLETE,
    MISSING,
    PHRASES,
    Person,
    SummaryError,
    build_summary,
    join_audio,
    outcome,
)
from pakkabaat.terms import BOTH, ExtractionError, extract_terms

load_dotenv(Path(__file__).with_name(".env"))

LANGUAGES = {"हिन्दी (Hindi)": "hi-IN", "தமிழ் (Tamil)": "ta-IN", "Auto-detect": "unknown"}
LISTENING = {code: label for label, code in LANGUAGES.items() if code in PHRASES}


def forget() -> None:
    """Drop everything derived from a recording."""
    st.session_state.pop("result", None)
    forget_terms()


def forget_terms() -> None:
    """New terms make every earlier summary and answer worthless."""
    st.session_state.pop("terms", None)
    st.session_state.pop("summaries", None)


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


st.set_page_config(page_title="Pakka Baat", page_icon="🤝")
st.title("🤝 Pakka Baat")
st.caption("Record a spoken deal so both people remember it the same way.")

st.subheader("1. Consent")
st.markdown(
    """
**Both people must agree before anything is recorded.**
Your voices will be sent to Sarvam AI to be turned into text, and the summary is read aloud by Sarvam AI.

**दोनों की सहमति के बिना रिकॉर्डिंग नहीं होगी।** आपकी आवाज़ लिखित रूप में बदलने के लिए Sarvam AI को भेजी जाएगी।

**இருவரும் ஒப்புக்கொண்டால்தான் பதிவு செய்யப்படும்.** உங்கள் குரல் எழுத்தாக மாற்றப்பட Sarvam AI-க்கு அனுப்பப்படும்.
"""
)
first = st.checkbox("Person 1: I agree · मैं सहमत हूँ · நான் ஒப்புக்கொள்கிறேன்", key="consent_1")
second = st.checkbox("Person 2: I agree · मैं सहमत हूँ · நான் ஒப்புக்கொள்கிறேன்", key="consent_2")

if not (first and second):
    forget()  # withdrawing consent discards the transcript and terms
    st.info("Recording is off until both people agree.")
    st.stop()

st.subheader("2. Record the deal")
language = LANGUAGES[st.radio("Language being spoken", list(LANGUAGES), horizontal=True)]
recording = st.audio_input("Press the microphone, talk about the deal, then press stop")

if recording is None:
    forget()
    st.stop()

audio = recording.getvalue()
recording_id = (hashlib.sha256(audio).hexdigest(), language)

# Never show a transcript or terms that belong to an earlier recording.
if st.session_state.get("result", (None, None))[0] != recording_id:
    forget()

if st.button("Write it down", type="primary"):
    forget()
    try:
        with st.spinner("Listening to the recording..."):
            st.session_state["result"] = (recording_id, transcribe(audio, language))
    except TranscriptionError as e:
        st.error(str(e))

if "result" in st.session_state:
    transcript = st.session_state["result"][1]
    st.subheader("3. What was said")
    st.caption(f"Language: {transcript.language_code or 'not detected'}")
    if transcript.turns:
        for turn in transcript.turns:
            st.text(f"Speaker {turn.speaker}: {turn.text}")
    else:
        st.text(transcript.text)

    st.subheader("4. The deal")
    if st.button("Find the terms", type="primary"):
        forget_terms()
        try:
            with st.spinner("Reading the deal..."):
                st.session_state["terms"] = extract_terms(transcript)
        except (ExtractionError, TranscriptionError) as e:
            st.error(str(e))

    if "terms" in st.session_state:
        terms = st.session_state["terms"]
        show_term("Price", terms.price)
        show_term("Date", terms.date)
        show_term("Work", terms.work)
        for condition in terms.conditions:
            doer = {"": "", BOTH: " (both)"}.get(condition.who, f" (Speaker {condition.who})")
            show_term(f"Condition{doer}", condition)
        if not terms.conditions:
            st.info("No other conditions were said.")

        speakers = sorted({turn.speaker for turn in transcript.turns})
        st.subheader("5. Hear it and confirm")
        if len(speakers) != 2:
            st.error("Two different voices were not heard, so both people cannot confirm. Please record again.")
            st.stop()

        people = []
        for i, (column, speaker) in enumerate(zip(st.columns(2), speakers), 1):
            with column:
                sample = next(turn.text for turn in transcript.turns if turn.speaker == speaker)
                st.markdown(f"**Person {i}** (Speaker {speaker})")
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
                people.append(Person(speaker, name, listen))
        people = tuple(people)

        # A summary made for other names or languages must not be confirmed.
        if st.session_state.get("summaries", (None,))[0] != people:
            st.session_state.pop("summaries", None)

        if st.button("Read it to both people", type="primary"):
            st.session_state.pop("summaries", None)
            try:
                with st.spinner("Preparing the voices..."):
                    made = {p.speaker: build_summary(terms, people, p, transcript.language_code) for p in people}
                # A new number gives the answer buttons new keys, so old answers cannot carry over.
                st.session_state["round"] = st.session_state.get("round", 0) + 1
                st.session_state["summaries"] = (people, made)
            except (SummaryError, TranscriptionError) as e:
                st.error(str(e))

        if "summaries" in st.session_state:
            summaries = st.session_state["summaries"][1]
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
                            choice = st.radio(
                                phrases["question"],
                                [True, False],
                                index=None,
                                format_func=lambda yes, words=phrases: words["yes" if yes else "no"],
                                key=f"answer_{st.session_state['round']}_{person.speaker}_{item.key}",
                                label_visibility="collapsed",
                            )
                            answers[person.speaker, item.key] = choice

            result = outcome(summaries, answers)
            missing = [i.key for i in summaries[people[0].speaker] if i.status == MISSING]
            if result == AGREED:
                st.success("🤝 Pakka! Both people said yes to every term that was read out.")
                if missing:
                    st.warning(f"Still never discussed: {', '.join(missing)}.")
            elif result == DISPUTED:
                st.error("Not agreed. Someone said no. Talk about that term and record again.")
            elif result == INCOMPLETE:
                st.warning("Not final yet. Some terms were not clear. Talk about them and record again.")
            else:
                st.info("Waiting for both people to answer every term.")

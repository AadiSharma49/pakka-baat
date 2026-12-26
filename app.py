"""Pakka Baat. Ask consent, record, show the transcript and the terms of the deal."""

import hashlib
from pathlib import Path

import streamlit as st
from dotenv import load_dotenv

from pakkabaat.stt import TranscriptionError, transcribe
from pakkabaat.terms import ExtractionError, extract_terms

load_dotenv(Path(__file__).with_name(".env"))

LANGUAGES = {"हिन्दी (Hindi)": "hi-IN", "தமிழ் (Tamil)": "ta-IN", "Auto-detect": "unknown"}


def forget() -> None:
    """Drop everything derived from a recording."""
    st.session_state.pop("result", None)
    st.session_state.pop("terms", None)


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
Your voices will be sent to Sarvam AI to be turned into text.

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
        st.session_state.pop("terms", None)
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
            show_term("Condition", condition)
        if not terms.conditions:
            st.info("No other conditions were said.")

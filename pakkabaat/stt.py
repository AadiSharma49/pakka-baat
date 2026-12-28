"""Step 1: audio -> transcript, using Sarvam's Batch speech-to-text API.

Batch rather than REST because REST stops at 30 seconds and cannot tell
speakers apart. A deal is usually longer and always has two people.
"""

import io
import json
import os
import tempfile
from dataclasses import dataclass
from pathlib import Path

from sarvamai import SarvamAI
from sarvamai.core.api_error import ApiError

MODEL = "saaras:v4"
TIMEOUT_SECONDS = 300
# Status checks are limited to 20 a minute on the starter plan, so poll_interval stays above 3.


class TranscriptionError(Exception):
    """A failure with a message that is safe to show to the user."""


@dataclass(frozen=True)
class Turn:
    speaker: str  # opaque label from diarization; says nothing about who they are
    text: str
    start: float
    end: float


@dataclass(frozen=True)
class Transcript:
    text: str
    language_code: str | None
    turns: tuple[Turn, ...]


def make_client() -> SarvamAI:
    key = os.environ.get("SARVAM_API_KEY", "").strip()
    if not key:
        raise TranscriptionError("SARVAM_API_KEY is missing. Add it to the .env file.")
    return SarvamAI(api_subscription_key=key)


def parse_output(data: dict) -> Transcript:
    entries = (data.get("diarized_transcript") or {}).get("entries") or []
    turns = tuple(
        Turn(
            speaker=str(e["speaker_id"]),
            text=e["transcript"].strip(),
            start=float(e["start_time_seconds"]),
            end=float(e["end_time_seconds"]),
        )
        for e in entries
        if e.get("transcript", "").strip()
    )
    text = (data.get("transcript") or "").strip()
    if not text:
        raise TranscriptionError("No speech was heard in the recording. Please record again.")
    return Transcript(text=text, language_code=data.get("language_code"), turns=turns)


def _api_error_message(error: ApiError) -> str:
    known = {
        402: "The Sarvam account is out of credits.",
        403: "Sarvam rejected the API key. Check SARVAM_API_KEY in .env.",
        429: "Sarvam's rate limit was hit. Wait a minute and try again.",
    }
    return known.get(error.status_code, f"Sarvam error {error.status_code}: {error.body}")


def transcribe(
    audio: bytes,
    language_code: str,
    *,
    suffix: str = ".wav",
    num_speakers: int = 2,
    client: SarvamAI | None = None,
) -> Transcript:
    """language_code is e.g. "hi-IN", "ta-IN", or "unknown" to auto-detect."""
    if not audio:
        raise TranscriptionError("The recording is empty. Please record again.")
    client = client or make_client()

    # The temp directory removes our local copy of the voices when we are done.
    with tempfile.TemporaryDirectory() as tmp:
        audio_path = Path(tmp) / f"deal{suffix}"
        audio_path.write_bytes(audio)
        out_dir = Path(tmp) / "out"
        try:
            job = client.speech_to_text_job.create_job(
                model=MODEL,
                mode="transcribe",  # keeps the original language, writes numbers as digits
                language_code=language_code,
                with_diarization=True,
                num_speakers=num_speakers,
            )
            job.upload_files(file_paths=[str(audio_path)])
            job.start()
            job.wait_until_complete(poll_interval=4, timeout=TIMEOUT_SECONDS)

            results = job.get_file_results()
            if not results["successful"]:
                reasons = "; ".join(f["error_message"] or "unknown" for f in results["failed"])
                raise TranscriptionError(f"Transcription failed: {reasons or 'no result returned'}")

            job.download_outputs(output_dir=str(out_dir))
            output = next(out_dir.glob("*.json"))
            return parse_output(json.loads(output.read_text(encoding="utf-8")))
        except ApiError as e:
            raise TranscriptionError(_api_error_message(e)) from e
        except TimeoutError as e:
            raise TranscriptionError("Transcription took too long. Please try again.") from e


def transcribe_answer(
    audio: bytes, speaker: str, language_code: str | None, *, client: SarvamAI | None = None
) -> Transcript:
    """A short answer from one known person. Uses the REST API: instant, but at most 30 seconds."""
    if not audio:
        raise TranscriptionError("The recording is empty. Please record again.")
    client = client or make_client()
    try:
        response = client.speech_to_text.transcribe(
            file=("answer.wav", io.BytesIO(audio), "audio/wav"),
            model=MODEL,
            mode="transcribe",
            language_code=language_code or "unknown",
        )
    except ApiError as e:
        if e.status_code == 400 and "30 seconds" in str(e.body):
            raise TranscriptionError("Please keep the answer under 30 seconds.") from e
        raise TranscriptionError(_api_error_message(e)) from e
    text = (response.transcript or "").strip()
    if not text:
        raise TranscriptionError("No speech was heard in the recording. Please record again.")
    return Transcript(text, response.language_code, (Turn(speaker, text, 0.0, 0.0),))

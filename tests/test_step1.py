"""Step 1 tests. No network: the Sarvam client is faked."""

import json
from pathlib import Path

import pytest
from sarvamai.core.api_error import ApiError
from streamlit.testing.v1 import AppTest

from pakkabaat.stt import TranscriptionError, Turn, transcribe

APP = str(Path(__file__).parent.parent / "app.py")

OUTPUT = {
    "transcript": "कितना लोगे? पाँच हज़ार।",
    "language_code": "hi-IN",
    "diarized_transcript": {
        "entries": [
            {"transcript": "कितना लोगे?", "start_time_seconds": 0.0, "end_time_seconds": 1.0, "speaker_id": "0"},
            {"transcript": "पाँच हज़ार।", "start_time_seconds": 1.2, "end_time_seconds": 2.0, "speaker_id": "1"},
        ]
    },
}


class FakeJob:
    def __init__(self, output, failure=None):
        self.output, self.failure = output, failure
        self.uploaded = None

    def upload_files(self, file_paths):
        self.uploaded = Path(file_paths[0])
        self.uploaded_bytes = self.uploaded.read_bytes()

    def start(self):
        pass

    def wait_until_complete(self, poll_interval, timeout):
        pass

    def get_file_results(self):
        if self.failure:
            return {"successful": [], "failed": [{"error_message": self.failure}]}
        return {"successful": [{}], "failed": []}

    def download_outputs(self, output_dir):
        Path(output_dir).mkdir()
        (Path(output_dir) / "deal.wav.json").write_text(json.dumps(self.output), encoding="utf-8")


class FakeClient:
    def __init__(self, job=None, error=None):
        self.job, self.error = job, error
        self.speech_to_text_job = self

    def create_job(self, **params):
        if self.error:
            raise self.error
        self.params = params
        return self.job


def test_transcript_with_speakers():
    client = FakeClient(FakeJob(OUTPUT))
    result = transcribe(b"RIFF", "hi-IN", client=client)

    assert result.text == OUTPUT["transcript"]
    assert result.language_code == "hi-IN"
    assert result.turns == (Turn("0", "कितना लोगे?", 0.0, 1.0), Turn("1", "पाँच हज़ार।", 1.2, 2.0))
    assert client.params["model"] == "saaras:v4"
    assert client.params["with_diarization"] is True
    assert client.params["num_speakers"] == 2
    assert client.job.uploaded_bytes == b"RIFF"
    assert not client.job.uploaded.exists(), "local copy of the audio must be deleted"


def test_silence_is_an_error_not_an_empty_deal():
    with pytest.raises(TranscriptionError, match="No speech"):
        transcribe(b"RIFF", "ta-IN", client=FakeClient(FakeJob({"transcript": "  "})))


def test_failed_file_reports_reason():
    with pytest.raises(TranscriptionError, match="bad codec"):
        transcribe(b"RIFF", "hi-IN", client=FakeClient(FakeJob(OUTPUT, failure="bad codec")))


def test_bad_key_is_explained():
    client = FakeClient(error=ApiError(status_code=403, body={}))
    with pytest.raises(TranscriptionError, match="API key"):
        transcribe(b"RIFF", "hi-IN", client=client)


def test_missing_key_is_explained(monkeypatch):
    monkeypatch.delenv("SARVAM_API_KEY", raising=False)
    with pytest.raises(TranscriptionError, match="SARVAM_API_KEY"):
        transcribe(b"RIFF", "hi-IN")


@pytest.mark.parametrize("agreed", [[], ["consent_1"], ["consent_2"]])
def test_no_recorder_without_both_consents(agreed):
    app = AppTest.from_file(APP).run()
    for key in agreed:
        app.checkbox(key=key).check()
    app.run()
    assert not app.exception
    assert len(app.get("audio_input")) == 0


def test_recorder_appears_after_both_consent():
    app = AppTest.from_file(APP).run()
    app.checkbox(key="consent_1").check()
    app.checkbox(key="consent_2").check()
    app.run()
    assert not app.exception
    assert len(app.get("audio_input")) == 1

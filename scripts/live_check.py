"""Real API check for step 1. Uses a small amount of Sarvam credit.

Makes a two-voice Hindi and Tamil conversation with text to speech, sends it
through transcribe(), and prints what comes back. Synthetic voices are clean,
so this proves the pipeline works, not how well it hears a noisy room.

Run:  .venv\\Scripts\\python -m scripts.live_check
"""

import base64
import io
import sys
import wave
from pathlib import Path

from dotenv import load_dotenv

from pakkabaat.stt import make_client, transcribe

CASES = {
    "hi-IN": (
        ("shubh_hi_customer", "ritu_hi_customer"),
        [
            "भैया, दो कमरों की पुताई का कितना लोगे?",
            "आठ हज़ार रुपये लगेंगे।",
            "ठीक है, सोमवार से शुरू कर दो।",
            "पेंट आप लाओगे, मज़दूरी मेरी।",
        ],
    ),
    "ta-IN": (
        ("vijay_ta_narration", "gokul_ta_narration"),
        [
            "அண்ணா, இரண்டு அறைக்கு பெயிண்ட் அடிக்க எவ்வளவு ஆகும்?",
            "எட்டாயிரம் ரூபாய் ஆகும்.",
            "சரி, திங்கட்கிழமை ஆரம்பிங்க.",
            "பெயிண்ட் நீங்க வாங்கணும், கூலி மட்டும் என்னுடையது.",
        ],
    ),
}


def conversation(client, language: str, speakers, lines) -> bytes:
    frames, params = [], None
    for i, line in enumerate(lines):
        response = client.text_to_speech.convert(
            text=line,
            language_code=language,
            model="bulbul:v4-flash",
            speaker=speakers[i % 2],
            speech_sample_rate=16000,
        )
        with wave.open(io.BytesIO(base64.b64decode(response.audios[0]))) as clip:
            params = clip.getparams()
            pause = b"\0" * (params.framerate // 2 * params.sampwidth * params.nchannels)
            frames += [clip.readframes(clip.getnframes()), pause]
    out = io.BytesIO()
    with wave.open(out, "wb") as joined:
        joined.setparams(params)
        joined.writeframes(b"".join(frames))
    return out.getvalue()


def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8")
    load_dotenv(Path(__file__).parent.parent / ".env")
    client = make_client()
    for language, (speakers, lines) in CASES.items():
        result = transcribe(conversation(client, language, speakers, lines), language, client=client)
        print(f"\n=== {language} (detected: {result.language_code})")
        print("SAID:")
        for i, line in enumerate(lines):
            print(f"  {i % 2}: {line}")
        print("HEARD:")
        for turn in result.turns:
            print(f"  {turn.speaker}: {turn.text}")


if __name__ == "__main__":
    main()

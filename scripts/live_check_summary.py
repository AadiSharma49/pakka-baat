"""Real API check for steps 1 to 3: audio -> transcript -> terms -> spoken summary.

Each spoken line is transcribed again, to check that the voice says what is on screen.

Run:  .venv\\Scripts\\python -m scripts.live_check_summary
"""

import io
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from dotenv import load_dotenv

from pakkabaat.stt import MODEL, make_client, transcribe
from pakkabaat.summary import Person, build_summary
from pakkabaat.terms import extract_terms
from scripts.live_check import CASES, conversation


def hear(audio: bytes, language: str, client) -> str:
    response = client.speech_to_text.transcribe(
        file=("line.wav", io.BytesIO(audio), "audio/wav"), model=MODEL, mode="transcribe", language_code=language
    )
    return response.transcript


def report(language: str, client) -> str:
    speakers, lines = CASES[language]
    transcript = transcribe(conversation(client, language, speakers, lines), language, client=client)
    terms = extract_terms(transcript, client=client)
    people = (Person("0", "", "hi-IN"), Person("1", "", "ta-IN"))
    out = [f"\n##### Deal spoken in {language}"]
    out += [f"  | {t.speaker}: {t.text}" for t in transcript.turns]
    for person in people:
        out.append(f"  --- read to speaker {person.speaker} in {person.language}")
        for item in build_summary(terms, people, person, transcript.language_code, client=client):
            out.append(f"  [{item.status}] {item.text}")
            out.append(f"      voice: {hear(item.audio, person.language, client)}")
    return "\n".join(out)


def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8")
    load_dotenv(Path(__file__).parent.parent / ".env")
    client = make_client()
    with ThreadPoolExecutor(2) as pool:
        for text in pool.map(lambda language: report(language, client), CASES):
            print(text)


if __name__ == "__main__":
    main()

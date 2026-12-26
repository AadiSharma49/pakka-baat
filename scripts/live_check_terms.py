"""Real API check for step 2: hand-written conversations -> terms from Sarvam 105B.

Run:  .venv\\Scripts\\python -m scripts.live_check_terms
"""

import sys
from pathlib import Path

from dotenv import load_dotenv

from pakkabaat.stt import Transcript, Turn, make_client
from pakkabaat.terms import extract_terms

CASES = {
    "Hindi, complete deal": [
        "भैया, 2 कमरों की पुताई का कितना लोगे?",
        "8000 रुपये लगेंगे।",
        "ठीक है, सोमवार से शुरू कर दो।",
        "पेंट आप लाओगे, मजदूरी मेरी।",
    ],
    "Tamil, complete deal": [
        "அண்ணா, இரண்டு அறைக்கு பெயிண்ட் அடிக்க எவ்வளவு ஆகும்?",
        "8000 ரூபாய் ஆகும்.",
        "சரி, திங்கட்கிழமை ஆரம்பிங்க.",
        "பெயிண்ட் நீங்க வாங்கணும், கூலி மட்டும் என்னுடையது.",
    ],
    "Price and date never said": [
        "भैया, रसोई की पुताई करनी है।",
        "हाँ, कर दूँगा।",
    ],
    "Haggling, price changes": [
        "गेट पेंट करने का कितना?",
        "3000 लूँगा।",
        "2500 में करो।",
        "चलो ठीक है, 2700 पक्का।",
        "ठीक है, 2700।",
    ],
    "Price not accepted": [
        "दीवार पुताई का 5000 लगेगा।",
        "ये तो बहुत ज़्यादा है, सोचकर बताता हूँ।",
    ],
    "Garbled condition": [
        "पूरे घर की पुताई 20000 में, अगले हफ्ते से।",
        "ठीक है।",
        "पेंट अप लाओगे।",
    ],
}


def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8")
    load_dotenv(Path(__file__).parent.parent / ".env")
    client = make_client()
    for name, lines in CASES.items():
        turns = tuple(Turn(str(i % 2), line, i, i + 1) for i, line in enumerate(lines))
        terms = extract_terms(Transcript(" ".join(lines), None, turns), client=client)
        print(f"\n=== {name}")
        for i, line in enumerate(lines):
            print(f"  | {i % 2}: {line}")
        named = [("price", terms.price), ("date", terms.date), ("work", terms.work)]
        for label, t in named + [("condition", c) for c in terms.conditions]:
            if t is None:
                print(f"  {label}: NOT SAID")
                continue
            print(f"  {label}: {t.meaning or '(see quotes)'}  <- {list(t.quotes)}")
            if t.unclear:
                print(f"      unclear: {t.unclear}")


if __name__ == "__main__":
    main()

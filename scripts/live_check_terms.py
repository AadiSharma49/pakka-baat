"""Real API check for step 2: hand-written conversations -> terms from Sarvam 105B.

Run:  .venv\\Scripts\\python -m scripts.live_check_terms [rounds]
"""

import sys
from concurrent.futures import ThreadPoolExecutor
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
    "Hindi, advance and ladder": [
        "मैं 2000 रुपये एडवांस दूँगा, बाकी काम के बाद।",
        "ठीक है, सीढ़ी मैं लाऊँगा, कमरा आप खाली कर देना।",
        "हाँ, कर दूँगा।",
    ],
    "Tamil, advance and ladder": [
        "நான் 2000 ரூபாய் அட்வான்ஸ் தரேன்.",
        "சரி, ஏணி நான் கொண்டு வரேன், ரூம் நீங்க காலி பண்ணுங்க.",
        "சரி, பண்றேன்.",
    ],
    "Garbled condition": [
        "पूरे घर की पुताई 20000 में, अगले हफ्ते से।",
        "ठीक है।",
        "पेंट अप लाओगे।",
    ],
}


def report(name: str, lines: list[str], client) -> str:
    turns = tuple(Turn(str(i % 2), line, i, i + 1) for i, line in enumerate(lines))
    terms = extract_terms(Transcript(" ".join(lines), None, turns), client=client)
    out = [f"\n=== {name}", *(f"  | {i % 2}: {line}" for i, line in enumerate(lines))]
    named = [("price", terms.price), ("date", terms.date), ("work", terms.work)]
    for label, t in named + [("condition", c) for c in terms.conditions]:
        if t is None:
            out.append(f"  {label}: NOT SAID")
            continue
        who = f"[{t.who or '?'}] " if label == "condition" else ""
        out.append(f"  {label}: {who}{t.meaning or '(see quotes)'}  <- {list(t.quotes)}")
        if t.unclear:
            out.append(f"      unclear: {t.unclear}")
    return "\n".join(out)


def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8")
    load_dotenv(Path(__file__).parent.parent / ".env")
    client = make_client()
    rounds = int(sys.argv[1]) if len(sys.argv) > 1 else 1
    jobs = [case for case in CASES.items() for _ in range(rounds)]
    with ThreadPoolExecutor(2) as pool:
        for text in pool.map(lambda case: report(*case, client), jobs):
            print(text)


if __name__ == "__main__":
    main()

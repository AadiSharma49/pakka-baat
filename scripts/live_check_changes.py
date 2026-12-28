"""Real API check for steps 4 and 5: later conversations -> changes, spoken answers -> terms.

Prints PASS or FAIL for each case. Stays under 60 model calls, the starter plan's limit per minute.

Run:  .venv\\Scripts\\python -m scripts.live_check_changes
"""

import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from dotenv import load_dotenv

from pakkabaat.changes import find_changes
from pakkabaat.stt import Transcript, Turn, make_client
from pakkabaat.terms import Term, Terms, extract_answer, extract_terms

DEAL = Terms(
    price=Term("8000 for painting 2 rooms.", ("8000 रुपये लगेंगे",)),
    date=Term("Start on Monday.", ("सोमवार से शुरू कर दो",)),
    work=Term("Painting 2 rooms.", ("2 कमरों की पुताई",)),
    conditions=(
        Term("Buy the paint.", ("पेंट आप खरीदोगे",), who="0", said_by="1"),
        Term("Bring the ladder.", ("सीढ़ी मैं लाऊँगा",), who="1", said_by="1"),
    ),
)

# name: (lines, kinds that must be reported as changed)
CHANGES = {
    "nothing changed, other words": (["तो सोमवार को आ रहे हो ना?", "हाँ, सोमवार को आऊँगा, 8000 में दोनों कमरे।"], set()),
    "price": (["भैया, 8000 में नहीं हो पाएगा, 9000 लगेंगे।", "ठीक है, 9000 दे दूँगा।"], {"price"}),
    "day": (["सोमवार को नहीं आ पाऊँगा, बुधवार से शुरू करूँगा।", "ठीक है, बुधवार से।"], {"date"}),
    "who buys the paint": (["पेंट अब आप ही खरीद लेना।", "ठीक है, पेंट मैं खरीद लूँगा।"], {"condition"}),
    "new promise": (["मैं 2000 रुपये एडवांस कल दूँगा।", "ठीक है, 2000 एडवांस दे देना।"], {"condition"}),
    "Tamil, price": (["8000 பத்தாது, 9500 ஆகும்.", "சரி, 9500 தரேன்."], {"price"}),
}

# question, answer, text the meaning must contain (None: must stay missing)
ANSWERS = [
    ("price", "8000 रुपये।", "8000"),
    ("price", "अभी पता नहीं, बाद में बताऊँगा।", None),
    ("date", "अगले मंगलवार से।", "Tuesday"),
    ("date", "பாக்கலாம், அப்புறம் சொல்றேன்.", None),
    ("date", "வெள்ளிக்கிழமை ஆரம்பிக்கிறேன்.", "Friday"),
    ("work", "रसोई की पुताई करनी है।", "itchen"),
]


def conversation(lines) -> Transcript:
    return Transcript(" ".join(lines), None, tuple(Turn(str(i % 2), x, i, i + 1) for i, x in enumerate(lines)))


def check_change(case, client) -> str:
    name, (lines, expected) = case
    changes, _ = find_changes(DEAL, extract_terms(conversation(lines), client=client), client=client)
    found = {c.kind for c in changes}
    out = [f"{'PASS' if found == expected else 'FAIL'}  change: {name}"]
    for c in changes:
        before = f"[{c.old.who}] {c.old.meaning}" if c.old else "(new)"
        out.append(f"        {c.kind}: {before} -> [{c.new.who}] {c.new.meaning or c.new.quotes} {c.new.unclear}")
    return "\n".join(out)


def check_answer(case, client) -> str:
    field, said, expected = case
    term = extract_answer(field, Transcript(said, None, (Turn("0", said, 0, 0),)), client=client)
    ok = not (term and term.meaning) if expected is None else bool(term) and expected in term.meaning
    return f"{'PASS' if ok else 'FAIL'}  answer: {field} / {said} -> {term and (term.meaning, term.unclear)}"


def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8")
    load_dotenv(Path(__file__).parent.parent / ".env")
    client = make_client()
    with ThreadPoolExecutor(3) as pool:
        for text in pool.map(lambda c: check_change(c, client), CHANGES.items()):
            print(text)
        for text in pool.map(lambda c: check_answer(c, client), ANSWERS):
            print(text)


if __name__ == "__main__":
    main()

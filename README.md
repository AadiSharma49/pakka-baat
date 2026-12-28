# Pakka Baat (पक्की बात · பக்கா பேச்சு)

A lot of work is agreed by word of mouth: a customer and a painter settle a price
and a day, and later remember it differently. Pakka Baat records the spoken deal,
with both people's consent, and writes down what was actually said.

Built for the Sarvam Year-End Hackathon by Aaditya Sharma.

## What works today

- Both people must agree before the recorder appears.
- Records Hindi or Tamil and writes the conversation down, split by speaker.
- Pulls out price, date, work and conditions, each next to the spoken words it came from.
- A term nobody said shows as "not said".
- Reads every term aloud to each person in Hindi or Tamil, whichever they choose.
- Each person answers yes or no to each term. The deal is "pakka" only when both
  said yes to all of them.

- Asks aloud when the price, date or work was never said, and listens to the answer.
  "I don't know" leaves it empty.
- Saves the agreed deal under a code. Open it later, record the new conversation, and
  the app reads out only what changed, before and now. The old deal stands until both
  say yes, and every earlier version is kept.

| Both people confirm, each in their own language | A later change, before and now |
|---|---|
| ![Confirming a deal in Hindi and Tamil](docs/confirm.png) | ![Confirming a price change](docs/change.png) |

## How it avoids inventing terms

1. The model must quote the words behind every term, and the code checks each quote
   against the transcript.
2. Numbers in the summary must have been spoken.
3. A second model pass checks each claim against the conversation. Unconfirmed
   claims show only the spoken words.
4. Two separate passes must agree on who has to do something. If they differ, the
   app says it is not clear.
5. The translator never sees who does what, because in tests it swapped the two
   people. Fixed Hindi and Tamil sentences name the person. Numbers and weekdays
   are compared after translation.

6. When comparing with a saved deal, a different amount, day or person always counts as
   a change, even if the model calls it the same.

## Privacy

- Nothing is recorded until both people agree. Audio goes to Sarvam AI and is not saved
  by this app.
- A saved deal holds the names, the terms and the words they came from, in the `deals`
  folder (set `DEALS_DIR` to move it). There is no list of deals; you need the code.

## Sarvam APIs used

| Product | Used for |
|---|---|
| Saaras v4 (batch, with speaker diarization) | The conversation to text, split by speaker |
| Saaras v4 (REST) | Short answers to a missing-term question |
| Sarvam 105B | Finding and checking the terms, and comparing a later talk with the deal |
| Sarvam Translate v1 | Putting each term into the listener's language |
| Bulbul v4 Flash | Reading terms, changes and questions aloud |

## Known limits

- A short condition can be misread, e.g. "the labour is mine" as "pay for the labour".
  This is why both people must confirm each line.
- A rejected price is not always flagged.
- Tested on synthetic voices and written conversations, not yet on noisy real recordings.
- One language per recording, and exactly two people.
- In a very short talk the two voices can be heard as one. Price, date and work still
  go through; promises are then marked unclear.
- The Tamil sentences were checked by translating them back, not by a native speaker.
- A saved deal is a shared record, not a legal contract.

## Run

Needs Python 3.10+ and a [Sarvam API key](https://docs.sarvam.ai/api/getting-started/quickstart).

```powershell
python -m venv .venv
.venv\Scripts\pip install -r requirements.txt
copy .env.example .env      # then paste your Sarvam API key into .env
.venv\Scripts\streamlit run app.py
```

## Test

```powershell
.venv\Scripts\python -m pytest                    # offline, no credits used
.venv\Scripts\python -m scripts.live_check        # real calls: audio -> transcript
.venv\Scripts\python -m scripts.live_check_terms  # real calls: transcript -> terms
.venv\Scripts\python -m scripts.live_check_summary  # real calls: audio -> spoken summary
.venv\Scripts\python -m scripts.live_check_changes  # real calls: changes and spoken answers
```

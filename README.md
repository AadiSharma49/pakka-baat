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

## Coming next

- Read each person the terms aloud in their own language and let them confirm.
- Compare a later recording with the confirmed deal and ask both to confirm changes.
- Ask aloud about missing terms.

## How it avoids inventing terms

1. The model must quote the words behind every term, and the code checks each quote
   against the transcript.
2. Numbers in the summary must have been spoken.
3. A second model pass checks each claim against the conversation. Unconfirmed
   claims show only the spoken words.

## Sarvam APIs used

| Product | Used for |
|---|---|
| Saaras v4 (batch, with speaker diarization) | Speech to text |
| Sarvam 105B | Extracting and checking the terms |
| Bulbul v4 Flash | So far only to generate test audio |

## Known limits

- "Who does what" in a condition is sometimes wrong. The spoken words are the record.
- A rejected price is not always flagged.
- Tested on synthetic voices and written conversations, not yet on noisy real recordings.
- One language per recording.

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
```

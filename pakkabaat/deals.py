"""Saved deals. Only what both people agreed to is stored, never the audio.

A deal is opened with its code. There is no list of deals, so on a shared server
nobody can browse other people's agreements.
"""

import json
import os
import re
import secrets
from dataclasses import asdict, dataclass, replace
from datetime import datetime, timezone
from pathlib import Path

from pakkabaat.summary import Person
from pakkabaat.terms import FIELDS, Term, Terms

ALPHABET = "ABCDEFGHJKMNPQRSTUVWXYZ23456789"  # no 0/O or 1/I/L to mix up
CODE_LENGTH = 8


class DealError(Exception):
    """A failure with a message that is safe to show to the user."""


@dataclass(frozen=True)
class Version:
    agreed_at: str  # ISO time, UTC
    terms: Terms


@dataclass(frozen=True)
class Deal:
    code: str
    people: tuple[Person, ...]
    versions: tuple[Version, ...]  # oldest first; the last one counts

    @property
    def terms(self) -> Terms:
        return self.versions[-1].terms


def _folder() -> Path:
    return Path(os.environ.get("DEALS_DIR") or Path(__file__).parent.parent / "deals")


def _version(terms: Terms) -> Version:
    """Both people said yes to every line, so earlier doubts are settled."""
    settled = {name: getattr(terms, name) and replace(getattr(terms, name), unclear="") for name in FIELDS}
    terms = Terms(**settled, conditions=tuple(replace(c, unclear="") for c in terms.conditions))
    return Version(datetime.now(timezone.utc).isoformat(timespec="seconds"), terms)


def _write(deal: Deal) -> Deal:
    folder = _folder()
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / f"{deal.code}.json"
    draft = path.with_suffix(".tmp")
    draft.write_text(json.dumps(asdict(deal), ensure_ascii=False, indent=2), encoding="utf-8")
    os.replace(draft, path)  # a crash half way cannot damage the saved deal
    return deal


def save_new(people: tuple[Person, ...], terms: Terms) -> Deal:
    code = "".join(secrets.choice(ALPHABET) for _ in range(CODE_LENGTH))
    return _write(Deal(code, tuple(people), (_version(terms),)))


def save_change(deal: Deal, terms: Terms) -> Deal:
    """Adds a version. What was agreed before stays on record."""
    if load(deal.code).versions != deal.versions:
        raise DealError("This deal was changed somewhere else. Open it again.")
    return _write(Deal(deal.code, deal.people, (*deal.versions, _version(terms))))


def _term(data: dict | None) -> Term | None:
    return Term(**{**data, "quotes": tuple(data["quotes"])}) if data else None


def load(code: str) -> Deal:
    code = re.sub(r"[\s-]", "", code).upper()
    # The code becomes a file name, so nothing but the alphabet may pass.
    if not re.fullmatch(f"[{ALPHABET}]{{{CODE_LENGTH}}}", code):
        raise DealError(f"A deal code has {CODE_LENGTH} letters and numbers. Please check it.")
    try:
        data = json.loads((_folder() / f"{code}.json").read_text(encoding="utf-8"))
        versions = tuple(
            Version(
                v["agreed_at"],
                Terms(
                    **{name: _term(v["terms"][name]) for name in FIELDS},
                    conditions=tuple(_term(c) for c in v["terms"]["conditions"]),
                ),
            )
            for v in data["versions"]
        )
        return Deal(data["code"], tuple(Person(**p) for p in data["people"]), versions)
    except FileNotFoundError as e:
        raise DealError("No deal has this code.") from e
    except (KeyError, TypeError, ValueError) as e:
        raise DealError("This saved deal cannot be read.") from e

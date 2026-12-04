"""The shared competitor profile: competitors and what is known about them, kept once for every solution
(S13c, ADR-0009). Pure: no IO, no YAML (``catalog/`` reads ``competitors.yaml``).

The profile is part of the catalog (it is reviewed through git and hashed with it). A solution whose plan
needs competitor facts gets the profile's values as facts of its own, with the stable keypath
``competitor.<competitor key>.<field key>``, so a draft cites them like any other fact. The fields (their
keys, labels and the catalog context key each one feeds) are data in the file, not code.
"""

import datetime
from dataclasses import dataclass

from pydantic import BaseModel, ConfigDict

from gtm_studio.domain.solution import value_hash

KEYPATH_PREFIX = "competitor."


class _Model(BaseModel):
    """Like the catalog's models: a typo is an error, and nothing mutates."""

    model_config = ConfigDict(extra="forbid", frozen=True)


class ProfileField(_Model):
    """One thing the profile says about each competitor. Its facts are filed under ``context_key``."""

    key: str
    label: str
    context_key: str


class Competitor(_Model):
    """One competitor. ``source`` and ``date`` say where and when the entry's values were checked: both are
    required, and both travel with every fact made from the entry. A value is one text or a list of texts
    (a list becomes bullet lines inside one fact: a list item has no ID of its own, because a position is
    not stable)."""

    key: str
    name: str
    source: str
    date: datetime.date
    values: dict[str, str | list[str]] = {}


@dataclass(frozen=True)
class ProfileFact:
    """A profile value as the fact it becomes in a solution."""

    keypath: str
    label: str
    value: str
    value_hash: str
    context_key: str


class CompetitorProfile(_Model):
    fields: list[ProfileField] = []
    competitors: list[Competitor] = []

    def context_keys(self) -> frozenset[str]:
        """The catalog context keys the profile's facts are filed under."""
        return frozenset(field.context_key for field in self.fields)

    def facts(self) -> list[ProfileFact]:
        """Every non-empty value as a fact, by competitor in file order, then by field in file order. A value
        the file has no field for is skipped (the validator reports it). The text ends with the entry's
        source and date, so a changed source or date is a changed fact."""
        found: list[ProfileFact] = []
        for competitor in self.competitors:
            provenance = f"Source: {competitor.source.strip()} ({competitor.date.isoformat()})"
            for field in self.fields:
                text = _text(competitor.values.get(field.key))
                if not text:
                    continue
                value = f"{text}\n\n{provenance}"
                found.append(
                    ProfileFact(
                        keypath=f"{KEYPATH_PREFIX}{competitor.key}.{field.key}",
                        label=f"{competitor.name}: {field.label}",
                        value=value,
                        value_hash=value_hash(value),
                        context_key=field.context_key,
                    )
                )
        return found


def _text(value: str | list[str] | None) -> str:
    """A value as one block of text: a list as ``- `` lines. Blank items are dropped."""
    if value is None:
        return ""
    if isinstance(value, str):
        return value.strip()
    return "\n".join(f"- {item.strip()}" for item in value if item.strip())

"""Launch names: the naming pattern, a deterministic normalisation, and how an Aha! value is matched to a
launch (ADR-0010). Pure: no IO, and no names of launches (the pattern and the non-launch values come from
``config/launch_naming.yaml``, read by ``adapters/launches``).

Matching is warn-only and never involves a model: a value is compared after ``normalize`` and, for near
duplicates, by ``difflib.SequenceMatcher`` over the normalised forms.
"""

import re
import unicodedata
from collections.abc import Iterable
from dataclasses import dataclass
from difflib import SequenceMatcher
from typing import Literal

from gtm_studio.domain.launch import Launch, LaunchAlias

MatchKind = Literal["exact", "alias", "near", "non_launch", "none"]
WarningCode = Literal["pattern", "non_launch", "near_match"]

_SPACES = re.compile(r"\s+")
_AROUND_PUNCTUATION = re.compile(r"\s*([^\w\s])\s*")
_REPEATED_PUNCTUATION = re.compile(r"([^\w\s])\1+")


def normalize(value: str) -> str:
    """The form two names are compared in: Unicode NFKC and case-folded, runs of whitespace as one space,
    no space around a punctuation mark, and a repeated mark (``..``) as one. A space and a ``.`` stay
    different, so ``ab.12 `` equals ``AB.12`` but ``AB 12`` only resembles it."""
    text = _SPACES.sub(" ", unicodedata.normalize("NFKC", value).casefold()).strip()
    return _REPEATED_PUNCTUATION.sub(r"\1", _AROUND_PUNCTUATION.sub(r"\1", text))


@dataclass(frozen=True)
class NamingRules:
    """``config/launch_naming.yaml``. ``ValueError`` for a pattern that isn't a regular expression or a
    ratio outside 0 to 1, so a bad file stops at load."""

    pattern: str
    example: str
    non_launch_values: tuple[str, ...]
    near_match_ratio: float

    def __post_init__(self) -> None:
        try:
            re.compile(self.pattern)
        except re.error as exc:
            raise ValueError(f"pattern {self.pattern!r} is not a valid regular expression") from exc
        if not 0 <= self.near_match_ratio <= 1:
            raise ValueError("near_match_ratio must be between 0 and 1")

    def is_non_launch(self, value: str) -> bool:
        wanted = normalize(value)
        return any(normalize(other) == wanted for other in self.non_launch_values)


def conforms(name: str, rules: NamingRules) -> bool:
    """Whether the whole (trimmed) name matches the configured pattern."""
    return re.fullmatch(rules.pattern, name.strip()) is not None


@dataclass(frozen=True)
class NameMatch:
    """How a value relates to the known launches. ``launch_id`` is set for ``exact``, ``alias`` and
    ``near``; ``suggestion`` is the launch's name for ``near`` (what to ask the person to accept)."""

    kind: MatchKind
    launch_id: str | None = None
    suggestion: str | None = None


def match(
    value: str,
    launches: Iterable[Launch],
    aliases: Iterable[LaunchAlias],
    rules: NamingRules,
) -> NameMatch:
    """What ``value`` is, in this order: a ``non_launch`` value, the ``exact`` name of a launch, an
    ``alias`` a person saved, a ``near`` match (the best normalised ratio at or above
    ``rules.near_match_ratio``, against names and aliases; never for a value that follows the pattern), or
    ``none``. The caller chooses which launches to offer (an import offers the live ones). Ties go to the
    lower name, then ID, so the answer is stable."""
    if rules.is_non_launch(value):
        return NameMatch("non_launch")
    wanted = normalize(value)
    by_name = sorted(launches, key=lambda launch: (launch.name, launch.id))
    for launch in by_name:
        if normalize(launch.name) == wanted:
            return NameMatch("exact", launch.id)
    known = {launch.id for launch in by_name}
    saved = sorted(
        (alias for alias in aliases if alias.launch_id in known), key=lambda a: (a.normalized, a.id)
    )
    for alias in saved:
        if alias.normalized == wanted:
            return NameMatch("alias", alias.launch_id)
    if conforms(value, rules):
        # A well-formed name that is not a known launch is a new launch. Names that follow a pattern differ
        # in one character (`AB.12`, `AC.12`), so a ratio would call them near duplicates: it is for
        # a name that strays from the pattern (`AB 12`), which is where a typo or another style shows.
        return NameMatch("none")
    best: tuple[float, Launch] | None = None
    names = {launch.id: launch for launch in by_name}
    candidates = [(normalize(launch.name), launch) for launch in by_name]
    candidates += [(alias.normalized, names[alias.launch_id]) for alias in saved]
    for text, launch in candidates:
        ratio = SequenceMatcher(None, wanted, text).ratio()
        if ratio >= rules.near_match_ratio and (best is None or ratio > best[0]):
            best = (ratio, launch)
    if best is not None:
        return NameMatch("near", best[1].id, best[1].name)
    return NameMatch("none")


@dataclass(frozen=True)
class NameWarning:
    """Something worth a second look in a launch name. Never blocks: the launch is still made."""

    code: WarningCode
    message: str
    launch_id: str | None = None  # the launch a ``near_match`` resembles


def name_warnings(
    name: str,
    launches: Iterable[Launch],
    aliases: Iterable[LaunchAlias],
    rules: NamingRules,
    *,
    own_id: str | None = None,
) -> list[NameWarning]:
    """The warnings for ``name``: it is a value that is not a launch, it doesn't follow the pattern, or it
    is a near duplicate of another launch (``own_id`` leaves the launch itself out)."""
    if rules.is_non_launch(name):
        return [NameWarning("non_launch", "This is the name for work that is not in a launch.")]
    found: list[NameWarning] = []
    if not conforms(name, rules):
        found.append(
            NameWarning(
                "pattern", f"This name doesn't follow the launch naming pattern, for example {rules.example}."
            )
        )
    others = [launch for launch in launches if launch.id != own_id]
    near = match(name, others, [alias for alias in aliases if alias.launch_id != own_id], rules)
    if near.kind == "near":
        found.append(
            NameWarning("near_match", f"This looks like the launch {near.suggestion}.", near.launch_id)
        )
    return found

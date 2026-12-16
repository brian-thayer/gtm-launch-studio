"""The values of the seeded team launch (S46a): who plays which part, and which tier each solution gets.
Pure: no IO. ``config/demo_launch.yaml`` is where they come from."""

from collections.abc import Mapping
from dataclasses import dataclass


@dataclass(frozen=True)
class DemoStory:
    """``importer_email`` imports the export and so owns the launches it creates; ``member_emails`` are added
    to each launch's team. ``tier_ranks`` maps an Aha! Solution reference # to a tier's catalog rank (1 is the
    biggest launch), so the story needs no tier key and works on any catalog."""

    importer_email: str
    member_emails: tuple[str, ...]
    tier_ranks: Mapping[str, int]

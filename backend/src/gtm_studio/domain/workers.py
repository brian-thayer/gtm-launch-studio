"""Which model the worker is using, as the worker itself reports it (S46e). Pure: no IO.

The worker is a separate process, so the API's own settings can disagree with it: a status line built from
them could say "mock" while the worker spends money. Each worker therefore writes a heartbeat row with the
provider it was built with, and the API answers from those rows only.
"""

from collections.abc import Iterable
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Literal

# A worker writes its row this often (at most), and a row not seen for ``LIVE_SECONDS`` is not running. The
# gap is three beats, so one slow write does not make a running worker look dead.
HEARTBEAT_INTERVAL_SECONDS = 10.0
LIVE_SECONDS = 30.0
# A row nobody has touched for this long belongs to a worker that was killed: it is deleted at the next start.
PRUNE_AFTER = timedelta(days=1)

WorkerProvider = Literal["mock", "bedrock"]
LlmMode = Literal["mock", "bedrock", "none", "mixed"]


@dataclass(frozen=True)
class WorkerBeat:
    """One worker's latest report. ``model_label`` is the writer route's model with any account ID masked,
    and None for the mock (it has no model) or when the routes file has no writer route."""

    worker_id: str
    provider: WorkerProvider
    model_label: str | None
    last_seen_at: datetime


@dataclass(frozen=True)
class LlmStatus:
    """What the screens say drafting will do. ``none``: no worker is running, so queued drafts wait.
    ``mixed``: live workers disagree about the provider, so nobody can say what a draft will use."""

    mode: LlmMode
    model_label: str | None
    last_seen_at: datetime | None


def is_live(beat: WorkerBeat, now: datetime) -> bool:
    return now - beat.last_seen_at <= timedelta(seconds=LIVE_SECONDS)


def summarize_workers(beats: Iterable[WorkerBeat], now: datetime) -> LlmStatus:
    """The mode over the **live** workers. With none, ``last_seen_at`` is the newest report of any worker
    (so a screen can say when one was last seen), else None. One provider gives its newest worker's label;
    two providers are ``mixed`` with no label."""
    everyone = sorted(beats, key=lambda beat: beat.last_seen_at, reverse=True)
    live = [beat for beat in everyone if is_live(beat, now)]
    if not live:
        return LlmStatus("none", None, everyone[0].last_seen_at if everyone else None)
    if len({beat.provider for beat in live}) > 1:
        return LlmStatus("mixed", None, live[0].last_seen_at)
    return LlmStatus(live[0].provider, live[0].model_label, live[0].last_seen_at)

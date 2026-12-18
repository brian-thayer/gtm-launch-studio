"""What the workers' heartbeats add up to (S46e), and how a draft names its author. Pure: no database or
clock."""

from datetime import UTC, datetime, timedelta

import pytest

from gtm_studio.domain.llm import MOCK_MODEL, WrittenBy, public_model_label, written_by
from gtm_studio.domain.workers import (
    LIVE_SECONDS,
    LlmStatus,
    WorkerBeat,
    WorkerProvider,
    is_live,
    summarize_workers,
)

NOW = datetime(2026, 12, 18, 12, 0, 0, tzinfo=UTC)


def _beat(
    provider: WorkerProvider = "mock",
    *,
    seconds_ago: float = 1,
    label: str | None = None,
    worker_id: str = "w1",
) -> WorkerBeat:
    return WorkerBeat(worker_id, provider, label, NOW - timedelta(seconds=seconds_ago))


def test_with_no_worker_at_all_nobody_is_running_and_nothing_was_ever_seen() -> None:
    assert summarize_workers([], NOW) == LlmStatus("none", None, None)


def test_one_live_mock_worker_is_mock_with_no_model() -> None:
    status = summarize_workers([_beat("mock", seconds_ago=3)], NOW)

    assert status == LlmStatus("mock", None, NOW - timedelta(seconds=3))


def test_one_live_real_worker_is_bedrock_and_names_its_model() -> None:
    status = summarize_workers([_beat("bedrock", label="anthropic.claude-opus-5-5")], NOW)

    assert (status.mode, status.model_label) == ("bedrock", "anthropic.claude-opus-5-5")


def test_a_row_not_seen_for_thirty_seconds_is_not_running() -> None:
    assert is_live(_beat(seconds_ago=LIVE_SECONDS), NOW)  # exactly the limit still counts
    assert not is_live(_beat(seconds_ago=LIVE_SECONDS + 0.5), NOW)

    status = summarize_workers([_beat("bedrock", seconds_ago=31, label="m")], NOW)

    assert status.mode == "none"
    assert status.model_label is None  # a dead worker's model is not what a draft would use
    assert status.last_seen_at == NOW - timedelta(seconds=31)  # but the screen can say when one was last seen


def test_a_dead_real_worker_does_not_make_a_live_mock_worker_mixed() -> None:
    status = summarize_workers([_beat("bedrock", seconds_ago=600, worker_id="old"), _beat("mock")], NOW)

    assert status.mode == "mock"


def test_live_workers_that_disagree_are_mixed_and_name_no_model() -> None:
    status = summarize_workers(
        [_beat("mock", worker_id="a"), _beat("bedrock", label="m", seconds_ago=5, worker_id="b")], NOW
    )

    assert (status.mode, status.model_label) == ("mixed", None)
    assert status.last_seen_at == NOW - timedelta(seconds=1)


def test_live_workers_that_agree_use_the_newest_ones_model() -> None:
    status = summarize_workers(
        [
            _beat("bedrock", label="older", seconds_ago=20, worker_id="a"),
            _beat("bedrock", label="newer", seconds_ago=2, worker_id="b"),
        ],
        NOW,
    )

    assert (status.mode, status.model_label) == ("bedrock", "newer")


# -------------------------------------------------------------------------- who wrote a draft
def test_the_mock_model_is_a_mock_draft_and_any_other_model_is_named() -> None:
    assert written_by(MOCK_MODEL) == WrittenBy("mock", "mock")
    assert written_by("anthropic.claude-sonnet-5-5") == WrittenBy("model", "anthropic.claude-sonnet-5-5")


def test_with_no_logged_call_nobody_can_say_who_wrote_a_draft() -> None:
    assert written_by(None) is None
    assert written_by("") is None


def test_an_account_id_in_a_model_arn_is_masked_wherever_the_model_is_shown() -> None:
    arn = "arn:aws:bedrock:us-east-1:123456789012:application-inference-profile/abc123"

    assert (
        public_model_label(arn)
        == "arn:aws:bedrock:us-east-1:************:application-inference-profile/abc123"
    )
    assert "123456789012" not in written_by(arn).label  # type: ignore[union-attr]
    assert public_model_label(None) is None
    assert public_model_label("anthropic.claude-opus-5-5") == "anthropic.claude-opus-5-5"


@pytest.mark.parametrize("provider", ["mock", "bedrock"])
def test_a_model_label_may_be_missing_for_either_provider(provider: WorkerProvider) -> None:
    assert summarize_workers([_beat(provider)], NOW).model_label is None

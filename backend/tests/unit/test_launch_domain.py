"""``domain/launch.py`` and ``domain/launch_naming.py``: who may reach a launch, and how names compare. The
rules are built in the test (the real values live in ``config/launch_naming.yaml``)."""

from datetime import UTC, datetime

import pytest

from gtm_studio.domain.identity import Actor
from gtm_studio.domain.launch import (
    Launch,
    LaunchAlias,
    LaunchMember,
    MemberRole,
    can_access,
    can_manage,
)
from gtm_studio.domain.launch_naming import (
    NamingRules,
    conforms,
    match,
    name_warnings,
    normalize,
)

NOW = datetime(2026, 12, 11, 9, 0, tzinfo=UTC)
RULES = NamingRules(
    pattern=r"^R[1-9]\.\d{4}$",
    example="R1.2027",
    non_launch_values=("Parking lot",),
    near_match_ratio=0.85,
)


def _actor(user_id: str, *roles: str) -> Actor:
    return Actor(id=user_id, email=f"{user_id}@example.test", display_name=user_id, roles=frozenset(roles))


def _launch(launch_id: str, name: str) -> Launch:
    return Launch(
        id=launch_id,
        name=name,
        description=None,
        target_date=None,
        created_by_user_id="u",
        created_at=NOW,
        updated_at=NOW,
    )


def _alias(alias_id: str, launch_id: str, value: str) -> LaunchAlias:
    return LaunchAlias(alias_id, launch_id, value, normalize(value), "u", NOW)


def _member(user_id: str, role: MemberRole) -> LaunchMember:
    return LaunchMember("l1", user_id, role, None, NOW)


# ------------------------------------------------------------------ access
MEMBERS = [_member("owner", "owner"), _member("worker", "member")]


@pytest.mark.parametrize(
    ("actor", "can_see", "can_change"),
    [
        (_actor("owner", "pmm"), True, True),
        (_actor("worker", "pmm"), True, False),
        (_actor("worker", "viewer"), True, False),
        (_actor("stranger", "pmm"), False, False),
        (_actor("stranger", "admin"), True, True),  # an admin is always allowed
        (_actor("owner", "viewer"), True, True),  # the role only limits what the person may do in the app
    ],
)
def test_access_and_management(actor: Actor, can_see: bool, can_change: bool) -> None:
    assert can_access(actor, MEMBERS) is can_see
    assert can_manage(actor, MEMBERS) is can_change


def test_a_launch_with_no_members_is_reachable_only_by_an_admin() -> None:
    assert can_access(_actor("someone", "pmm"), []) is False
    assert can_access(_actor("someone", "admin"), []) is True


# ------------------------------------------------------------------ normalising
@pytest.mark.parametrize(
    ("raw", "normalised"),
    [
        ("R1.2027", "r1.2027"),
        ("  r1.2027 ", "r1.2027"),
        ("R1.2027\t\n", "r1.2027"),
        ("R1 . 2027", "r1.2027"),  # no space around a punctuation mark
        ("R1..2027", "r1.2027"),  # a repeated mark is one
        ("Parking   Lot", "parking lot"),
        ("\uff32\uff11.\uff12\uff10\uff12\uff17", "r1.2027"),  # full-width characters fold to plain ones
        ("R1 2027", "r1 2027"),  # a space is not a dot
    ],
)
def test_normalize(raw: str, normalised: str) -> None:
    assert normalize(raw) == normalised


# ------------------------------------------------------------------ the pattern
@pytest.mark.parametrize(
    ("name", "ok"),
    [
        ("R1.2027", True),
        (" R2.2026 ", True),
        ("WF-R-5 2027 R!", False),
        ("2026.3", False),
        ("R0.2027", False),
    ],
)
def test_conforms(name: str, ok: bool) -> None:
    assert conforms(name, RULES) is ok


def test_a_bad_pattern_or_ratio_is_refused() -> None:
    with pytest.raises(ValueError, match="regular expression"):
        NamingRules("[", "x", (), 0.85)
    with pytest.raises(ValueError, match="between 0 and 1"):
        NamingRules(".", "x", (), 1.5)


# ------------------------------------------------------------------ matching
LAUNCHES = [_launch("l1", "R1.2027"), _launch("l2", "R2.2027")]
ALIASES = [_alias("a1", "l2", "WF-R-5 2027 R!")]


def test_a_value_matches_a_launch_exactly_after_normalising() -> None:
    result = match("r1.2027 ", LAUNCHES, ALIASES, RULES)
    assert (result.kind, result.launch_id) == ("exact", "l1")


def test_a_saved_value_matches_through_its_alias() -> None:
    result = match("wf-r-5  2027 r!", LAUNCHES, ALIASES, RULES)
    assert (result.kind, result.launch_id) == ("alias", "l2")


def test_a_value_that_is_not_a_launch_is_classed_so_even_with_other_letter_case() -> None:
    assert match("Parking lot", LAUNCHES, ALIASES, RULES).kind == "non_launch"
    assert match("  PARKING   LOT", LAUNCHES, ALIASES, RULES).kind == "non_launch"


def test_a_space_for_a_dot_is_a_near_match_that_names_the_launch() -> None:
    result = match("R1 2027", LAUNCHES, ALIASES, RULES)
    assert (result.kind, result.launch_id, result.suggestion) == ("near", "l1", "R1.2027")


def test_an_unrelated_value_matches_nothing() -> None:
    assert match("2026.3", LAUNCHES, ALIASES, RULES).kind == "none"
    assert match("anything", [], [], RULES).kind == "none"


def test_an_alias_of_a_launch_that_is_not_offered_is_ignored() -> None:
    assert match("WF-R-5 2027 R!", [LAUNCHES[0]], ALIASES, RULES).kind == "none"


def test_the_ratio_sets_how_near_is_near() -> None:
    strict = NamingRules(RULES.pattern, RULES.example, RULES.non_launch_values, 0.95)
    assert match("R1 2027", LAUNCHES, [], strict).kind == "none"


def test_an_exact_match_beats_a_near_one() -> None:
    both = [_launch("l1", "R1 2027"), _launch("l2", "R1.2027")]
    assert match("R1.2027", both, [], RULES).launch_id == "l2"


# ------------------------------------------------------------------ warnings
def test_a_conforming_name_has_no_warning() -> None:
    assert name_warnings("R3.2027", LAUNCHES, ALIASES, RULES) == []


def test_a_name_off_the_pattern_warns_with_the_example() -> None:
    [warning] = name_warnings("WF-R-5 2027 R!", [], [], RULES)
    assert warning.code == "pattern"
    assert "R1.2027" in warning.message


def test_the_non_launch_value_warns_once_and_says_what_it_is() -> None:
    [warning] = name_warnings("Parking lot", LAUNCHES, ALIASES, RULES)
    assert warning.code == "non_launch"


def test_a_near_duplicate_warns_and_points_at_the_other_launch() -> None:
    codes = {w.code: w for w in name_warnings("R1 2027", LAUNCHES, ALIASES, RULES)}
    assert set(codes) == {"pattern", "near_match"}
    assert codes["near_match"].launch_id == "l1"


def test_a_launch_is_not_its_own_near_duplicate() -> None:
    assert name_warnings("R1.2027", LAUNCHES, ALIASES, RULES, own_id="l1") == []


def test_a_well_formed_name_is_never_a_near_duplicate_of_another_well_formed_one() -> None:
    """`R1.2027` and `R2.2027` differ in one character, which scores above the default ratio: they are two
    launches, not a typo. Near matching is for a name that strays from the pattern."""
    assert match("R3.2027", LAUNCHES, [], RULES).kind == "none"
    assert match("R2.2027", [LAUNCHES[0]], [], RULES).kind == "none"

"""``config/launch_naming.yaml`` and its loader (``adapters/launches/config.py``)."""

from pathlib import Path

import pytest

from gtm_studio.adapters.launches import LaunchNamingError, load_launch_naming
from gtm_studio.domain.launch_naming import conforms, match
from gtm_studio.settings import Settings

REPO_ROOT = Path(__file__).resolve().parents[3]


def _write(tmp_path: Path, text: str) -> Path:
    path = tmp_path / "launch_naming.yaml"
    path.write_text(text, encoding="utf-8")
    return path


def test_the_shipped_file_loads_and_describes_the_naming_convention() -> None:
    rules = load_launch_naming(REPO_ROOT / "config" / "launch_naming.yaml")

    assert conforms(rules.example, rules)
    assert conforms("R1.2027", rules)
    assert not conforms("WF-R-5 2027 R!", rules)
    assert not conforms("2026.3", rules)
    assert match("Parking lot", [], [], rules).kind == "non_launch"
    assert rules.near_match_ratio == 0.85


def test_the_setting_points_at_config_dir_unless_a_path_is_given(tmp_path: Path) -> None:
    default = Settings(env="test", config_dir=tmp_path)
    assert default.launch_naming_file == tmp_path / "launch_naming.yaml"
    other = tmp_path / "other.yaml"
    assert Settings(env="test", launch_naming_path=other).launch_naming_file == other


def test_a_minimal_file_uses_the_default_ratio(tmp_path: Path) -> None:
    rules = load_launch_naming(_write(tmp_path, "pattern: '^X$'\nexample: X\n"))
    assert (rules.non_launch_values, rules.near_match_ratio) == ((), 0.85)


@pytest.mark.parametrize(
    ("text", "problem"),
    [
        ("pattern: '['\nexample: X\n", "not a valid regular expression"),
        ("pattern: '^X$'\nexample: X\nnear_match_ratio: 2\n", "near_match_ratio"),
        ("pattern: '^X$'\n", "example"),
        ("pattern: '^X$'\nexample: X\nsurprise: 1\n", "surprise"),
        ("pattern: [unclosed\n", "not valid YAML"),
        ("", "pattern"),
    ],
)
def test_a_bad_file_is_an_error_that_names_the_file_and_the_problem(
    tmp_path: Path, text: str, problem: str
) -> None:
    with pytest.raises(LaunchNamingError, match=problem) as raised:
        load_launch_naming(_write(tmp_path, text))
    assert "launch_naming.yaml" in raised.value.detail


def test_a_missing_file_is_an_error_that_names_it(tmp_path: Path) -> None:
    with pytest.raises(LaunchNamingError, match=r"launch_naming\.yaml not found"):
        load_launch_naming(tmp_path / "launch_naming.yaml")

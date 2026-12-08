"""Text measurement from font files (S40b): pure, so it runs with no Office and no catalog service."""

import pytest

from gtm_studio.catalog.loader import load_catalog
from gtm_studio.render.measure import GLYPH, WIDTH_MARGIN, FontFace, measure_text
from gtm_studio.settings import REPO_ROOT

ROOT = REPO_ROOT / "gtm_catalog"


@pytest.fixture(scope="module")
def body() -> FontFace:
    """The real catalog's body face, read the way the app reads it: through ``office.font_files``."""
    office = load_catalog(ROOT).brand.visual.office
    family = office.fonts["body"]
    face = FontFace.load((ROOT / office.font_files[family]).read_bytes())
    assert face is not None, "the catalog's body font file loads"
    return face


def test_a_wide_letter_is_wider_than_a_narrow_one_and_width_scales_with_size(body: FontFace) -> None:
    assert body.width("WWWW", 20) > 2 * body.width("iiii", 20)
    assert body.width("Measured", 40) == pytest.approx(2 * body.width("Measured", 20))


def test_a_file_that_is_not_a_font_loads_as_none() -> None:
    assert FontFace.load(b"this is not a font file") is None


def test_text_wraps_by_words_at_the_box_width(body: FontFace) -> None:
    text = "Contact center teams can pause and resume a call recording without leaving the desktop"
    one_line = body.width(text, 12) * WIDTH_MARGIN + 1
    half = measure_text(text, body, 12, one_line / 2)
    assert measure_text(text, body, 12, one_line) == 1
    assert half in (2, 3)  # greedy wrapping wastes some of each line's end
    assert measure_text(text, body, 12, one_line / 6) > half


def test_every_newline_starts_a_paragraph_and_empty_text_is_one_line(body: FontFace) -> None:
    assert measure_text("a\nb\nc", body, 12, 500) == 3
    assert measure_text("", body, 12, 500) == 1


def test_a_word_wider_than_the_box_breaks_over_lines(body: FontFace) -> None:
    word = "Antidisestablishmentarianism"
    width = body.width(word, 20) * WIDTH_MARGIN
    assert measure_text(word, body, 20, width + 1) == 1
    assert measure_text(word, body, 20, width / 3) == 3


def test_a_box_with_no_width_or_a_size_of_zero_is_one_line(body: FontFace) -> None:
    assert measure_text("anything at all", body, 12, 0) == 1
    assert measure_text("anything at all", body, 0, 100) == 1


def test_without_a_font_file_it_estimates_from_character_counts() -> None:
    word = "x" * 100
    width = len(word) * 10 * GLYPH * WIDTH_MARGIN
    assert measure_text(word, None, 10, width + 1) == 1
    assert measure_text(word, None, 10, width / 4) == 4


def test_the_estimate_calls_wide_text_narrower_than_the_font_does(body: FontFace) -> None:
    """What the measurement is for: capitals are about twice an average glyph, so a text the estimate says
    fits one line needs more once it is measured."""
    text = "WWWW WWWW WWWW"
    width = 150.0
    assert measure_text(text, None, 20, width) == 1
    assert measure_text(text, body, 20, width) > 1

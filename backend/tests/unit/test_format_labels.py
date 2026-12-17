"""The file-format label table (S46b): what the screens call each format. It is closed like ``KNOWN_FORMATS``,
so a renderer for a new format can't land without a name a person can read."""

import re

import pytest

from gtm_studio.catalog.families import FORMAT_LABELS, KNOWN_FORMATS, format_label
from gtm_studio.catalog.loader import load_catalog
from gtm_studio.settings import REPO_ROOT


def test_every_known_format_has_a_label_and_nothing_else_does() -> None:
    assert set(FORMAT_LABELS) == KNOWN_FORMATS


@pytest.mark.parametrize("fmt", sorted(KNOWN_FORMATS))
def test_a_label_names_the_file_with_its_extension(fmt: str) -> None:
    label = FORMAT_LABELS[fmt]

    assert label.strip() == label and label
    assert re.search(rf"\(\.{fmt}\)$", label), f"{label!r} should end with its extension"


def test_the_labels_people_asked_for() -> None:
    assert FORMAT_LABELS["pptx"] == "PowerPoint (.pptx)"
    assert FORMAT_LABELS["docx"] == "Word (.docx)"


def test_no_format_has_no_label() -> None:
    assert format_label(None) is None


def test_a_format_outside_the_table_is_its_own_key_never_blank() -> None:
    assert format_label("keynote") == "keynote"


def test_every_asset_type_in_the_real_catalog_offers_formats_a_person_can_name() -> None:
    real = load_catalog(REPO_ROOT / "gtm_catalog")

    for key, asset in real.asset_types.items():
        spec = asset.spec
        assert format_label(spec.primary_format) in FORMAT_LABELS.values(), key
        assert all(fmt in FORMAT_LABELS for fmt in spec.formats), key

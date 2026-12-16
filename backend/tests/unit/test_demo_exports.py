"""The committed demo exports match the script that builds them (S46a). Run the script again after changing
it: ``uv run python ../fixtures/demo/aha/make_launch_samples.py`` from ``backend/``. Two builds of an .xlsx
differ in their bytes (a timestamp), so this compares what each file holds."""

import importlib.util
from pathlib import Path
from types import ModuleType

import openpyxl
import pytest

from gtm_studio.settings import REPO_ROOT

EXPORTS = REPO_ROOT / "fixtures" / "demo" / "aha"


@pytest.fixture(scope="module")
def builder() -> ModuleType:
    spec = importlib.util.spec_from_file_location("make_launch_samples", EXPORTS / "make_launch_samples.py")
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _cells(path: Path) -> list[tuple[object, ...]]:
    book = openpyxl.load_workbook(path, read_only=True, data_only=True)
    try:
        assert book.sheetnames == ["Solutions"]
        return list(book["Solutions"].iter_rows(values_only=True))
    finally:
        book.close()


@pytest.mark.parametrize(
    ("name", "rows"), [("aha_launch_v1.xlsx", "v1_rows"), ("aha_launch_v2.xlsx", "v2_rows")]
)
def test_a_committed_export_holds_what_the_script_builds(
    builder: ModuleType, tmp_path: Path, name: str, rows: str
) -> None:
    built = tmp_path / name
    builder.write(built, getattr(builder, rows)())
    assert _cells(EXPORTS / name) == _cells(built)


def test_every_solution_id_is_19_digits_of_text_and_survives_the_second_export(builder: ModuleType) -> None:
    v1, v2 = _cells(EXPORTS / "aha_launch_v1.xlsx"), _cells(EXPORTS / "aha_launch_v2.xlsx")
    header = list(v1[0])
    id_column = header.index("Solution ID")
    ids_v1 = [row[id_column] for row in v1[1:]]
    assert all(isinstance(i, str) and len(i) == 19 and i.isdigit() for i in ids_v1)
    assert ids_v1 == [row[id_column] for row in v2[1:]]  # a re-export keeps each solution's ID
    assert len(set(ids_v1)) == len(ids_v1) == 8

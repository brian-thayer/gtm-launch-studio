"""``LocalAhaTableReader``: CSV and XLSX exports as tables of text. Files are built in the test where
practical (``make_xlsx`` is a conftest fixture); the committed ones in ``tests/fixtures/aha/`` are the two
shipped sample shapes and synthetic stand-ins for the real exports (real headers, invented text)."""

import csv
import io
import zipfile
from collections.abc import Callable
from dataclasses import replace
from datetime import date, datetime
from pathlib import Path

import pytest

from gtm_studio.adapters.aha import LocalAhaTableReader
from gtm_studio.domain.aha import AhaColumnsConfig, AhaLimits, SheetTable, cell_text, plan_row
from gtm_studio.domain.errors import InvalidInputError, PayloadTooLargeError

FIXTURES = Path(__file__).parent.parent / "fixtures" / "aha"
MakeXlsx = Callable[..., bytes]


def read(name: str, data: bytes, limits: AhaLimits | None = None) -> list[SheetTable]:
    return LocalAhaTableReader(limits or AhaLimits()).read(name, data)


def one(name: str, data: bytes, limits: AhaLimits | None = None) -> SheetTable:
    (table,) = read(name, data, limits)
    return table


def row_texts(table: SheetTable, index: int = 0) -> list[str]:
    return [cell_text(cell) for cell in table.rows[index]]


# ------------------------------------------------------------------ the shipped sample shapes
def test_the_one_solution_per_row_csv_reads() -> None:
    table = one("solution_per_row.csv", (FIXTURES / "solution_per_row.csv").read_bytes())

    assert table.name == "CSV"
    assert table.headers[:3] == ("Solution name", "Solution description", "Workspace name")
    assert len(table.rows) == 4
    assert row_texts(table)[0] == "Agent Mobile App"
    assert "Native iOS and Android app" in row_texts(table)[1]


def test_the_multi_sheet_workbook_reads_every_sheet() -> None:
    tables = read("multi_sheet.xlsx", (FIXTURES / "multi_sheet.xlsx").read_bytes())

    assert [(t.name, len(t.rows)) for t in tables] == [("Solutions", 11), ("Releases", 4)]
    solutions = tables[0]
    assert solutions.headers[:4] == ("Reference #", "Name", "Workflow status", "GTM gate status")
    target = solutions.headers.index("Target GA date")
    assert row_texts(solutions)[target] == "2027-01-28"  # a date cell is an ISO string, not a datetime repr


def test_the_epic_shaped_export_reads_with_a_long_cell_in_pieces() -> None:
    table = one("shape_epics.csv", (FIXTURES / "shape_epics.csv").read_bytes())

    assert len(table.headers) == 16  # 14 as exported, plus the Solution ID and reference # (S17b)
    assert len(table.rows) == 3
    description = table.headers.index("Solution description")
    pieces = table.rows[0][description]
    assert len(pieces) == 2
    assert all(len(piece) <= 2_500 for piece in pieces)
    assert table.rows[1][description] == ()  # an empty cell has no pieces
    assert "\n" in table.rows[2][description][0]  # a line break inside a quoted cell survives


def test_the_feature_shaped_export_with_crlf_lines_reads() -> None:
    table = one("shape_features.csv", (FIXTURES / "shape_features.csv").read_bytes())

    assert table.headers[0] == "Solution status"
    assert row_texts(table, 1)[-1] == "Waiting on the legal review of the wording.\nSecond line."


# ------------------------------------------------------------------ any column set
def test_a_file_with_entirely_unknown_columns_loses_no_non_empty_cell() -> None:
    csv_text = "Zorp,Quux level,???,  \nalpha,,gamma,delta\n,two,,\n 3 , 4 ,5,6\n"

    table = one("whatever.csv", csv_text.encode())

    assert table.headers == ("Zorp", "Quux level", "???", "column_4")
    for index, expected in enumerate([3, 1, 4]):
        facts = plan_row(table, index, AhaColumnsConfig())
        assert len(facts) == expected  # one fact per non-empty cell, none dropped
    assert [d.value for d in plan_row(table, 2, AhaColumnsConfig())] == ["3", "4", "5", "6"]


def test_blank_and_duplicate_headers_are_repaired_in_header_order() -> None:
    table = one("dups.csv", b"Name,,Name,name,Name\nA,B,C,D,E\n")

    assert table.headers == ("Name", "column_2", "Name_2", "name", "Name_3")
    assert row_texts(table) == ["A", "B", "C", "D", "E"]


def test_empty_rows_and_leading_blank_lines_are_dropped_and_short_rows_padded() -> None:
    table = one("gaps.csv", b"\n\nName,Colour\n\nAlpha\n,\nBeta,Blue\n")

    assert table.headers == ("Name", "Colour")
    assert [row_texts(table, i) for i in range(len(table.rows))] == [["Alpha", ""], ["Beta", "Blue"]]


def test_a_header_only_file_has_a_table_with_no_rows() -> None:
    table = one("headers.csv", b"Name,Colour\n")

    assert table.headers == ("Name", "Colour")
    assert table.rows == ()


# ------------------------------------------------------------------ CSV encodings and delimiters
@pytest.mark.parametrize(("delimiter", "label"), [(";", "semicolon"), ("\t", "tab"), (",", "comma")])
def test_the_delimiter_is_found_from_the_header(delimiter: str, label: str) -> None:
    out = io.StringIO()
    writer = csv.writer(out, delimiter=delimiter, lineterminator="\n")  # quotes only what needs it
    writer.writerow(["Solution name", "Target segment", "Notes"])
    writer.writerow(["Alpha", "SMB, Mid-Market", "a; b\tc"])

    table = one("export.csv", out.getvalue().encode())

    assert table.headers == ("Solution name", "Target segment", "Notes"), label
    assert row_texts(table) == ["Alpha", "SMB, Mid-Market", "a; b\tc"]


def test_a_utf8_bom_is_not_part_of_the_first_header() -> None:
    table = one("bom.csv", "﻿Solution name,Notes\nCafé,ok\n".encode())

    assert table.headers[0] == "Solution name"
    assert row_texts(table) == ["Café", "ok"]


def test_a_windows_1252_file_falls_back_from_utf8() -> None:
    table = one("legacy.csv", "Name;Note\nCafé;Smart “quotes”\n".encode("cp1252"))

    assert row_texts(table) == ["Café", "Smart “quotes”"]


@pytest.mark.parametrize(
    "sentinel", ["=1+1", "+44 20 7946 0000", "-5 days", "@mention", '=HYPERLINK("http://x")']
)
def test_a_cell_that_looks_like_a_formula_is_kept_as_text(sentinel: str) -> None:
    quoted = sentinel.replace('"', '""')

    assert row_texts(one("f.csv", f'Name,Note\r\nAlpha,"{quoted}"\r\n'.encode()))[1] == sentinel


# ------------------------------------------------------------------ cell text
def test_an_html_cell_becomes_plain_text_without_tags_scripts_or_styles() -> None:
    html = (
        "<style>p{color:red}</style><p>Hello <b>big</b> &amp; bold<br/>world</p>"
        "<ul><li>One</li><li>Two &lt;3</li></ul><script>alert(1)</script><p>Done</p>"
    )
    table = one("h.csv", f'Name,Description\nAlpha,"{html}"\n'.encode())

    text = row_texts(table)[1]

    assert text == "Hello big & bold\nworld\n\n- One\n- Two <3\n\nDone"
    assert "<" not in text.replace("<3", "")
    assert "alert" not in text
    assert "color" not in text


def test_an_unknown_tag_inside_html_is_kept_with_its_closing_tag() -> None:
    table = one("t.csv", b'Name,Notes\nAlpha,"<p>Replace <name>x</name> with a value</p>"\n')

    assert row_texts(table)[1] == "Replace <name>x</name> with a value"


def test_text_that_only_looks_like_a_tag_is_left_alone() -> None:
    table = one("t.csv", b'Name,Notes\nAlpha,"Use <name> here, and a < b > c"\n')

    assert row_texts(table)[1] == "Use <name> here, and a < b > c"


def test_a_long_cell_is_split_into_pieces_no_longer_than_the_chunk_size() -> None:
    paragraphs = "\n\n".join(f"Paragraph {n} " + "word " * 30 for n in range(20))
    limits = replace(AhaLimits(), chunk_chars=500)

    table = one("long.csv", f'Name,Notes\nAlpha,"{paragraphs}"\n'.encode(), limits)

    pieces = table.rows[0][1]
    assert len(pieces) > 1
    assert all(len(piece) <= 500 for piece in pieces)
    assert " ".join("\n\n".join(pieces).split()) == " ".join(paragraphs.split())  # nothing lost


# ------------------------------------------------------------------ XLSX
def test_an_xlsx_formula_cell_yields_its_cached_value(make_xlsx: MakeXlsx) -> None:
    data = make_xlsx(
        {"Data": [["Name", "Total", "Never calculated"], ["A", {"formula": "1+1", "cached": 2}, None]]}
    )

    table = one("f.xlsx", data)

    assert row_texts(table) == ["A", "2", ""]  # the cached 2, never an evaluation; a missing cache is empty


def test_a_formula_without_a_cached_value_is_not_evaluated(make_xlsx: MakeXlsx) -> None:
    import openpyxl

    book = openpyxl.Workbook()
    sheet = book.active
    assert sheet is not None
    sheet.append(["Name", "Total"])
    sheet.append(["A", "=1+1"])  # a real formula with no cached value, as openpyxl writes it
    out = io.BytesIO()
    book.save(out)

    table = one("f.xlsx", out.getvalue())

    assert row_texts(table) == ["A", ""]


def test_xlsx_text_that_starts_like_a_formula_is_kept_as_text(make_xlsx: MakeXlsx) -> None:
    values = ["=1+1", "+44", "-5", "@x"]
    data = make_xlsx({"Data": [["a", "b", "c", "d"], values]})

    assert row_texts(one("t.xlsx", data)) == values


def test_dates_numbers_and_booleans_become_plain_text(make_xlsx: MakeXlsx) -> None:
    import openpyxl

    book = openpyxl.Workbook()
    sheet = book.active
    assert sheet is not None
    sheet.append(["date", "stamp", "whole", "float", "big", "flag"])
    sheet.append([date(2027, 1, 28), datetime(2027, 1, 28, 9, 30), 3.0, 1.5, 12, True])
    out = io.BytesIO()
    book.save(out)

    assert row_texts(one("n.xlsx", out.getvalue())) == [
        "2027-01-28",
        "2027-01-28T09:30:00",
        "3",
        "1.5",
        "12",
        "true",
    ]


def test_every_sheet_is_read_and_an_empty_one_is_left_out(make_xlsx: MakeXlsx) -> None:
    data = make_xlsx({"One": [["a"], ["1"]], "Empty": [], "Two": [[], ["b"], ["2"]]})

    assert [(t.name, t.headers, len(t.rows)) for t in read("m.xlsx", data)] == [
        ("One", ("a",), 1),
        ("Two", ("b",), 1),
    ]


def test_a_sheet_that_claims_a_huge_area_is_not_padded_to_it(make_xlsx: MakeXlsx) -> None:
    data = make_xlsx({"Data": [["Name", "Colour"], ["Alpha", "Blue"]]})
    patched = io.BytesIO()
    with zipfile.ZipFile(io.BytesIO(data)) as source, zipfile.ZipFile(patched, "w") as target:
        for item in source.infolist():
            content = source.read(item.filename)
            if item.filename == "xl/worksheets/sheet1.xml":
                assert b'<dimension ref="A1:B2"/>' in content
                content = content.replace(b'<dimension ref="A1:B2"/>', b'<dimension ref="A1:XFD1048576"/>')
            target.writestr(item, content)

    table = one("lie.xlsx", patched.getvalue())

    assert table.headers == ("Name", "Colour")
    assert len(table.rows) == 1


# ------------------------------------------------------------------ caps
def test_a_file_over_the_size_cap_is_413() -> None:
    with pytest.raises(PayloadTooLargeError):
        read("big.csv", b"Name\n" + b"x" * 100, replace(AhaLimits(), max_file_bytes=50))


def test_a_csv_over_the_row_or_column_cap_is_refused() -> None:
    limits = replace(AhaLimits(), max_rows=2, max_columns=3)

    with pytest.raises(InvalidInputError, match="more than 2 rows"):
        read("rows.csv", b"a\n1\n2\n3\n", limits)
    with pytest.raises(InvalidInputError, match="more than 3 columns"):
        read("cols.csv", b"a,b,c,d\n1,2,3,4\n", limits)
    with pytest.raises(InvalidInputError, match="more than 3 columns"):
        read("cols2.csv", b"a,b,c\n1,2,3,4\n", limits)  # a data row wider than the cap


def test_an_xlsx_over_the_sheet_row_or_column_cap_is_refused(make_xlsx: MakeXlsx) -> None:
    sheets = make_xlsx({"A": [["x"], ["1"]], "B": [["x"], ["1"]], "C": [["x"], ["1"]]})

    with pytest.raises(InvalidInputError, match="more than 2 sheets"):
        read("s.xlsx", sheets, replace(AhaLimits(), max_sheets=2))
    rows = make_xlsx({"A": [["x"], ["1"], ["2"], ["3"]]})
    with pytest.raises(InvalidInputError, match="more than 2 rows"):
        read("r.xlsx", rows, replace(AhaLimits(), max_rows=2))
    columns = make_xlsx({"A": [["a", "b", "c", "d"], ["1", "2", "3", "4"]]})
    with pytest.raises(InvalidInputError, match="more than 3 columns"):
        read("c.xlsx", columns, replace(AhaLimits(), max_columns=3))


def test_an_xlsx_that_expands_past_the_limit_is_refused_before_it_is_opened(make_xlsx: MakeXlsx) -> None:
    data = make_xlsx({"A": [["x"], ["1"]]})

    with pytest.raises(InvalidInputError, match="expands to more than the limit"):
        read("z.xlsx", data, replace(AhaLimits(), max_unzipped_bytes=100))


# ------------------------------------------------------------------ what is refused
@pytest.mark.parametrize("name", ["export.pdf", "export.txt", "export.xls", "export", "export.csv.exe"])
def test_only_csv_and_xlsx_exports_are_read(name: str) -> None:
    with pytest.raises(InvalidInputError, match=r"only \.csv and \.xlsx"):
        read(name, b"Name\nAlpha\n")


def test_an_empty_file_and_a_file_with_no_data_are_refused() -> None:
    with pytest.raises(InvalidInputError, match="empty"):
        read("e.csv", b"")
    with pytest.raises(InvalidInputError, match="no data"):
        read("e.csv", b"\n\n , \n")


def test_a_binary_file_named_csv_is_refused_without_quoting_it() -> None:
    with pytest.raises(InvalidInputError, match="not a text CSV") as caught:
        read("a.csv", b"MZ\x90\x00\x03\x00\x00\x00PAYLOAD-MARKER")
    assert "PAYLOAD-MARKER" not in caught.value.detail


def test_a_csv_cell_over_the_parsers_limit_is_a_clear_refusal() -> None:
    with pytest.raises(InvalidInputError, match="cell is larger than"):
        read("big.csv", b"Name,Notes\nAlpha," + b"x" * 140_000 + b"\n")


@pytest.mark.parametrize(
    "data",
    [b"Name,Colour\nAlpha,Blue\n", b"PK\x03\x04 not really a zip", b"PK\x03\x04" + b"\x00" * 64],
)
def test_content_that_is_not_a_workbook_is_refused(data: bytes) -> None:
    with pytest.raises(InvalidInputError):
        read("w.xlsx", data)


def test_a_zip_that_is_not_a_workbook_is_refused(make_xlsx: MakeXlsx) -> None:
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w") as archive:
        archive.writestr("readme.txt", "just a zip")

    with pytest.raises(InvalidInputError, match="could not be read"):
        read("w.xlsx", out.getvalue())


def test_a_workbook_with_no_data_is_refused(make_xlsx: MakeXlsx) -> None:
    with pytest.raises(InvalidInputError, match="no data"):
        read("w.xlsx", make_xlsx({"Empty": []}))


def test_a_csv_is_not_read_as_a_workbook_and_the_reverse(make_xlsx: MakeXlsx) -> None:
    with pytest.raises(InvalidInputError):
        read("w.csv", make_xlsx({"A": [["x"], ["1"]]}))  # NUL bytes in a "CSV"


def test_the_readers_failure_messages_never_hold_cell_text(make_xlsx: MakeXlsx) -> None:
    marker = "SECRET-CELL-TEXT"
    messages: list[str] = []
    for name, data in [
        ("a.csv", f"{marker}\n1\n2\n3\n".encode()),
        ("a.xlsx", make_xlsx({"A": [[marker], ["1"], ["2"], ["3"]]})),
    ]:
        with pytest.raises(InvalidInputError) as caught:
            read(name, data, replace(AhaLimits(), max_rows=2))
        messages.append(caught.value.detail)

    assert not any(marker in message for message in messages)

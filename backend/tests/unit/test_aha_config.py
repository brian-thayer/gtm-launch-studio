"""``config/aha_columns.yaml``: the loader's errors, the shipped file against the real catalog, the export
shapes it has to read, and the settings that mirror ``AhaLimits``."""

from pathlib import Path

import pytest

from gtm_studio.adapters.aha import AhaColumnsError, LocalAhaTableReader, aha_limits, load_aha_columns
from gtm_studio.catalog.loader import load_catalog
from gtm_studio.domain.aha import AhaColumnsConfig, AhaLimits, classify_columns, plan_row, row_label
from gtm_studio.settings import REPO_ROOT, Settings

FIXTURES = Path(__file__).parent.parent / "fixtures" / "aha"
CONFIG_FILE = REPO_ROOT / "config" / "aha_columns.yaml"

# Ported from the old POC's test of the "list features" export: no reference column, and a parent
# initiative's name next to the solution's. The row is named by the solution, not by the initiative.
SOLUTION_LIST_CSV = (
    "Solution name,Solution description,Workspace name,Opportunity name,Initiative name,Target Segment\n"
    "Transfer and Consult,,Mobile,Complex Calls Hit a Dead End,VCC Mobile Initiative,"
    '"Enterprise,Mid-Market,SMB"\n'
    "SMS for Mobile,,Mobile,Agents Can't Serve Texters,VCC Mobile Initiative,SMB\n"
    "SMS for Mobile,dup name,Mobile,Other,VCC Mobile Initiative,SMB\n"
)


@pytest.fixture(scope="module")
def shipped() -> AhaColumnsConfig:
    return load_aha_columns(CONFIG_FILE)


def _table(name: str, data: bytes):  # type: ignore[no-untyped-def]
    (table,) = LocalAhaTableReader(AhaLimits()).read(name, data)
    return table


# ------------------------------------------------------------------ the shipped file
def test_every_context_key_in_the_shipped_file_exists_in_the_real_catalog(shipped: AhaColumnsConfig) -> None:
    catalog = load_catalog(REPO_ROOT / "gtm_catalog")

    _, skipped = shipped.restricted_to(catalog.context_keys)

    assert skipped == ()
    assert shipped.tier_context_key in {c.context_key for c in shipped.concepts}


def test_the_solution_list_export_is_named_by_the_solution_not_the_initiative(
    shipped: AhaColumnsConfig,
) -> None:
    table = _table("list.csv", SOLUTION_LIST_CSV.encode())

    assert [row_label(table, i, shipped) for i in range(3)] == [
        "Transfer and Consult",
        "SMS for Mobile",
        "SMS for Mobile",
    ]
    assert plan_row(table, 0, shipped)[0].keypath == "aha.solution_name"  # not keyed on the initiative
    assert {c.header: c.context_key for c in classify_columns(table, shipped)}["Target Segment"] == (
        "solution.target_audience"
    )


def test_the_epic_shaped_export_is_read_by_the_shipped_aliases(shipped: AhaColumnsConfig) -> None:
    table = _table("shape_epics.csv", (FIXTURES / "shape_epics.csv").read_bytes())

    columns = {c.header: c for c in classify_columns(table, shipped)}

    assert columns["Opportunity description"].context_key == "solution.problem_statement"
    assert columns["Solution description"].context_key == "solution.description"
    assert {c.role for c in columns.values()} == {"recognised", "passed_through"}  # nothing to ignore here
    assert [row_label(table, i, shipped) for i in range(3)] == [
        "Guided setup",
        "Clearer status for administrators",  # no solution name: the opportunity's name labels the row
        "Scheduled report email",
    ]


def test_the_feature_shaped_export_ignores_its_comment_column(shipped: AhaColumnsConfig) -> None:
    table = _table("shape_features.csv", (FIXTURES / "shape_features.csv").read_bytes())

    roles = {c.header: c.role for c in classify_columns(table, shipped)}

    assert roles["Solution comments"] == "ignored"
    assert roles["Solution description"] == "recognised"
    assert "aha.solution_comments" not in [d.keypath for d in plan_row(table, 1, shipped)]


@pytest.mark.parametrize(
    "header", ["Comments", "Solution comments", "To-dos", "Todo", "Watchers", "Attachments"]
)
def test_the_shipped_noise_columns_are_ignored(shipped: AhaColumnsConfig, header: str) -> None:
    (column,) = classify_columns(_table("n.csv", f"{header}\nx\n".encode()), shipped)

    assert column.role == "ignored"


# ------------------------------------------------------------------ the loader
def write(tmp_path: Path, text: str) -> Path:
    path = tmp_path / "aha_columns.yaml"
    path.write_text(text, encoding="utf-8")
    return path


def test_an_empty_file_is_a_config_with_nothing_in_it(tmp_path: Path) -> None:
    assert load_aha_columns(write(tmp_path, "")) == AhaColumnsConfig()


def test_the_file_is_read_into_values(tmp_path: Path) -> None:
    config = load_aha_columns(
        write(
            tmp_path,
            "row_name: [Name]\nrecord_prefixes: [epic]\ntier_context_key: a.tier\n"
            "concepts:\n  - {context_key: a.tier, aliases: [Tier]}\nignore_columns: ['notes?']\n",
        )
    )

    assert config.row_name_aliases == ("Name",)
    assert config.record_prefixes == ("epic",)
    assert [(c.context_key, c.aliases) for c in config.concepts] == [("a.tier", ("Tier",))]
    assert config.ignore_patterns == ("notes?",)
    assert config.tier_context_key == "a.tier"


@pytest.mark.parametrize(
    ("text", "message"),
    [
        ("concepts: [", "not valid YAML"),
        ("concepts: nope", "concepts"),
        ("surprise: 1", "surprise"),
        ("concepts:\n  - {context_key: a.b, aliases: []}", "aliases"),
        ("concepts:\n  - {aliases: [x]}", "context_key"),
        ("ignore_columns: ['(unclosed']", "not a valid regular expression"),
    ],
)
def test_a_file_that_cannot_be_used_names_the_file_and_the_field(
    tmp_path: Path, text: str, message: str
) -> None:
    with pytest.raises(AhaColumnsError, match=message) as caught:
        load_aha_columns(write(tmp_path, text))

    assert "aha_columns.yaml" in caught.value.detail


def test_a_missing_file_is_named(tmp_path: Path) -> None:
    with pytest.raises(AhaColumnsError, match=r"aha_columns\.yaml not found"):
        load_aha_columns(tmp_path / "aha_columns.yaml")


# ------------------------------------------------------------------ settings
def test_the_setting_defaults_equal_the_limit_defaults() -> None:
    assert aha_limits(Settings(env="test")) == AhaLimits()


def test_the_columns_file_is_aha_columns_yaml_in_the_config_folder_unless_set(tmp_path: Path) -> None:
    assert Settings(env="test").aha_columns_file == REPO_ROOT / "config" / "aha_columns.yaml"
    assert Settings(env="test", aha_columns_path=tmp_path / "x.yaml").aha_columns_file == tmp_path / "x.yaml"


# ---------------------------------------------------------- row fields: identifiers and launch name (S17b)
def _load(tmp_path: Path, text: str) -> AhaColumnsConfig:
    path = tmp_path / "aha_columns.yaml"
    path.write_text(text, encoding="utf-8")
    return load_aha_columns(path)


def test_the_shipped_file_requires_both_identifiers_and_orders_the_launch_name(
    shipped: AhaColumnsConfig,
) -> None:
    assert shipped.reads_identifiers
    assert shipped.solution_id is not None and shipped.solution_id.required
    assert shipped.solution_reference is not None and shipped.solution_reference.required
    assert shipped.solution_reference.aliases == (
        "Solution reference #",
    )  # quoted: a bare # starts a comment
    assert shipped.launch_name is not None and not shipped.launch_name.required
    assert shipped.launch_name.aliases == ("Product launch name", "Roll-up product launch name", "Release")


def test_a_file_with_no_row_fields_reads_no_identifiers(tmp_path: Path) -> None:
    config = _load(tmp_path, "row_name: [Name]\n")

    assert not config.reads_identifiers and config.launch_name is None


def test_required_defaults_to_false_and_aliases_keep_their_order(tmp_path: Path) -> None:
    config = _load(tmp_path, "row_fields:\n  launch_name:\n    aliases: [B, A, C]\n")

    assert config.launch_name is not None
    assert config.launch_name.aliases == ("B", "A", "C") and not config.launch_name.required


def test_an_alias_written_twice_keeps_its_first_place(tmp_path: Path) -> None:
    config = _load(
        tmp_path,
        "row_fields:\n  solution_id: {aliases: [Solution ID, Solution id, ID], required: true}\n"
        "  solution_reference: {aliases: ['Solution reference #']}\n",
    )

    assert config.solution_id is not None and config.solution_id.aliases == ("Solution ID", "ID")


@pytest.mark.parametrize(
    ("text", "message"),
    [
        ("row_fields:\n  solution_id: {aliases: []}\n  solution_reference: {aliases: [R]}\n", "aliases"),
        ("row_fields:\n  solution_id: {aliases: ['  ']}\n  solution_reference: {aliases: [R]}\n", "empty"),
        ("row_fields:\n  solution_id: {aliases: [ID], required: maybe}\n", "required"),
        ("row_fields:\n  solution_id: {aliases: [ID]}\n", "go together"),
        ("row_fields:\n  solution_reference: {aliases: [R]}\n", "go together"),
        (
            "row_fields:\n  solution_id: {aliases: [ID]}\n  solution_reference: {aliases: [id]}\n",
            "listed under both",
        ),
        ("row_fields:\n  launch_name: {aliases: [Release]}\n  solution_id: {aliases: [release]}\n", "both"),
        ("row_fields:\n  surprise: {aliases: [X]}\n", "surprise"),
    ],
)
def test_a_bad_row_fields_section_is_refused_naming_the_file_and_the_problem(
    tmp_path: Path, text: str, message: str
) -> None:
    with pytest.raises(AhaColumnsError) as excinfo:
        _load(tmp_path, text)

    assert "aha_columns.yaml" in excinfo.value.detail and message in excinfo.value.detail


def test_the_aha_import_limits_mirror_the_settings_including_the_import_row_cap() -> None:
    limits = aha_limits(Settings(env="test"))

    assert limits == AhaLimits()
    assert limits.max_import_rows == 500

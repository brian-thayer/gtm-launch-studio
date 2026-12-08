"""Load a catalog folder and say everything that is wrong with it. ``FileCatalogSource`` is what the running
app (``services/catalog.py``) reads the catalog through."""

from collections.abc import Mapping
from pathlib import Path

from gtm_studio.catalog.families import KNOWN_FAMILIES, KNOWN_FORMATS
from gtm_studio.catalog.loader import CatalogLoadError, catalog_present, load_catalog
from gtm_studio.catalog.todos import MARKER, count_todos
from gtm_studio.domain.catalog import Catalog, Issue
from gtm_studio.domain.catalog_rules import (
    FONT_SUFFIXES,
    SERVED_SUFFIXES,
    TEMPLATE_SUFFIXES,
    served_path_problem,
    validate,
)


def _relative(root: Path, path: Path) -> str:
    try:
        return path.relative_to(root).as_posix()
    except ValueError:
        return str(path)


def check_catalog(
    root: Path, *, strict: bool = False, todos: Mapping[str, int] | None = None
) -> tuple[Catalog | None, list[Issue]]:
    """``(catalog, issues)``. A file that can't be loaded gives ``(None, [one error naming the file])``.

    Otherwise the issues are the validator's, then one warning per file that still has ``TODO(confirm)``
    markers. Those are never errors, even with ``strict``: the catalog works, a person has a question.
    ``todos`` is a ``count_todos(root)`` the caller already has (so a report can't disagree with itself).
    """
    try:
        catalog = load_catalog(root)
    except CatalogLoadError as exc:
        return None, [Issue(level="error", where=_relative(root, exc.path), message=exc.message)]
    counts = count_todos(root) if todos is None else todos
    issues = validate(catalog, families=KNOWN_FAMILIES, formats=KNOWN_FORMATS, strict=strict)
    issues += _missing_files(root, catalog)
    issues += [
        Issue(level="warning", where=where, message=f"{count} {MARKER} marker(s) to resolve")
        for where, count in sorted(counts.items())
    ]
    return catalog, issues


def resolve_asset(root: Path, relative: str, suffixes: tuple[str, ...] = SERVED_SUFFIXES) -> Path | None:
    """The file ``relative`` names under ``root``, or None when the path is unsafe (see
    ``served_path_problem``), leaves the folder once resolved (a symlink), or is not a file."""
    if served_path_problem(relative, suffixes):
        return None
    base = root.resolve()
    path = (base / relative).resolve()
    if not path.is_relative_to(base) or not path.is_file():
        return None
    return path


def _missing_files(root: Path, catalog: Catalog) -> list[Issue]:
    """One error per logo or icon file that ``visual.yaml`` or ``icons.yaml`` names and the folder lacks. A
    path the validator already refused is left to its error."""
    named = [(f"brand/visual.yaml: {where}", path) for where, path in catalog.brand.visual.files()]
    named += [(f"brand/{where}", path) for where, path in catalog.brand.icon_files()]
    missing = [
        Issue(level="error", where=where, message=f"file not found: {path}")
        for where, path in named
        if not served_path_problem(path) and resolve_asset(root, path) is None
    ]
    office = catalog.brand.visual.office
    template = office.deck_template
    if (
        template
        and not served_path_problem(template, TEMPLATE_SUFFIXES)
        and resolve_asset(root, template, TEMPLATE_SUFFIXES) is None
    ):
        where = "brand/visual.yaml: office.deck_template"
        missing.append(Issue(level="error", where=where, message=f"file not found: {template}"))
    for family, path in sorted(office.font_files.items()):
        if not served_path_problem(path, FONT_SUFFIXES) and resolve_asset(root, path, FONT_SUFFIXES) is None:
            where = f"brand/visual.yaml: office.font_files.{family}"
            missing.append(Issue(level="error", where=where, message=f"file not found: {path}"))
    return missing


class FileCatalogSource:
    """The ``CatalogSource`` port over a ``gtm_catalog/``-shaped folder."""

    def __init__(self, root: Path) -> None:
        self._root = root

    def read_asset(self, relative: str, suffixes: tuple[str, ...] = SERVED_SUFFIXES) -> bytes | None:
        """The bytes of a logo, icon or template file the catalog names, or None when it is gone or unsafe."""
        path = resolve_asset(self._root, relative, suffixes)
        return path.read_bytes() if path is not None else None

    def present(self) -> bool:
        return catalog_present(self._root)

    def check(self) -> tuple[Catalog | None, list[Issue]]:
        return check_catalog(self._root)

    def todo_count(self) -> int:
        return sum(count_todos(self._root).values())

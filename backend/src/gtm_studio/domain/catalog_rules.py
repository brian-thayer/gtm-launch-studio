"""Does a loaded catalog make sense? Pure: it checks a ``Catalog`` and never reads a file.

The loader (``catalog/``) only proves each file fits its model. This module finds the mistakes a model
can't: an unknown gate, a dependency cycle, a gate nobody (or everybody) can approve. It returns every
problem at once, ordered by file and then location, so the output is stable.

Errors stop the app from using the catalog. Warnings are things worth a look; with ``strict`` they become
errors. (``TODO(confirm)`` markers are warnings that ``catalog/source.py`` adds, and they stay warnings.)
"""

import re
from collections import Counter
from collections.abc import Collection, Iterable, Mapping
from pathlib import PurePosixPath
from typing import get_args

from gtm_studio.domain.catalog import Catalog, Issue, Visual
from gtm_studio.domain.drafting import SlideLayout
from gtm_studio.domain.identity import SYSTEM_ROLES, check_role_key

_ASSET_TYPES = "asset_types"


class _Issues:
    def __init__(self, *, strict: bool) -> None:
        self._strict = strict
        self._found: list[Issue] = []

    def error(self, where: str, message: str) -> None:
        self._found.append(Issue(level="error", where=where, message=message))

    def warning(self, where: str, message: str) -> None:
        level = "error" if self._strict else "warning"
        self._found.append(Issue(level=level, where=where, message=message))

    def ordered(self) -> list[Issue]:
        return sorted(self._found, key=lambda issue: (issue.where, issue.message))


def validate(
    catalog: Catalog, *, families: Collection[str], formats: Collection[str], strict: bool = False
) -> list[Issue]:
    """Every problem in ``catalog``. ``families`` and ``formats`` are the ones the backend can render."""
    out = _Issues(strict=strict)
    _check_keys(catalog, out)
    _check_roles(catalog, out)
    _check_tiers(catalog, out)
    _check_asset_types(catalog, families, formats, out)
    _check_dependencies(catalog, out)
    _check_competitors(catalog, out)
    _check_brand(catalog, out)
    if not catalog.lifecycle.approved_gate_values:
        out.error("lifecycle.yaml: approved_gate_values", "empty: no gate value would count as approved")
    return out.ordered()


def _duplicates[T: (str, int)](values: Iterable[T]) -> list[T]:
    return sorted(value for value, count in Counter(values).items() if count > 1)


# --------------------------------------------------------------------- keys
def _check_keys(catalog: Catalog, out: _Issues) -> None:
    lifecycle, tiers = catalog.lifecycle, catalog.tiers
    for key in _duplicates(role.key for role in lifecycle.roles):
        out.error("lifecycle.yaml: roles", f"duplicate role key {key!r}")
    for key in _duplicates(gate.key for gate in lifecycle.gates):
        out.error("lifecycle.yaml: gates", f"duplicate gate key {key!r}")
    for order in _duplicates(gate.order for gate in lifecycle.gates):
        shared = [gate.key for gate in lifecycle.gates if gate.order == order]
        out.error("lifecycle.yaml: gates", f"gates {shared} share order {order}")
    for key in _duplicates(tier.key for tier in tiers.tiers):
        out.error("tiers.yaml: tiers", f"duplicate tier key {key!r}")
    for rank in _duplicates(tier.rank for tier in tiers.tiers):
        shared = [tier.key for tier in tiers.tiers if tier.rank == rank]
        out.error("tiers.yaml: tiers", f"tiers {shared} share rank {rank}")
    for key in _duplicates(trigger.key for trigger in tiers.triggers):
        out.error("tiers.yaml: triggers", f"duplicate trigger key {key!r}")
    # These two are dicts, so a repeat can only show as an entry filed under another name.
    _check_declared_keys(
        {name: item.key for name, item in catalog.context_keys.items()},
        "context_keys.yaml",
        "context key",
        out,
    )
    _check_declared_keys(
        {name: item.spec.key for name, item in catalog.asset_types.items()}, _ASSET_TYPES, "asset type", out
    )


def _check_declared_keys(declared: Mapping[str, str], where: str, what: str, out: _Issues) -> None:
    for name, key in sorted(declared.items()):
        if name != key:
            out.error(where, f"{what} filed as {name!r} but declares the key {key!r}")
    for key in _duplicates(declared.values()):
        out.error(where, f"duplicate {what} {key!r}")


# -------------------------------------------------------------------- roles
def _role_problem(role: str, defined: Collection[str]) -> str | None:
    """Why ``role`` can't be an approver role here, or None. System roles never approve (ADR-0002)."""
    if role in SYSTEM_ROLES:
        return f"{role!r} is a system role, not an approver role (it would let every {role} approve)"
    try:
        check_role_key(role)
    except ValueError as exc:
        return str(exc)
    if role not in defined:
        return f"role {role!r} is not declared in lifecycle.yaml roles"
    return None


def _check_role_refs(roles: Iterable[str], defined: Collection[str], where: str, out: _Issues) -> None:
    for role in roles:
        if problem := _role_problem(role, defined):
            out.error(where, problem)


def _check_roles(catalog: Catalog, out: _Issues) -> None:
    defined = {role.key for role in catalog.lifecycle.roles}
    for role in catalog.lifecycle.roles:
        if problem := _role_problem(role.key, {role.key}):  # declared by definition: only its shape counts
            out.error(f"lifecycle.yaml: roles[{role.key}]", problem)
    for gate in catalog.lifecycle.gates:
        where = f"lifecycle.yaml: gates[{gate.key}].approver_roles"
        if not gate.approver_roles:
            out.error(where, f"gate {gate.key!r} has no approver roles")
        _check_role_refs(gate.approver_roles, defined, where, out)
    for key, asset in sorted(catalog.asset_types.items()):
        override = asset.spec.approver_roles
        if override is not None:
            where = f"{_ASSET_TYPES}/{key}/spec.yaml: approver_roles"
            if not override:
                out.error(where, "an empty override: nobody could approve this asset")
            _check_role_refs(override, defined, where, out)


# -------------------------------------------------------------------- tiers
def _check_tiers(catalog: Catalog, out: _Issues) -> None:
    tier_keys = {tier.key for tier in catalog.tiers.tiers}
    for tier in catalog.tiers.tiers:
        where = f"tiers.yaml: tiers[{tier.key}]"
        for key in sorted(set(tier.core) & set(tier.optional)):
            out.error(f"{where}.optional", f"asset {key!r} is in both core and optional")
        if tier.timing is not None:
            _check_context_type(catalog, tier.timing.anchor, "date", f"{where}.timing.anchor", out)
        # With inherits_lower the tier's own core may be empty and still get assets from the tiers below.
        if not catalog.core_assets(tier.key):
            out.warning(f"{where}.core", f"tier {tier.key!r} has no core assets")
        for field, keys in (("core", tier.core), ("optional", tier.optional)):
            _warn_undefined(catalog, keys, f"{where}.{field}", out)
    for trigger in catalog.tiers.triggers:
        where = f"tiers.yaml: triggers[{trigger.key}]"
        if trigger.context_key is not None:
            _check_context_type(catalog, trigger.context_key, "boolean", f"{where}.context_key", out)
        for key in trigger.tiers or []:
            if key not in tier_keys:
                out.error(f"{where}.tiers", f"unknown tier {key!r}")
        _warn_undefined(catalog, trigger.assets, f"{where}.assets", out)


def _check_context_type(catalog: Catalog, key: str, wanted: str, where: str, out: _Issues) -> None:
    context_key = catalog.context_keys.get(key)
    if context_key is None:
        out.error(where, f"unknown context key {key!r}")
    elif context_key.type != wanted:
        out.error(where, f"context key {key!r} is of type {context_key.type}, but must be {wanted}")


def _warn_undefined(catalog: Catalog, keys: Iterable[str], where: str, out: _Issues) -> None:
    for key in keys:
        if key not in catalog.asset_types:
            out.warning(where, f"asset {key!r} has no asset type folder yet")


# -------------------------------------------------------------- asset types
def _check_asset_types(
    catalog: Catalog, families: Collection[str], formats: Collection[str], out: _Issues
) -> None:
    gate_keys = {gate.key for gate in catalog.lifecycle.gates}
    referenced = {key for tier in catalog.tiers.tiers for key in (*tier.core, *tier.optional)}
    referenced |= {key for trigger in catalog.tiers.triggers for key in trigger.assets}
    deciders = sorted(key for key, asset in catalog.asset_types.items() if asset.spec.decides == "tier")
    if not deciders:
        out.warning(_ASSET_TYPES, "no asset type decides the tier (decides: tier)")
    for key, asset in sorted(catalog.asset_types.items()):
        spec, folder = asset.spec, f"{_ASSET_TYPES}/{key}"
        if spec.gate not in gate_keys:
            out.error(f"{folder}/spec.yaml: gate", f"unknown gate {spec.gate!r}")
        if spec.family not in families:
            out.error(f"{folder}/spec.yaml: family", f"unknown family {spec.family!r}")
        for name in _duplicates(spec.formats):
            out.error(f"{folder}/spec.yaml: formats", f"format {name!r} is listed twice")
        for name in sorted(set(spec.formats) - set(formats)):
            out.error(f"{folder}/spec.yaml: formats", f"unknown format {name!r}")
        if spec.primary_format not in spec.formats:
            out.error(
                f"{folder}/spec.yaml: primary_format",
                f"primary format {spec.primary_format!r} is not in this asset's formats {spec.formats}",
            )
        elif spec.primary_format not in formats:
            out.error(f"{folder}/spec.yaml: primary_format", f"unknown format {spec.primary_format!r}")
        for context_key in spec.required_context:
            if context_key not in catalog.context_keys:
                out.error(f"{folder}/spec.yaml: required_context", f"unknown context key {context_key!r}")
        if spec.decides == "tier":
            if not spec.foundation:
                out.error(f"{folder}/spec.yaml: decides", "an asset that decides the tier must be foundation")
            if len(deciders) > 1:
                out.error(
                    f"{folder}/spec.yaml: decides", f"more than one asset type decides the tier: {deciders}"
                )
        if key not in referenced:
            out.warning(f"{folder}/spec.yaml", f"asset type {key!r} is in no tier and no trigger")
        rubric = asset.rubric
        if not 1 <= rubric.pass_threshold <= 5:
            out.error(f"{folder}/rubric.md", f"pass_threshold {rubric.pass_threshold} is outside 1 to 5")
        if not rubric.criteria:
            out.error(f"{folder}/rubric.md", "the rubric has no criteria (one '## ' heading each)")
        if not asset.examples:
            out.warning(f"{folder}/examples", "no gold examples")
        for example in asset.examples:
            if not example.redacted:
                out.error(f"{folder}/examples/{example.slug}.md", "a gold example must have redacted: true")


def _check_dependencies(catalog: Catalog, out: _Issues) -> None:
    gate_order = {gate.key: gate.order for gate in catalog.lifecycle.gates}
    graph: dict[str, list[str]] = {}
    for key, asset in sorted(catalog.asset_types.items()):
        where = f"{_ASSET_TYPES}/{key}/spec.yaml: depends_on"
        graph[key] = []
        for dependency in asset.spec.depends_on:
            if dependency not in catalog.asset_types:
                out.error(where, f"unknown dependency {dependency!r}")
                continue
            graph[key].append(dependency)
            own, theirs = (
                gate_order.get(asset.spec.gate),
                gate_order.get(catalog.asset_types[dependency].spec.gate),
            )
            if own is not None and theirs is not None and theirs > own:
                out.error(where, f"{dependency!r} is at a later gate than {key!r}")
    for cycle in _cycles(graph):
        out.error(
            f"{_ASSET_TYPES}/{cycle[0]}/spec.yaml: depends_on", f"cycle: {' -> '.join([*cycle, cycle[0]])}"
        )


def _cycles(graph: Mapping[str, list[str]]) -> list[list[str]]:
    """The dependency cycles found by a depth-first walk in key order, each once and starting at its
    smallest key. Overlapping cycles may be reported one at a time as the earlier ones are fixed."""
    found: dict[tuple[str, ...], None] = {}
    state: dict[str, int] = {}  # absent: unseen, 1: on the current path, 2: finished
    path: list[str] = []

    def visit(node: str) -> None:
        state[node] = 1
        path.append(node)
        for dependency in sorted(graph[node]):
            if state.get(dependency) == 1:
                cycle = path[path.index(dependency) :]
                start = cycle.index(min(cycle))
                found[tuple(cycle[start:] + cycle[:start])] = None
            elif dependency not in state:
                visit(dependency)
        path.pop()
        state[node] = 2

    for node in sorted(graph):
        if node not in state:
            visit(node)
    return [list(cycle) for cycle in found]


# -------------------------------------------------------------- competitors
_COMPETITORS = "competitors.yaml"
PROFILE_KEY = re.compile(r"[a-z0-9_]{1,60}")  # a keypath segment: ``competitor.<key>.<field>``
PROFILE_FIELD_KEY = re.compile(r"[a-z0-9_]{1,40}")
PROFILE_NAME_MAX = 100  # the fact label is "<name>: <field label>", and a label holds 300 characters
PROFILE_LABEL_MAX = 100
PROFILE_SOURCE_MAX = 300


def _check_competitors(catalog: Catalog, out: _Issues) -> None:
    """The shared competitor profile (S13c): every entry says where and when it was checked, every value is
    non-empty, and each field files its facts under a context key that lists ``profile`` as a source."""
    profile = catalog.competitors
    field_keys = {field.key for field in profile.fields}
    for key in _duplicates(field.key for field in profile.fields):
        out.error(f"{_COMPETITORS}: fields", f"duplicate field key {key!r}")
    for field in profile.fields:
        where = f"{_COMPETITORS}: fields[{field.key}]"
        if not PROFILE_FIELD_KEY.fullmatch(field.key):
            out.error(where, f"field key {field.key!r} must match [a-z0-9_]{{1,40}}")
        if not field.label.strip() or len(field.label) > PROFILE_LABEL_MAX:
            out.error(f"{where}.label", f"the label must have 1 to {PROFILE_LABEL_MAX} characters")
        context_key = catalog.context_keys.get(field.context_key)
        if context_key is None:
            out.error(f"{where}.context_key", f"unknown context key {field.context_key!r}")
        elif "profile" not in context_key.sources:
            out.error(
                f"{where}.context_key",
                f"context key {field.context_key!r} does not list 'profile' among its sources",
            )
    if profile.competitors and not profile.fields:
        out.error(f"{_COMPETITORS}: fields", "competitors are listed but no fields are defined")
    for key in _duplicates(competitor.key for competitor in profile.competitors):
        out.error(f"{_COMPETITORS}: competitors", f"duplicate competitor key {key!r}")
    for competitor in profile.competitors:
        where = f"{_COMPETITORS}: competitors[{competitor.key}]"
        if not PROFILE_KEY.fullmatch(competitor.key):
            out.error(where, f"competitor key {competitor.key!r} must match [a-z0-9_]{{1,60}}")
        if not competitor.name.strip() or len(competitor.name) > PROFILE_NAME_MAX:
            out.error(f"{where}.name", f"the name must have 1 to {PROFILE_NAME_MAX} characters")
        if not competitor.source.strip():
            out.error(f"{where}.source", "an entry needs a source: where its values were taken from")
        elif len(competitor.source) > PROFILE_SOURCE_MAX:
            out.error(f"{where}.source", f"the source is longer than {PROFILE_SOURCE_MAX} characters")
        for name in sorted(set(competitor.values) - field_keys):
            out.error(f"{where}.values", f"unknown field {name!r}: define it under fields")
        if not any(_has_text(value) for value in competitor.values.values()):
            out.error(f"{where}.values", "the entry has no values")
        for name, value in sorted(competitor.values.items()):
            items = [value] if isinstance(value, str) else value
            if not items or not all(item.strip() for item in items):
                out.error(f"{where}.values.{name}", "empty: leave the field out or give it text")


def _has_text(value: str | list[str]) -> bool:
    return any(item.strip() for item in ([value] if isinstance(value, str) else value))


# -------------------------------------------------------------------- brand
def _check_brand(catalog: Catalog, out: _Issues) -> None:
    brand = catalog.brand
    for name, text in (
        ("voice.md", brand.voice_md),
        ("claims.md", brand.claims_md),
        ("legal.md", brand.legal_md),
    ):
        if not text.strip():
            out.error(f"brand/{name}", "the file is empty")
    _check_visual(catalog, out)
    _check_icons(catalog, out)
    _check_spelling(catalog, out)


_SPELLING = "brand/spelling.yaml"
SPELLING_STEM = re.compile(r"[a-z]{2,40}")


def _check_spelling(catalog: Catalog, out: _Issues) -> None:
    """Each pair must be able to flag something and suggest something (S40f): both stems are plain lower-case
    letters, the US one is present, the two differ (or correct text would be flagged), no UK stem is listed
    twice (two entries would give two findings for one word), and no US stem is also a UK stem."""
    pairs = catalog.brand.spelling
    uk_stems = {pair.uk for pair in pairs}
    for stem in _duplicates(pair.uk for pair in pairs):
        out.error(f"{_SPELLING}: {stem}", "the UK stem is listed twice")
    for pair in pairs:
        where = f"{_SPELLING}: {pair.uk or '(blank)'}"
        if not pair.us.strip():
            out.error(where, "missing the US form: give the spelling to suggest")
        elif not SPELLING_STEM.fullmatch(pair.us):
            out.error(where, f"US stem {pair.us!r} must be 2 to 40 lower-case letters")
        if not SPELLING_STEM.fullmatch(pair.uk):
            out.error(where, f"UK stem {pair.uk!r} must be 2 to 40 lower-case letters")
        if pair.uk == pair.us:
            out.error(where, "the UK and US stems are the same, so correct text would be flagged")
        elif pair.us in uk_stems:
            out.error(where, f"the US stem {pair.us!r} is also listed as a UK stem")


_VISUAL = "brand/visual.yaml"
HEX_COLOR = re.compile(r"#[0-9A-Fa-f]{6}")
FONT_STACK = re.compile(r"[A-Za-z0-9 ,'\"-]+")
UI_SLOT = re.compile(r"[a-z0-9_]{1,40}")
SERVED_SUFFIXES = (".svg", ".png")


def _check_visual(catalog: Catalog, out: _Issues) -> None:
    """The app's theme reads these values into CSS and serves these files (ADR-0008), so each must be a
    plain hex colour, a font stack with no CSS syntax in it, and a relative image path inside the folder."""
    visual = catalog.brand.visual
    for name, value in sorted(visual.colors.items()):
        if not HEX_COLOR.fullmatch(value):
            out.error(f"{_VISUAL}: colors.{name}", f"{value!r} is not a #RRGGBB colour")
    for name, value in sorted(visual.fonts.items()):
        if not FONT_STACK.fullmatch(value):
            out.error(f"{_VISUAL}: fonts.{name}", "use only letters, digits, spaces, commas, quotes and -")
    gradient = visual.ui.gradient
    if gradient and not 2 <= len(gradient) <= 3:
        out.error(f"{_VISUAL}: ui.gradient", f"has {len(gradient)} colours: use 2 or 3")
    for name in gradient:
        if name not in visual.colors:
            out.error(f"{_VISUAL}: ui.gradient", f"{name!r} is not a key of colors")
    for slot in sorted(visual.ui.icons):
        if not UI_SLOT.fullmatch(slot):
            out.error(f"{_VISUAL}: ui.icons", f"slot {slot!r} must match [a-z0-9_]{{1,40}}")
    for where, path in visual.files():
        problem = served_path_problem(path)
        if problem:
            out.error(f"{_VISUAL}: {where}", problem)
    _check_office(visual, out)


THEME_SLOTS = frozenset(
    {"dk1", "lt1", "dk2", "lt2", "hlink", "folHlink", *(f"accent{n}" for n in range(1, 7))}
)  # the OOXML colour-scheme slots
OFFICE_LAYOUT_KEYS = frozenset(get_args(SlideLayout)) | {"section"}
TEMPLATE_SUFFIXES = (".pptx",)
FONT_SUFFIXES = (".ttf", ".otf")


def _check_office(visual: Visual, out: _Issues) -> None:
    """The Office renderers put these into DOCX and PPTX (S40): plain font family names, theme slots that
    name a ``colors`` key, layout keys the renderer knows, and a template path inside the folder."""
    office = visual.office
    for name, value in sorted(office.fonts.items()):
        if not FONT_STACK.fullmatch(value) or "," in value:
            out.error(f"{_VISUAL}: office.fonts.{name}", "name one font family, with no commas")
    for slot, role in sorted(office.theme_colors.items()):
        if slot not in THEME_SLOTS:
            out.error(f"{_VISUAL}: office.theme_colors", f"{slot!r} is not a theme colour slot")
        if role not in visual.colors:
            out.error(f"{_VISUAL}: office.theme_colors.{slot}", f"{role!r} is not a key of colors")
    for key in sorted(office.layouts):
        if key not in OFFICE_LAYOUT_KEYS:
            out.error(f"{_VISUAL}: office.layouts", f"{key!r} is not a slide layout hint or 'section'")
    if office.deck_template:
        problem = served_path_problem(office.deck_template, TEMPLATE_SUFFIXES)
        if problem:
            out.error(f"{_VISUAL}: office.deck_template", problem)
    families = set(office.fonts.values())
    for family, path in sorted(office.font_files.items()):
        where = f"{_VISUAL}: office.font_files.{family}"
        if family not in families:  # a typo would silently fall back to the estimate
            out.error(where, "name a family that office.fonts uses")
        problem = served_path_problem(path, FONT_SUFFIXES)
        if problem:
            out.error(where, problem)


ICON_KEY = re.compile(r"[a-z0-9_]{1,40}")


def _check_icons(catalog: Catalog, out: _Issues) -> None:
    """The writer picks an icon by key and code resolves the file (S39b): keys are plain and unique, and
    each file is a relative .svg or .png path inside the folder."""
    seen: set[str] = set()
    for icon in catalog.brand.icons:
        where = f"brand/icons.yaml: {icon.key}"
        if not ICON_KEY.fullmatch(icon.key):
            out.error(where, f"key {icon.key!r} must match [a-z0-9_]{{1,40}}")
        if icon.key in seen:
            out.error(where, "the key is listed twice")
        seen.add(icon.key)
        problem = served_path_problem(icon.file)
        if problem:
            out.error(where, problem)


def served_path_problem(path: str, suffixes: tuple[str, ...] = SERVED_SUFFIXES) -> str | None:
    """Why a file path from ``visual.yaml`` can't be served, or None. Pure: whether it exists is checked by
    ``catalog/source.py``."""
    parts = PurePosixPath(path.replace("\\", "/")).parts
    if not parts or path.startswith(("/", "\\")) or ":" in path or ".." in parts:
        return f"{path!r} must be a relative path inside the catalog folder"
    if not path.lower().endswith(suffixes):
        return f"{path!r} must be a {' or '.join(suffixes)} file"
    return None

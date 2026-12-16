"""Build the two demo exports of the team launch story (S46a, ILLUSTRATIVE DATA): aha_launch_v1.xlsx and
aha_launch_v2.xlsx, next to this file.

v1  eight solutions in four launch groups, each with the Aha! "Solution ID" and "Solution reference #":
      R1.2099          three solutions (conforming name)
      R2.2099          two solutions (conforming name)
      Demo pilot 2099  one solution (a name that breaks the naming pattern: the app warns, it still creates it)
      Parking lot      two solutions (a backlog value, not a launch: skipped by default)
v2  the same export after a week of changes in Aha!:
      DEMO-101  a small wording change to a capability            -> a minor edit
      DEMO-102  the Competitors cell is emptied                   -> a cited fact is removed: a major change
      DEMO-103  its reference # changes, same Solution ID         -> reported, no draft goes stale
      DEMO-201  its launch name changes from R2.2099 to R1.2099   -> a move, which the importer confirms

Run it from backend/ so openpyxl is available:

    uv run python ../fixtures/demo/aha/make_launch_samples.py

The IDs are 19-digit text made from the reference # (as a real export keeps them), so v2 keeps each
solution's ID. All names are invented. The launch names are ones no real launch has (a year of 2099): the
launch name decides which launch an import goes to, and a demo name that matched a real launch would put demo
solutions in it, so `gtm seed demo-launch` also refuses a launch that is not its own. The e2e spec builds a stamped CSV of the same shape at run time
instead of using these files, because it must not collide with a database that already holds this story.
"""

import hashlib
from pathlib import Path

from openpyxl import Workbook

HERE = Path(__file__).resolve().parent

LAUNCH_ONE = "R1.2099"
LAUNCH_TWO = "R2.2099"
OFF_PATTERN = "Demo pilot 2099"  # breaks the naming pattern on purpose

HEADER = [
    "Solution name",
    "Product launch name",
    "Solution ID",
    "Solution reference #",
    "Solution status",
    "Solution description",
    "Capabilities",
    "Competitors",
]

# reference #, name, launch name, status, description, capabilities, competitors
SOLUTIONS: list[tuple[str, str, str, str, str, str, str]] = [
    (
        "DEMO-101",
        "Guided setup",
        LAUNCH_ONE,
        "In development",
        "A step-by-step checklist that gets a new workspace ready on the first day.",
        "Setup checklist; Progress tracking; Invite teammates",
        "Northwind Tools; Fabrikam Suite",
    ),
    (
        "DEMO-102",
        "Scheduled report email",
        LAUNCH_ONE,
        "In development",
        "Sends each workspace owner a weekly report of activity by email.",
        "Weekly schedule; Per-team reports; PDF attachment",
        "Contoso Cloud",
    ),
    (
        "DEMO-103",
        "Status page",
        LAUNCH_ONE,
        "Planned",
        "A public page that shows the current service status and past incidents.",
        "Live status; Incident history; Email subscriptions",
        "Northwind Tools; Contoso Cloud",
    ),
    (
        "DEMO-201",
        "Bulk edit",
        LAUNCH_TWO,
        "Planned",
        "Change many records at once, with a preview before anything is saved.",
        "Multi-select; Preview of changes; Undo for one hour",
        "Fabrikam Suite",
    ),
    (
        "DEMO-202",
        "Saved filters",
        LAUNCH_TWO,
        "Planned",
        "Keep a filter between visits and share it with a team.",
        "Named filters; Team sharing",
        "Northwind Tools",
    ),
    (
        "DEMO-301",
        "Audit export",
        OFF_PATTERN,
        "Shipped",
        "Export the workspace audit log as a file for a compliance review.",
        "CSV export; Date range; Scheduled export",
        "Contoso Cloud",
    ),
    (
        "DEMO-901",
        "Dark mode",
        "Parking lot",
        "Idea",
        "A dark theme for the whole app.",
        "Theme switch",
        "",
    ),
    (
        "DEMO-902",
        "Webhooks",
        "Parking lot",
        "Idea",
        "Call a URL when something changes in a workspace.",
        "Event types; Retry on failure",
        "",
    ),
]


def aha_id(reference: str) -> str:
    """A stable 19-digit stand-in for Aha!'s Solution ID, so a re-export keeps each solution's ID. It is made
    from the first reference # a solution had, so a changed reference # does not change the ID."""
    return "7" + str(int(hashlib.sha256(reference.encode()).hexdigest()[:15], 16) % 10**18).zfill(18)


def v1_rows() -> list[dict[str, str]]:
    return [
        {
            "Solution name": name,
            "Product launch name": launch,
            "Solution ID": aha_id(reference),
            "Solution reference #": reference,
            "Solution status": status,
            "Solution description": description,
            "Capabilities": capabilities,
            "Competitors": competitors,
        }
        for reference, name, launch, status, description, capabilities, competitors in SOLUTIONS
    ]


def v2_rows() -> list[dict[str, str]]:
    rows = v1_rows()
    by_name = {row["Solution name"]: row for row in rows}
    by_name["Guided setup"]["Capabilities"] = "Setup checklist; Progress tracking; Invite your teammates"
    by_name["Scheduled report email"]["Competitors"] = ""
    by_name["Status page"]["Solution reference #"] = "DEMO-103A"  # the Solution ID stays the one made from DEMO-103
    by_name["Bulk edit"]["Product launch name"] = LAUNCH_ONE
    return rows


def write(path: Path, rows: list[dict[str, str]]) -> None:
    book = Workbook()
    sheet = book.active
    assert sheet is not None
    sheet.title = "Solutions"
    sheet.append(HEADER)
    for row in rows:
        sheet.append([row[column] for column in HEADER])  # strings, so a 19-digit ID is never a number
    book.save(path)


def main() -> None:
    write(HERE / "aha_launch_v1.xlsx", v1_rows())
    write(HERE / "aha_launch_v2.xlsx", v2_rows())
    print(f"Wrote aha_launch_v1.xlsx and aha_launch_v2.xlsx to {HERE}")


if __name__ == "__main__":
    main()

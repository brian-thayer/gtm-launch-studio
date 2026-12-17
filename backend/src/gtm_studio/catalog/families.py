"""The output families and file formats the backend knows how to draft and render."""

# Families are code (output schemas, S34), not taxonomy.
KNOWN_FAMILIES: frozenset[str] = frozenset(
    {"generic_doc", "classification", "battlecard", "email_set", "deck", "launch_video"}
)

# Formats are code too: each one is a renderer (S39, S40, S42), not a company's choice. A spec may only name
# these, and its ``primary_format`` must be one of its own ``formats``.
KNOWN_FORMATS: frozenset[str] = frozenset({"html", "md", "json", "docx", "pptx", "pdf", "mp4", "srt"})

# What a person calls each file format, with its extension (S46b). The screens show these and keep no list of
# their own. Closed, like ``KNOWN_FORMATS``: ``tests/unit/test_format_labels.py`` fails when a format has no
# label, so a new renderer can't land with a file type nobody can name.
FORMAT_LABELS: dict[str, str] = {
    "pptx": "PowerPoint (.pptx)",
    "docx": "Word (.docx)",
    "pdf": "PDF (.pdf)",
    "html": "Web page (.html)",
    "md": "Markdown (.md)",
    "json": "JSON (.json)",
    "mp4": "Video (.mp4)",
    "srt": "Subtitles (.srt)",
}


def format_label(fmt: str | None) -> str | None:
    """The label of a file format, or None when there is no format (an asset type that is not defined yet).
    A format outside the table is its own key: the validator refuses one in a spec, so this is only a guard
    against a blank label."""
    if fmt is None:
        return None
    return FORMAT_LABELS.get(fmt, fmt)

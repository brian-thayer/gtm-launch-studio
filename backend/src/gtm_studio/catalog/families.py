"""The output families and file formats the backend knows how to draft and render."""

# Families are code (output schemas, S34), not taxonomy.
KNOWN_FAMILIES: frozenset[str] = frozenset(
    {"generic_doc", "classification", "battlecard", "email_set", "deck", "launch_video"}
)

# Formats are code too: each one is a renderer (S39, S40, S42), not a company's choice. A spec may only name
# these, and its ``primary_format`` must be one of its own ``formats``.
KNOWN_FORMATS: frozenset[str] = frozenset({"html", "md", "json", "docx", "pptx", "pdf", "mp4", "srt"})

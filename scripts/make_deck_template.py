"""Make the PPTX master the renderers build on (S40) from a corporate deck: keep its master, layouts,
theme and embedded fonts, and drop every slide, the revision history, the authors and the SharePoint and
label metadata. From ``backend/``:

    uv run python ../scripts/make_deck_template.py "<deck.pptx>" ../gtm_catalog/brand/templates/deck.pptx
"""

import sys
from typing import Any

from pptx import Presentation

# Parts that hold people's names, edit history or tenant metadata, not the look.
_DROP = (
    "/customXml/",
    "/ppt/changesInfos/",
    "/ppt/revisionInfo",
    "/ppt/authors",
    "/ppt/commentAuthors",
    "/ppt/comments/",
    "/docMetadata/",
    "/docProps/custom",
    "/docProps/app",
)


def _drop_parts(part: Any) -> None:  # an OPC part or the package
    rels = part._rels  # python-pptx's drop_rel skips a rel that something else references
    for r_id, rel in list(rels.items()):
        if not rel.is_external and str(rel.target_part.partname).startswith(_DROP):
            rels.pop(r_id)


def main(source: str, target: str) -> None:
    deck = Presentation(source)
    slide_ids = deck.slides._sldIdLst  # python-pptx has no public "delete slide"
    for slide_id in list(slide_ids):
        deck.part.drop_rel(slide_id.rId)
        slide_ids.remove(slide_id)
    _drop_parts(deck.part)
    _drop_parts(deck.part.package)
    core = deck.core_properties
    core.author = core.last_modified_by = core.title = core.subject = core.keywords = core.comments = ""
    core.revision = 1
    deck.save(target)


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2])

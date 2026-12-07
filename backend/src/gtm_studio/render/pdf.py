"""The PDF renderer (S40): headless Microsoft Edge prints the HTML renderer's page, with its print CSS.

Edge is the only browser this project uses (CLAUDE.md: never download Chromium). The page is
self-contained (inline CSS, data-URI images), so Edge loads nothing from the network. It runs with a fresh
profile in a temporary folder, so it never hands the job to an Edge the user has open. No Edge, a failed
print or a timeout is an ``UnavailableError`` (503), never a half-written file.
"""

import shutil
import subprocess
import tempfile
from pathlib import Path

import structlog

from gtm_studio.domain.errors import UnavailableError
from gtm_studio.render.html import render_html
from gtm_studio.render.model import Rendered, RenderInput

EDGE_NAMES = ("msedge", "microsoft-edge", "microsoft-edge-stable")
EDGE_PATHS = (
    Path("C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe"),
    Path("C:/Program Files/Microsoft/Edge/Application/msedge.exe"),
    Path("/opt/microsoft/msedge/msedge"),
)
TIMEOUT_SECONDS = 60
log = structlog.get_logger()


def find_edge() -> Path:
    for name in EDGE_NAMES:
        found = shutil.which(name)
        if found:
            return Path(found)
    for path in EDGE_PATHS:
        if path.is_file():
            return path
    raise UnavailableError("PDF needs Microsoft Edge, which is not installed on the server")


def html_to_pdf(page: bytes) -> bytes:
    edge = find_edge()
    # Edge's child processes can outlive a killed parent and hold files in the profile: a folder that won't
    # delete must not turn the typed error into a 500.
    with tempfile.TemporaryDirectory(prefix="gtm-pdf-", ignore_cleanup_errors=True) as folder:
        source, target = Path(folder) / "page.html", Path(folder) / "page.pdf"
        source.write_bytes(page)
        command = [
            str(edge),
            "--headless",
            "--disable-gpu",
            "--disable-extensions",
            "--no-first-run",
            "--no-default-browser-check",
            "--disable-background-networking",
            "--disable-sync",
            "--no-pdf-header-footer",
            f"--user-data-dir={Path(folder) / 'profile'}",
            f"--print-to-pdf={target}",
            source.as_uri(),
        ]
        try:
            subprocess.run(command, check=True, capture_output=True, timeout=TIMEOUT_SECONDS)  # noqa: S603
        except subprocess.TimeoutExpired as error:
            log.warning("pdf_print_timed_out", seconds=TIMEOUT_SECONDS)
            raise UnavailableError("Edge took too long to print the PDF") from error
        except subprocess.CalledProcessError as error:
            log.warning("pdf_print_failed", returncode=error.returncode)
            raise UnavailableError("Edge could not print the PDF") from error
        except OSError as error:
            log.warning("pdf_print_failed", error=type(error).__name__)
            raise UnavailableError("Edge could not print the PDF") from error
        content = target.read_bytes() if target.is_file() else b""
    if not content.startswith(b"%PDF-"):
        raise UnavailableError("Edge could not print the PDF")
    return content


def render_pdf(item: RenderInput) -> Rendered:
    page = render_html(item).content
    return Rendered(html_to_pdf(page), "application/pdf", f"{item.asset_key}-v{item.version}.pdf")

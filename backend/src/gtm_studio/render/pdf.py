"""The PDF renderer (S40): headless Microsoft Edge prints the HTML renderer's page, with its print CSS.

Edge is the only browser this project uses (CLAUDE.md: never download Chromium). The page is
self-contained (inline CSS, data-URI images), so Edge loads nothing from the network. It runs with a fresh
profile in a temporary folder, so it never hands the job to an Edge the user has open. No Edge, a failed
print or a timeout is an ``UnavailableError`` (503), never a half-written file.

Each print holds a server thread and an Edge for up to ``TIMEOUT_SECONDS``, so a ``PrintGate`` lets only a few
run at once (S40d). A request that finds them all busy waits a short while and then gets a ``BusyError`` (503
with ``Retry-After``). A print that times out, fails or is interrupted kills Edge's whole process tree.
"""

import math
import os
import shutil
import signal
import subprocess
import sys
import tempfile
import threading
from collections.abc import Iterator
from contextlib import contextmanager, suppress
from pathlib import Path

import structlog

from gtm_studio.domain.errors import BusyError, UnavailableError
from gtm_studio.render.html import render_html
from gtm_studio.render.model import Rendered, RenderInput

EDGE_NAMES = ("msedge", "microsoft-edge", "microsoft-edge-stable")
EDGE_PATHS = (
    Path("C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe"),
    Path("C:/Program Files/Microsoft/Edge/Application/msedge.exe"),
    Path("/opt/microsoft/msedge/msedge"),
)
TIMEOUT_SECONDS = 60
# The gate's defaults. ``Settings.pdf_max_concurrent`` and ``pdf_wait_seconds`` equal them (a test checks).
DEFAULT_MAX_CONCURRENT = 2
DEFAULT_WAIT_SECONDS = 5.0
KILL_GRACE_SECONDS = 10
log = structlog.get_logger()


class PrintGate:
    """At most ``max_concurrent`` prints at once. ``slot()`` waits up to ``wait_seconds`` for a free place and
    then raises ``BusyError``. The place is given back however the print ends (an error, a timeout or an
    interrupt), and nothing is held while a request waits except its own thread."""

    def __init__(self, max_concurrent: int, wait_seconds: float) -> None:
        self.max_concurrent = max_concurrent
        self.wait_seconds = wait_seconds
        self._places = threading.BoundedSemaphore(max_concurrent)

    @contextmanager
    def slot(self) -> Iterator[None]:
        if not self._places.acquire(timeout=self.wait_seconds):
            log.warning("pdf_print_busy", max_concurrent=self.max_concurrent, waited=self.wait_seconds)
            raise BusyError(
                "PDF printing is busy, try again in a moment",
                retry_after_seconds=max(1, math.ceil(self.wait_seconds)),
            )
        try:
            yield
        finally:
            self._places.release()


# One gate per API process: the cap is about this process's threads and Edge processes. The app's lifespan
# sets it from the settings; the defaults protect anything that prints before then (a script, a test).
_gate = PrintGate(DEFAULT_MAX_CONCURRENT, DEFAULT_WAIT_SECONDS)


def configure_pdf_gate(max_concurrent: int, wait_seconds: float) -> None:
    """Replace the process's gate. A print already running keeps (and gives back) its place on the old one."""
    global _gate
    _gate = PrintGate(max_concurrent, wait_seconds)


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
    """The page as a PDF. It holds one of the gate's places for the whole print, and nothing else: no
    database session is open while it waits or prints (the route has read the draft and let go of it)."""
    edge = find_edge()  # before the gate: a missing Edge needs no place
    with _gate.slot():
        content = _print_page(edge, page)
    if not content.startswith(b"%PDF-"):
        raise UnavailableError("Edge could not print the PDF")
    return content


def _print_page(edge: Path, page: bytes) -> bytes:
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
        run_print(command, TIMEOUT_SECONDS)
        return target.read_bytes() if target.is_file() else b""


def run_print(command: list[str], timeout: float) -> None:
    """Run ``command`` to the end, or fail with ``UnavailableError``. However this ends (a timeout, a failure
    or an interrupt) no process of its tree is left running.

    Output goes nowhere: a pipe would be inherited by Edge's children, and ``subprocess.run`` would then wait
    for the pipe to close after killing only the parent, which is how a timed-out print used to hang on
    Windows."""
    # POSIX: Edge gets its own process group, so killpg reaches the whole tree.
    own_group = sys.platform != "win32"
    try:
        process = subprocess.Popen(  # noqa: S603
            command,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            start_new_session=own_group,
        )
    except OSError as error:
        log.warning("pdf_print_failed", error=type(error).__name__)
        raise UnavailableError("Edge could not print the PDF") from error
    try:
        code = process.wait(timeout=timeout)
    except subprocess.TimeoutExpired as error:
        log.warning("pdf_print_timed_out", seconds=timeout)
        raise UnavailableError("Edge took too long to print the PDF") from error
    finally:
        if process.poll() is None:
            kill_tree(process)
    if code != 0:
        log.warning("pdf_print_failed", returncode=code)
        raise UnavailableError("Edge could not print the PDF")


def kill_tree(process: subprocess.Popen[bytes]) -> None:
    """Stop ``process`` and everything it started, and wait for it. Edge keeps renderer, GPU and crash-handler
    processes that a plain ``kill()`` of the parent leaves behind."""
    if sys.platform == "win32":
        taskkill = shutil.which("taskkill") or "taskkill"
        try:
            subprocess.run(  # noqa: S603
                [taskkill, "/F", "/T", "/PID", str(process.pid)],
                stdin=subprocess.DEVNULL,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                timeout=KILL_GRACE_SECONDS,
                check=False,
            )
        except (OSError, subprocess.TimeoutExpired):
            log.warning("pdf_taskkill_failed")
    else:
        with suppress(ProcessLookupError, PermissionError):
            os.killpg(process.pid, signal.SIGKILL)
    process.kill()  # the parent at least, if the tree kill did not reach it
    try:
        process.wait(timeout=KILL_GRACE_SECONDS)
    except subprocess.TimeoutExpired:
        log.warning("pdf_print_not_stopped", pid=process.pid)


def render_pdf(item: RenderInput) -> Rendered:
    page = render_html(item).content
    return Rendered(html_to_pdf(page), "application/pdf", f"{item.asset_key}-v{item.version}.pdf")

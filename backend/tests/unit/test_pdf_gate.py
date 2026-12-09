"""The PDF print cap (S40d): the gate, its places given back however a print ends, and no Edge process left
behind by a timed-out print. No test needs Edge: a fake print stands in, or a Python process plays Edge."""

import asyncio
import ctypes
import os
import sys
import threading
import time
from pathlib import Path

import pytest

from gtm_studio.domain.errors import BusyError, UnavailableError
from gtm_studio.render import pdf
from gtm_studio.render.pdf import PrintGate, configure_pdf_gate, html_to_pdf, run_print
from gtm_studio.settings import Settings

PAGE = b"<html></html>"
FAKE_PDF = b"%PDF-1.4 fake"


def _gate_of(monkeypatch: pytest.MonkeyPatch, max_concurrent: int, wait_seconds: float) -> PrintGate:
    """Put a gate with this cap in place of the process's (the autouse fixture puts the old one back)."""
    gate = PrintGate(max_concurrent, wait_seconds)
    monkeypatch.setattr(pdf, "_gate", gate)
    monkeypatch.setattr(pdf, "find_edge", lambda: Path("edge"))
    return gate


def _is_running(pid: int) -> bool:
    if sys.platform == "win32":
        still_active = 259
        handle = ctypes.windll.kernel32.OpenProcess(0x1000, False, pid)  # PROCESS_QUERY_LIMITED_INFORMATION
        if not handle:
            return False
        code = ctypes.c_ulong()
        ctypes.windll.kernel32.GetExitCodeProcess(handle, ctypes.byref(code))
        ctypes.windll.kernel32.CloseHandle(handle)
        return code.value == still_active
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    return True


def _wait_until_gone(*pids: int, seconds: float = 10.0) -> list[int]:
    """The pids still running after up to ``seconds`` (the system takes a moment to finish a kill)."""
    end = time.monotonic() + seconds
    alive = [pid for pid in pids if _is_running(pid)]
    while alive and time.monotonic() < end:
        time.sleep(0.1)
        alive = [pid for pid in alive if _is_running(pid)]
    return alive


# ----------------------------------------------------------------------------------------- the settings


def test_the_settings_defaults_are_the_renderers() -> None:
    settings = Settings.defaults()
    assert settings.pdf_max_concurrent == pdf.DEFAULT_MAX_CONCURRENT == 2
    assert settings.pdf_wait_seconds == pdf.DEFAULT_WAIT_SECONDS == 5.0


def test_the_settings_come_from_the_environment(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("GTM_PDF_MAX_CONCURRENT", "4")
    monkeypatch.setenv("GTM_PDF_WAIT_SECONDS", "1.5")
    settings = Settings()
    assert (settings.pdf_max_concurrent, settings.pdf_wait_seconds) == (4, 1.5)


@pytest.mark.parametrize("name", ["GTM_PDF_MAX_CONCURRENT", "GTM_PDF_WAIT_SECONDS"])
@pytest.mark.parametrize("value", ["0", "-1"])
def test_the_cap_and_the_wait_must_be_above_zero(
    monkeypatch: pytest.MonkeyPatch, name: str, value: str
) -> None:
    monkeypatch.setenv(name, value)
    with pytest.raises(ValueError, match=name.removeprefix("GTM_").lower()):
        Settings()


def test_configuring_the_gate_replaces_the_process_gate(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(pdf, "_gate", PrintGate(2, 5.0))
    configure_pdf_gate(1, 0.5)
    assert (pdf._gate.max_concurrent, pdf._gate.wait_seconds) == (1, 0.5)  # pyright: ignore[reportPrivateUsage]


# ---------------------------------------------------------------------------------------------- the gate


def test_a_full_gate_answers_busy_after_the_wait_with_a_retry_hint() -> None:
    gate = PrintGate(1, 0.2)
    with gate.slot():
        started = time.monotonic()
        with pytest.raises(BusyError, match="busy") as busy, gate.slot():
            pytest.fail("a second place must not exist")
        assert time.monotonic() - started < 2  # it waited about 0.2 s, not a print's minute
    assert busy.value.retry_after_seconds == 1
    assert isinstance(busy.value, UnavailableError)  # still a 503 to anything that knows only that


def test_a_waiting_request_gets_the_place_when_it_is_given_back() -> None:
    gate = PrintGate(1, 5.0)
    holder_in, holder_out = threading.Event(), threading.Event()

    def hold() -> None:
        with gate.slot():
            holder_in.set()
            holder_out.wait(5)

    thread = threading.Thread(target=hold)
    thread.start()
    assert holder_in.wait(5)
    threading.Timer(0.2, holder_out.set).start()
    with gate.slot():  # waits for the holder, which lets go after 0.2 s
        pass
    thread.join(5)


def test_the_place_is_given_back_when_the_print_fails() -> None:
    gate = PrintGate(1, 0.05)
    with pytest.raises(UnavailableError, match="could not print"), gate.slot():
        raise UnavailableError("Edge could not print the PDF")
    with gate.slot():  # not busy: the failed print gave its place back
        pass


def test_the_place_is_given_back_when_the_request_is_cancelled() -> None:
    gate = PrintGate(1, 0.05)
    with pytest.raises(asyncio.CancelledError), gate.slot():
        raise asyncio.CancelledError  # a BaseException, as cancellation and Ctrl+C are
    with pytest.raises(KeyboardInterrupt), gate.slot():
        raise KeyboardInterrupt
    with gate.slot():
        pass


# ------------------------------------------------------------------------------------------ html_to_pdf


def test_html_to_pdf_gives_its_place_back_after_a_failed_print(monkeypatch: pytest.MonkeyPatch) -> None:
    _gate_of(monkeypatch, 1, 0.05)

    def failing(_edge: Path, _page: bytes) -> bytes:
        raise UnavailableError("Edge could not print the PDF")

    monkeypatch.setattr(pdf, "_print_page", failing)
    for _ in range(3):  # a leaked place would make the second call BusyError
        with pytest.raises(UnavailableError, match="could not print"):
            html_to_pdf(PAGE)


def test_html_to_pdf_gives_its_place_back_after_a_cancelled_print(monkeypatch: pytest.MonkeyPatch) -> None:
    _gate_of(monkeypatch, 1, 0.05)

    def cancelled(_edge: Path, _page: bytes) -> bytes:
        raise asyncio.CancelledError

    monkeypatch.setattr(pdf, "_print_page", cancelled)
    with pytest.raises(asyncio.CancelledError):
        html_to_pdf(PAGE)
    monkeypatch.setattr(pdf, "_print_page", lambda _edge, _page: FAKE_PDF)
    assert html_to_pdf(PAGE) == FAKE_PDF


def test_html_to_pdf_gives_its_place_back_after_a_timed_out_print(monkeypatch: pytest.MonkeyPatch) -> None:
    _gate_of(monkeypatch, 1, 0.05)

    def too_slow(_edge: Path, _page: bytes) -> bytes:
        run_print([sys.executable, "-c", "import time; time.sleep(60)"], 0.5)
        return FAKE_PDF

    monkeypatch.setattr(pdf, "_print_page", too_slow)
    with pytest.raises(UnavailableError, match="too long"):
        html_to_pdf(PAGE)
    monkeypatch.setattr(pdf, "_print_page", lambda _edge, _page: FAKE_PDF)
    assert html_to_pdf(PAGE) == FAKE_PDF


def test_a_missing_edge_needs_no_place(monkeypatch: pytest.MonkeyPatch) -> None:
    gate = PrintGate(1, 0.05)
    monkeypatch.setattr(pdf, "_gate", gate)
    monkeypatch.setattr(pdf, "EDGE_NAMES", ())
    monkeypatch.setattr(pdf, "EDGE_PATHS", ())
    with gate.slot(), pytest.raises(UnavailableError, match="Microsoft Edge") as error:
        html_to_pdf(PAGE)  # the only place is taken, and this still says "no Edge", not "busy"
    assert not isinstance(error.value, BusyError)


def test_a_page_that_prints_to_no_pdf_is_a_typed_error(monkeypatch: pytest.MonkeyPatch) -> None:
    _gate_of(monkeypatch, 1, 0.05)
    monkeypatch.setattr(pdf, "_print_page", lambda _edge, _page: b"not a pdf")
    with pytest.raises(UnavailableError, match="could not print"):
        html_to_pdf(PAGE)


# ---------------------------------------------------------------------------------------- run_print


def test_a_print_that_exits_cleanly_is_fine() -> None:
    run_print([sys.executable, "-c", "pass"], 30)


def test_a_print_that_exits_with_an_error_is_unavailable() -> None:
    with pytest.raises(UnavailableError, match="could not print"):
        run_print([sys.executable, "-c", "import sys; sys.exit(3)"], 30)


def test_a_program_that_cannot_start_is_unavailable(tmp_path: Path) -> None:
    with pytest.raises(UnavailableError, match="could not print"):
        run_print([str(tmp_path / "no-such-edge.exe")], 30)


_PARENT_WITH_A_CHILD = """
import os, subprocess, sys, time
child = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(120)"])
with open(sys.argv[1], "w") as f:
    f.write(f"{os.getpid()} {child.pid}")
time.sleep(120)
"""


def test_a_timed_out_print_leaves_no_process_of_its_tree_behind(tmp_path: Path) -> None:
    """Edge starts renderer, GPU and crash-handler processes. A timeout used to kill only the parent."""
    pids_file = tmp_path / "pids.txt"
    started = time.monotonic()
    with pytest.raises(UnavailableError, match="too long"):
        run_print([sys.executable, "-c", _PARENT_WITH_A_CHILD, str(pids_file)], 2.5)
    assert time.monotonic() - started < 30  # it did not wait for the sleeping child

    parent, child = (int(pid) for pid in pids_file.read_text().split())
    assert _wait_until_gone(parent, child) == [], "a process of the timed-out print is still running"


def test_an_interrupted_print_leaves_no_process_behind(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Cancelling (Ctrl+C here) while Edge runs must not leave it running."""
    pids_file = tmp_path / "pids.txt"
    real_wait = pdf.subprocess.Popen.wait
    waits: list[None] = []

    def interrupted(self: pdf.subprocess.Popen[bytes], timeout: float | None = None) -> int:
        if waits:  # the clean-up's own wait
            return real_wait(self, timeout)
        waits.append(None)
        end = time.monotonic() + 20
        while not pids_file.exists() and time.monotonic() < end:  # the tree is up before the interrupt
            time.sleep(0.05)
        raise KeyboardInterrupt

    monkeypatch.setattr(pdf.subprocess.Popen, "wait", interrupted)
    with pytest.raises(KeyboardInterrupt):
        run_print([sys.executable, "-c", _PARENT_WITH_A_CHILD, str(pids_file)], 60)

    parent, child = (int(pid) for pid in pids_file.read_text().split())
    assert _wait_until_gone(parent, child) == []

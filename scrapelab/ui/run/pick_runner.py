import logging
import threading
from typing import Final

from PySide6.QtCore import QObject, QThread

from scrapelab.core.crawl.cancel_flag import CancelFlag
from scrapelab.core.limits import RUNNER_STOP_TIMEOUT_SECONDS
from scrapelab.core.models import PickedPart
from scrapelab.core.pick.pick_service import PickService
from scrapelab.ui.run.run_signals import RunSignals
from scrapelab.ui.run.signal_observer import SignalObserver

LOGGER: Final[logging.Logger] = logging.getLogger(__name__)
MILLISECONDS_PER_SECOND: Final[int] = 1000
THREAD_EXIT_TIMEOUT_MS: Final[int] = round(RUNNER_STOP_TIMEOUT_SECONDS * MILLISECONDS_PER_SECOND)


class PickRunner(QThread):
    """Runs one pick at a time off the window's thread, as ``DownloadRunner`` runs a download.

    The runner is reusable: once a pick has ended, ``start_pick()`` starts the next one
    on the same object. The pick reports its robots.txt verdict and its log lines
    through the ``SignalObserver`` while it goes on, and ends with exactly one of
    ``RunSignals.pick_completed`` (the ``PickedPart``, or ``None`` when nothing was
    picked) or ``RunSignals.run_failed`` (the text of an unexpected error).

    Hand-over between threads: ``start_pick()`` and ``stop()`` are called on the window's
    thread, ``run()`` on the worker thread. The address, the pick's ``CancelFlag`` and
    the mark that a pick is going are read and written only while holding one
    ``threading.Lock``. They are set before ``QThread.start()`` and never replaced while
    the mark is set, so the worker reads the same values for the whole pick. The flag
    itself is thread-safe, which is what lets ``stop()`` reach a pick that is waiting
    for the user's click.

    At shutdown the owner calls ``stop()`` and then Qt's ``wait()`` with
    ``RUNNER_STOP_TIMEOUT_SECONDS`` in milliseconds before the runner is destroyed; the
    thread is never terminated.
    """

    def __init__(
        self,
        service: PickService,
        observer: SignalObserver,
        signals: RunSignals,
        parent: QObject | None = None,
    ) -> None:
        """Create a runner that is not running.

        Args:
            service: Runs each pick, opening Chrome's window.
            observer: Receives the verdict and log lines of each pick, on the worker thread.
            signals: Where the end of each pick is announced.
            parent: Qt parent object, or ``None``.
        """
        super().__init__(parent)
        self._service: Final[PickService] = service
        self._observer: Final[SignalObserver] = observer
        self._signals: Final[RunSignals] = signals
        self._lock: Final[threading.Lock] = threading.Lock()
        self._url: str = ""
        self._cancel: CancelFlag = CancelFlag()
        self._busy: bool = False

    def start_pick(self, url: str) -> None:
        """Start picking a part of one page on the worker thread and return at once.

        A fresh ``CancelFlag`` is made for each pick, so a ``stop()`` meant for an
        earlier one never stops this one. If the previous pick has already announced its
        end but its thread is still returning, this waits for that thread, at most
        ``RUNNER_STOP_TIMEOUT_SECONDS``.

        Args:
            url: Address of the page; the service checks it before Chrome loads it.

        Raises:
            ValueError: If the address is blank.
            RuntimeError: If a pick is still going, or the thread of the previous pick
                did not end in time.
        """
        address = url.strip()
        if not address:
            raise ValueError("a pick needs the address of a page")
        with self._lock:
            if self._busy:
                raise RuntimeError("a pick is still going; stop it or wait for its end")
            if self.isRunning() and not self.wait(THREAD_EXIT_TIMEOUT_MS):
                raise RuntimeError("the thread of the previous pick has not ended")
            self._url = address
            self._cancel = CancelFlag()
            self._busy = True
        self.start()

    def stop(self) -> None:
        """Ask the current pick to stop waiting for the user's click.

        Returns at once; the pick then ends with ``None``. Calling it when nothing is
        going, or more than once, changes nothing.
        """
        with self._lock:
            cancel = self._cancel
        cancel.cancel()

    def run(self) -> None:
        """Run the pick given to ``start_pick()`` and announce how it ended.

        This is the thread body: Qt calls it on the worker thread after ``start_pick()``.
        Emits ``pick_completed`` with the part or ``None``, or, when an error escapes the
        service (a programming error), logs it with its traceback and emits
        ``run_failed`` with its text instead.

        Raises:
            RuntimeError: If it is called on any thread other than the runner's own.
        """
        if not self.isCurrentThread():
            raise RuntimeError("run() is the thread body; call start_pick() instead")
        try:
            part = self._run_pick()
        except Exception as error:  # noqa: BLE001 - thread boundary: no caller can catch it
            LOGGER.exception("Picking a part of the page ended with an unexpected error.")
            self._end_pick()
            self._signals.run_failed.emit(f"{type(error).__name__}: {error}")
            return
        self._end_pick()
        self._signals.pick_completed.emit(part)

    def _run_pick(self) -> PickedPart | None:
        """Run the address and flag handed over by ``start_pick()``.

        Raises:
            RuntimeError: If the thread was started without ``start_pick()``.
        """
        with self._lock:
            url = self._url
            cancel = self._cancel
        if not url:
            raise RuntimeError("the thread was started without an address; use start_pick()")
        return self._service.pick(url, self._observer, cancel)

    def _end_pick(self) -> None:
        """Forget the address and mark the pick as ended."""
        with self._lock:
            self._url = ""
            self._busy = False

import logging
import threading
from typing import Final

from PySide6.QtCore import QObject, QThread

from scrapelab.core.crawl.cancel_flag import CancelFlag
from scrapelab.core.crawl.scrape_service import ScrapeService
from scrapelab.core.crawl.sign_in_gate import SignInGate
from scrapelab.core.errors import RunInProgressError
from scrapelab.core.limits import RUNNER_STOP_TIMEOUT_SECONDS
from scrapelab.core.models import ScrapeJob, ScrapeResult
from scrapelab.ui.run.run_signals import RunSignals
from scrapelab.ui.run.signal_observer import SignalObserver

LOGGER: Final[logging.Logger] = logging.getLogger(__name__)
MILLISECONDS_PER_SECOND: Final[int] = 1000
THREAD_EXIT_TIMEOUT_MS: Final[int] = round(RUNNER_STOP_TIMEOUT_SECONDS * MILLISECONDS_PER_SECOND)


class ScrapeRunner(QThread):
    """Runs one job at a time on a worker thread so the window stays responsive.

    The runner is reusable: once a run has ended, ``start_job()`` starts the next one on
    the same object. Each run reports through the ``SignalObserver`` while it goes on and
    ends with exactly one of ``RunSignals.run_completed`` (the ``ScrapeResult``, however
    the run ended) or ``RunSignals.run_failed`` (the text of an unexpected error).

    Hand-over between threads: ``start_job()`` and ``stop()`` are called on the window's
    thread, ``run()`` on the worker thread. The job, the run's ``CancelFlag`` and the mark
    that a run is going are read and written only while holding one ``threading.Lock``,
    so neither thread sees a half-made change. The job and the flag are set before
    ``QThread.start()`` and are never replaced while the mark is set, so the worker reads
    the same pair for the whole run. The flag itself is thread-safe, which is what lets
    ``stop()`` reach a run that is waiting out its politeness delay. Each run also gets its
    own ``SignInGate``, handed over the same way; ``continue_after_sign_in()`` opens it, and
    Stop ends a run waiting at it, since the gate looks at the run's flag while it waits.

    At shutdown the owner calls ``stop()`` and then Qt's ``wait()`` with
    ``RUNNER_STOP_TIMEOUT_SECONDS`` in milliseconds before the runner is destroyed; the
    thread is never terminated.
    """

    def __init__(
        self,
        service: ScrapeService,
        observer: SignalObserver,
        signals: RunSignals,
        parent: QObject | None = None,
    ) -> None:
        """Create a runner that is not running.

        Args:
            service: Runs each job.
            observer: Receives the reports of each run, on the worker thread.
            signals: Where the end of each run is announced.
            parent: Qt parent object, or ``None``.
        """
        super().__init__(parent)
        self._service: Final[ScrapeService] = service
        self._observer: Final[SignalObserver] = observer
        self._signals: Final[RunSignals] = signals
        self._lock: Final[threading.Lock] = threading.Lock()
        self._job: ScrapeJob | None = None
        self._cancel: CancelFlag = CancelFlag()
        self._gate: SignInGate = SignInGate()
        self._busy: bool = False

    def start_job(self, job: ScrapeJob) -> None:
        """Start running a job on the worker thread and return at once.

        A fresh ``CancelFlag`` is made for each run, so a ``stop()`` meant for an earlier
        run never stops this one. If the previous run has already announced its end but
        its thread is still returning, this waits for that thread, at most
        ``RUNNER_STOP_TIMEOUT_SECONDS``.

        Args:
            job: What the user asked for.

        Raises:
            RunInProgressError: If a run is still going, or the thread of the previous run
                did not end in time.
        """
        with self._lock:
            if self._busy:
                raise RunInProgressError("a run is still going; stop it or wait for its end")
            if self.isRunning() and not self.wait(THREAD_EXIT_TIMEOUT_MS):
                raise RunInProgressError("the thread of the previous run has not ended")
            self._job = job
            self._cancel = CancelFlag()
            self._gate = SignInGate()
            self._busy = True
        self.start()

    def stop(self) -> None:
        """Ask the current run to stop before its next page or during its delay.

        Returns at once; the run then ends with status ``CANCELLED``. Calling it when
        nothing is running, or more than once, changes nothing.
        """
        with self._lock:
            cancel = self._cancel
        cancel.cancel()

    def continue_after_sign_in(self) -> None:
        """Let the run that waits for the user to sign in go on.

        Returns at once. When no run is going, or the run does not sign in first, the call
        does nothing; the window offers Continue only once the run waits.
        """
        with self._lock:
            job = self._job
            if not self._busy or job is None or not job.sign_in_first:
                return
            gate = self._gate
        gate.open()

    def run(self) -> None:
        """Run the job given to ``start_job()`` and announce how it ended.

        This is the thread body: Qt calls it on the worker thread after ``start_job()``.
        Emits ``run_completed`` with the result, or, when an error that is not a
        ``ScraperError`` escapes the service (a programming error), logs it with its
        traceback and emits ``run_failed`` with its text instead.

        Raises:
            RuntimeError: If it is called on any thread other than the runner's own.
        """
        if not self.isCurrentThread():
            raise RuntimeError("run() is the thread body; call start_job() instead")
        try:
            result = self._run_job()
        except Exception as error:  # noqa: BLE001 - thread boundary: no caller can catch it
            LOGGER.exception("The run ended with an unexpected error.")
            self._end_run()
            self._signals.run_failed.emit(f"{type(error).__name__}: {error}")
            return
        self._end_run()
        self._signals.run_completed.emit(result)

    def _run_job(self) -> ScrapeResult:
        """Run the job and flag handed over by ``start_job()`` with the service.

        Raises:
            RuntimeError: If the thread was started without ``start_job()``.
        """
        with self._lock:
            job = self._job
            cancel = self._cancel
            gate = self._gate
        if job is None:
            raise RuntimeError("the thread was started without a job; use start_job()")
        return self._service.run(job, self._observer, cancel, gate)

    def _end_run(self) -> None:
        """Forget the job and mark the run as ended, so the next one may start."""
        with self._lock:
            self._job = None
            self._busy = False

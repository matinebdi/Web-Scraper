import logging
import threading
from typing import Final

from PySide6.QtCore import QObject, QThread

from scrapelab.core.crawl.cancel_flag import CancelFlag
from scrapelab.core.downloads.download_service import DownloadService
from scrapelab.core.limits import RUNNER_STOP_TIMEOUT_SECONDS
from scrapelab.core.models import Dataset, DownloadResult
from scrapelab.ui.run.run_signals import RunSignals
from scrapelab.ui.run.signal_observer import SignalObserver

LOGGER: Final[logging.Logger] = logging.getLogger(__name__)
MILLISECONDS_PER_SECOND: Final[int] = 1000
THREAD_EXIT_TIMEOUT_MS: Final[int] = round(RUNNER_STOP_TIMEOUT_SECONDS * MILLISECONDS_PER_SECOND)


class DownloadRunner(QThread):
    """Runs one file download at a time off the window's thread, as ``ScrapeRunner`` runs a job.

    The runner is reusable: once a download has ended, ``start_download()`` starts the
    next one on the same object. Each download reports its progress and its log lines
    through the ``SignalObserver`` while it goes on, and ends with exactly one of
    ``RunSignals.download_completed`` (the ``DownloadResult``, however it ended) or
    ``RunSignals.run_failed`` (the text of an unexpected error).

    Each download runs on the service it is given, or on the runner's own service when
    none is given; so the pictures fetched after a run can use a service with smaller
    limits than "Save files", on the same single thread.

    Hand-over between threads: ``start_download()`` and ``stop()`` are called on the
    window's thread, ``run()`` on the worker thread. The dataset, the column, the
    service, the download's ``CancelFlag`` and the mark that a download is going are
    read and written
    only while holding one ``threading.Lock``, so neither thread sees a half-made change.
    They are set before ``QThread.start()`` and never replaced while the mark is set, so
    the worker reads the same values for the whole download. The flag itself is
    thread-safe, which is what lets ``stop()`` reach a download that is waiting between
    two files.

    At shutdown the owner calls ``stop()`` and then Qt's ``wait()`` with
    ``RUNNER_STOP_TIMEOUT_SECONDS`` in milliseconds before the runner is destroyed; the
    thread is never terminated.
    """

    def __init__(
        self,
        service: DownloadService,
        observer: SignalObserver,
        signals: RunSignals,
        parent: QObject | None = None,
    ) -> None:
        """Create a runner that is not running.

        Args:
            service: Saves the files of each download that is given no other service.
            observer: Receives the progress and log lines of each download, on the
                worker thread.
            signals: Where the end of each download is announced.
            parent: Qt parent object, or ``None``.
        """
        super().__init__(parent)
        self._service: Final[DownloadService] = service
        self._observer: Final[SignalObserver] = observer
        self._signals: Final[RunSignals] = signals
        self._lock: Final[threading.Lock] = threading.Lock()
        self._dataset: Dataset | None = None
        self._column: str = ""
        self._current: DownloadService = service
        self._cancel: CancelFlag = CancelFlag()
        self._busy: bool = False

    def start_download(
        self, dataset: Dataset, column: str, service: DownloadService | None = None
    ) -> None:
        """Start saving the files of one column on the worker thread and return at once.

        A fresh ``CancelFlag`` is made for each download, so a ``stop()`` meant for an
        earlier one never stops this one. If the previous download has already announced
        its end but its thread is still returning, this waits for that thread, at most
        ``RUNNER_STOP_TIMEOUT_SECONDS``.

        Args:
            dataset: The dataset whose files are wanted.
            column: The column of the dataset that holds the addresses.
            service: Saves the files of this download, such as one with smaller limits;
                ``None`` means the runner's own service.

        Raises:
            ValueError: If the dataset has no column of that name.
            RuntimeError: If a download is still going, or the thread of the previous
                download did not end in time.
        """
        if column not in dataset.columns:
            raise ValueError(f"the dataset {dataset.name!r} has no column {column!r}")
        with self._lock:
            if self._busy:
                raise RuntimeError("a download is still going; stop it or wait for its end")
            if self.isRunning() and not self.wait(THREAD_EXIT_TIMEOUT_MS):
                raise RuntimeError("the thread of the previous download has not ended")
            self._dataset = dataset
            self._column = column
            self._current = self._service if service is None else service
            self._cancel = CancelFlag()
            self._busy = True
        self.start()

    def stop(self) -> None:
        """Ask the current download to stop before its next file or during its pause.

        Returns at once; the download then ends with its result marked as cancelled.
        Calling it when nothing is going, or more than once, changes nothing.
        """
        with self._lock:
            cancel = self._cancel
        cancel.cancel()

    def run(self) -> None:
        """Run the download given to ``start_download()`` and announce how it ended.

        This is the thread body: Qt calls it on the worker thread after
        ``start_download()``. Emits ``download_completed`` with the result, or, when an
        error escapes the service (a programming error), logs it with its traceback and
        emits ``run_failed`` with its text instead.

        Raises:
            RuntimeError: If it is called on any thread other than the runner's own.
        """
        if not self.isCurrentThread():
            raise RuntimeError("run() is the thread body; call start_download() instead")
        try:
            result = self._run_download()
        except Exception as error:  # noqa: BLE001 - thread boundary: no caller can catch it
            LOGGER.exception("Saving the files ended with an unexpected error.")
            self._end_download()
            self._signals.run_failed.emit(f"{type(error).__name__}: {error}")
            return
        self._end_download()
        self._signals.download_completed.emit(result)

    def _run_download(self) -> DownloadResult:
        """Run the dataset, column, service and flag handed over by ``start_download()``.

        Raises:
            RuntimeError: If the thread was started without ``start_download()``.
        """
        with self._lock:
            dataset = self._dataset
            column = self._column
            service = self._current
            cancel = self._cancel
        if dataset is None:
            raise RuntimeError("the thread was started without a dataset; use start_download()")
        return service.run(dataset, column, self._observer, cancel)

    def _end_download(self) -> None:
        """Forget the dataset and the service, and mark the download as ended."""
        with self._lock:
            self._dataset = None
            self._column = ""
            self._current = self._service
            self._busy = False

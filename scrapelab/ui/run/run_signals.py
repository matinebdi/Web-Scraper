from PySide6.QtCore import QObject, Signal


class RunSignals(QObject):
    """Declares the Qt signals a run emits, so they arrive on the window's thread.

    The object lives on the thread that created it, the window's thread. The run, or the
    download of a dataset's files, emits these signals from its worker thread; a receiver
    connected with ``Qt.ConnectionType.QueuedConnection`` is then called on the window's
    thread, where it may touch widgets. Every value carried is a frozen data class, so it
    can cross threads without being copied. A run, a download and a pick never go on at
    the same time, so a receiver knows from what it started which of them a signal
    belongs to.

    Attributes:
        log_added: Emitted with a ``LogEntry`` for each line of the activity log.
        progress_changed: Emitted with the page number now being worked on, starting at 1,
            and the most pages the run may scrape; during a download, with the file
            number now being saved, starting at 1, and the number of files to save.
        robots_checked: Emitted with the ``RobotsVerdict`` for each address robots.txt was
            asked about.
        frame_captured: Emitted with each ``PreviewFrame`` of the hidden browser as soon as
            it is taken.
        page_scraped: Emitted with a ``FetchedPage`` and the ``tuple[Dataset, ...]``
            extracted from that page alone, before merging.
        run_completed: Emitted once with the ``ScrapeResult`` when a run ends, however it
            ended (completed, page limit, cancelled, blocked or failed).
        run_failed: Emitted once, instead of ``run_completed`` or ``download_completed``,
            with the text of an unexpected error that ended the run or the download (a
            programming error, never a ``ScraperError``).
        download_completed: Emitted once with the ``DownloadResult`` when a download of a
            dataset's files ends, however it ended (saved, stopped or nothing saved).
        sign_in_requested: Emitted with the address when the run waits for the user to
            sign in there in Chrome's window.
        pick_completed: Emitted once with the ``PickedPart`` the user clicked when a pick
            ends, or with ``None`` when nothing was picked (refused address, Stop, time
            up, window closed or browser failure).
    """

    log_added = Signal(object)
    progress_changed = Signal(int, int)
    robots_checked = Signal(object)
    frame_captured = Signal(object)
    page_scraped = Signal(object, object)
    run_completed = Signal(object)
    run_failed = Signal(str)
    download_completed = Signal(object)
    sign_in_requested = Signal(str)
    pick_completed = Signal(object)

    def __init__(self, parent: QObject | None = None) -> None:
        """Create the signals of one window.

        Args:
            parent: Qt parent object, or ``None``.
        """
        super().__init__(parent)

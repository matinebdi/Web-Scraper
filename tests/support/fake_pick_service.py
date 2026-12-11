from datetime import datetime
from typing import Final

import requests

from scrapelab.core.crawl.cancel_flag import CancelFlag
from scrapelab.core.crawl.crawl_observer import CrawlObserver
from scrapelab.core.models import LogEntry, LogLevel, PickedPart
from scrapelab.core.pick.pick_service import PickService
from tests.support.fake_driver_factory import FakeDriverFactory

HOLD_SECONDS: Final[float] = 30.0
PICK_BUG_TEXT: Final[str] = "a bug in the pick"
OPENED_LINE: Final[str] = "Chrome opened {url}: click the part you want."
STOPPED_LINE: Final[str] = "Nothing was picked: the pick was stopped."
NOTHING_LINE: Final[str] = "Nothing was picked."


class FakePickService(PickService):
    """A pick service that starts no browser and contacts no one, for the window's tests.

    ``pick`` records the address, logs one line, then, when ``hold`` is set, waits for the
    cancel flag, and gives the prepared ``part``; a stopped pick gives ``None``. Its last
    log line says how it ended, as the real service's does.

    Attributes:
        part: What each pick gives when it is not stopped; ``None`` means nothing was
            picked.
        hold: Whether ``pick`` waits, after its first line, until it is stopped (at most
            ``HOLD_SECONDS``), so a test can look at a pick that is going on.
        failures_left: How many of the next calls of ``pick`` raise a ``KeyError``, like a
            programming error escaping the real service.
        calls: The address of every call of ``pick``, in order.
    """

    def __init__(self, session: requests.Session) -> None:
        """Create a service that has not been asked anything yet.

        Args:
            session: Passed on to the real class; never used.
        """
        super().__init__(session, FakeDriverFactory(None, show_window=True))
        self.part: PickedPart | None = None
        self.hold: bool = False
        self.failures_left: int = 0
        self.calls: list[str] = []

    def pick(self, url: str, observer: CrawlObserver, cancel: CancelFlag) -> PickedPart | None:
        """Give the prepared part, or ``None`` once stopped.

        Args:
            url: Address of the page; recorded.
            observer: Given one log line at the start and one at the end.
            cancel: Ends the wait when ``hold`` is set; the pick then gives ``None``.

        Returns:
            The prepared ``part``, or ``None`` when the pick was stopped.

        Raises:
            KeyError: While ``failures_left`` is above zero.
        """
        self.calls.append(url)
        if self.failures_left > 0:
            self.failures_left -= 1
            raise KeyError(PICK_BUG_TEXT)
        self._tell(observer, OPENED_LINE.format(url=url))
        if self.hold:
            cancel.wait(HOLD_SECONDS)
        if cancel.is_cancelled:
            self._tell(observer, STOPPED_LINE)
            return None
        if self.part is None:
            self._tell(observer, NOTHING_LINE)
        return self.part

    @staticmethod
    def _tell(observer: CrawlObserver, message: str) -> None:
        """Give the observer one line of the pick."""
        now = datetime.now().astimezone()
        observer.log(LogEntry(now, LogLevel.INFO, message))

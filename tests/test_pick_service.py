import json
from typing import Final

import pytest
import requests
from scrapelab.core.crawl.cancel_flag import CancelFlag
from scrapelab.core.limits import PICK_TIMEOUT_SECONDS
from scrapelab.core.models import FieldSpec, LogLevel, PickedPart
from scrapelab.core.pick.pick_service import PickService
from selenium.common.exceptions import NoSuchWindowException, WebDriverException

from tests.support.fake_driver_factory import FakeDriverFactory
from tests.support.fake_pick_driver import FakePickDriver
from tests.support.recording_observer import RecordingObserver
from tests.support.robots_mode import RobotsMode
from tests.support.sample_site import SampleSite

SHORT_TIMEOUT_SECONDS: Final[float] = 0.5
LISTING_PATH: Final[str] = "/listing/page-1.html"
PICKED_ANSWER: Final[dict[str, str]] = {
    "answer": json.dumps(
        {
            "selector": "article.card",
            "count": 4,
            "fields": [{"name": "text", "selector": ":scope", "attribute": ""}],
        }
    )
}


class StopOnPollDriver(FakePickDriver):
    """A picking browser stand-in that presses Stop at its first poll, as the user would."""

    def __init__(self, cancel: CancelFlag) -> None:
        """Create the stand-in.

        Args:
            cancel: The flag raised at the first poll.
        """
        super().__init__()
        self._cancel: Final[CancelFlag] = cancel

    def execute_script(self, script: str, *args: object) -> object:
        """Raise the stop flag, then answer as ``FakePickDriver`` does.

        Args:
            script: The JavaScript the caller would run.
            *args: Its arguments.

        Returns:
            What ``FakePickDriver`` answers.
        """
        self._cancel.cancel()
        return super().execute_script(script, *args)


class TestPickServiceSetUp:
    """What PickService accepts when it is created."""

    def test_hidden_chrome_is_refused(self, http_session: requests.Session) -> None:
        """Picking needs a window the user can click in."""
        with pytest.raises(ValueError, match="window"):
            PickService(http_session, FakeDriverFactory(None, show_window=False))

    @pytest.mark.parametrize("seconds", [0.0, -1.0, PICK_TIMEOUT_SECONDS + 1, float("nan")])
    def test_timeout_out_of_range_is_refused(
        self, http_session: requests.Session, seconds: float
    ) -> None:
        """The wait is bounded by ``PICK_TIMEOUT_SECONDS`` and must be positive."""
        with pytest.raises(ValueError, match="timeout_seconds"):
            PickService(http_session, FakeDriverFactory(None, show_window=True), seconds)


class TestPickService:
    """How one pick ends, with a fake Chrome on the local sample site."""

    def _service(
        self, session: requests.Session, driver: FakePickDriver | None
    ) -> PickService:
        """A pick service with a fake Chrome that has a window and a short timeout.

        Args:
            session: HTTP session robots.txt is read with.
            driver: The fake browser; None for a machine without Chrome.

        Returns:
            The service.
        """
        factory = FakeDriverFactory(driver, show_window=True)
        return PickService(session, factory, timeout_seconds=SHORT_TIMEOUT_SECONDS)

    def test_success_gives_the_part_and_quits_chrome(
        self, sample_site: SampleSite, http_session: requests.Session
    ) -> None:
        """The clicked part comes back with the page address; Chrome is quit."""
        url = sample_site.url(LISTING_PATH)
        driver = FakePickDriver(replies=({"waiting": True}, PICKED_ANSWER))
        observer = RecordingObserver()
        part = self._service(http_session, driver).pick(url, observer, CancelFlag())
        assert part == PickedPart(url, "article.card", (FieldSpec("text", ":scope", ""),), 4)
        assert driver.visited == (url,)
        assert (driver.arm_count, driver.poll_count, driver.quit_count) == (1, 2, 1)
        assert [verdict.allowed for verdict in observer.verdicts] == [True]
        assert observer.frames == ()
        assert observer.messages == (
            f"Chrome is open on {url}: click the part of the page you want.",
            "Picked article.card: it matches 4 parts of the page.",
        )

    def test_refused_address_never_starts_chrome(self, http_session: requests.Session) -> None:
        """An address the policy refuses ends the pick before anything is requested."""
        factory = FakeDriverFactory(FakePickDriver(), show_window=True)
        observer = RecordingObserver()
        part = PickService(http_session, factory).pick("ftp://example.com/", observer, CancelFlag())
        assert part is None
        assert factory.create_count == 0
        assert observer.messages_at(LogLevel.ERROR)[0].startswith("Nothing was picked: ")

    def test_robots_disallow_never_starts_chrome(
        self, sample_site: SampleSite, http_session: requests.Session
    ) -> None:
        """A page robots.txt refuses is reported with its verdict and never loaded."""
        driver = FakePickDriver()
        observer = RecordingObserver()
        url = sample_site.url("/private/staff.html")
        assert self._service(http_session, driver).pick(url, observer, CancelFlag()) is None
        assert driver.visited == ()
        assert [verdict.allowed for verdict in observer.verdicts] == [False]
        assert observer.messages == (f"Nothing was picked: robots.txt does not allow {url}.",)

    def test_unreadable_robots_never_starts_chrome(
        self, sample_site: SampleSite, http_session: requests.Session
    ) -> None:
        """A robots.txt that cannot be read counts as a refusal."""
        sample_site.set_robots_mode(RobotsMode.SERVER_ERROR)
        driver = FakePickDriver()
        observer = RecordingObserver()
        part = self._service(http_session, driver).pick(
            sample_site.url(LISTING_PATH), observer, CancelFlag()
        )
        assert part is None
        assert driver.visited == ()
        assert observer.messages_at(LogLevel.ERROR)[0].startswith("Nothing was picked: ")

    def test_stop_ends_the_wait(
        self, sample_site: SampleSite, http_session: requests.Session
    ) -> None:
        """Stop pressed while waiting ends the pick with nothing, and Chrome is quit."""
        cancel = CancelFlag()
        driver = StopOnPollDriver(cancel)
        observer = RecordingObserver()
        assert self._service(http_session, driver).pick(
            sample_site.url(LISTING_PATH), observer, cancel
        ) is None
        assert driver.quit_count == 1
        assert observer.messages[-1] == "Nothing was picked: the pick was stopped."

    def test_time_up_ends_the_wait(
        self, sample_site: SampleSite, http_session: requests.Session
    ) -> None:
        """No click within the timeout ends the pick with nothing, and Chrome is quit."""
        driver = FakePickDriver()
        observer = RecordingObserver()
        part = self._service(http_session, driver).pick(
            sample_site.url(LISTING_PATH), observer, CancelFlag()
        )
        assert part is None
        assert driver.poll_count >= 2
        assert driver.quit_count == 1
        assert observer.messages_at(LogLevel.WARNING) == (
            f"Nothing was picked: no part was clicked within {SHORT_TIMEOUT_SECONDS:g} seconds.",
        )

    def test_closed_window_ends_the_pick(
        self, sample_site: SampleSite, http_session: requests.Session
    ) -> None:
        """Closing Chrome's window ends the pick with a plain message."""
        closed = NoSuchWindowException("no such window: target window already closed")
        driver = FakePickDriver(replies=(closed,))
        observer = RecordingObserver()
        part = self._service(http_session, driver).pick(
            sample_site.url(LISTING_PATH), observer, CancelFlag()
        )
        assert part is None
        assert driver.quit_count == 1
        assert observer.messages[-1] == "Nothing was picked: the Chrome window was closed."
        assert observer.entries[-1].level is LogLevel.WARNING

    def test_failing_chrome_ends_the_pick(
        self, sample_site: SampleSite, http_session: requests.Session
    ) -> None:
        """A browser that fails ends the pick as an error, never as an exception."""
        driver = FakePickDriver(replies=(WebDriverException("crashed"),))
        observer = RecordingObserver()
        url = sample_site.url(LISTING_PATH)
        assert self._service(http_session, driver).pick(url, observer, CancelFlag()) is None
        assert driver.quit_count == 1
        assert observer.messages_at(LogLevel.ERROR) == (
            f"Nothing was picked: Chrome failed while picking on {url}: crashed.",
        )

    def test_missing_chrome_ends_the_pick(
        self, sample_site: SampleSite, http_session: requests.Session
    ) -> None:
        """A machine without Chrome gets a log line, not an exception."""
        observer = RecordingObserver()
        part = self._service(http_session, None).pick(
            sample_site.url(LISTING_PATH), observer, CancelFlag()
        )
        assert part is None
        assert observer.messages[-1] == "Nothing was picked: Chrome is not installed (fake)."

    def test_page_that_leaves_the_site_is_not_picked(
        self, sample_site: SampleSite, http_session: requests.Session
    ) -> None:
        """A page that moves to another host while waiting is refused before any poll."""
        url = sample_site.url(LISTING_PATH)
        away = sample_site.other_host_url(LISTING_PATH)
        driver = FakePickDriver(replies=(PICKED_ANSWER,), moved_to=away)
        observer = RecordingObserver()
        assert self._service(http_session, driver).pick(url, observer, CancelFlag()) is None
        assert driver.poll_count == 0
        assert observer.messages_at(LogLevel.ERROR)[0].startswith("Nothing was picked: ")

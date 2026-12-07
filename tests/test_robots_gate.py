import math
import threading
import time
from typing import Final

import pytest
import requests

from scrapelab.core.crawl.cancel_flag import CancelFlag
from scrapelab.core.errors import RobotsUnavailableError, RunCancelledError, UrlNotAllowedError
from scrapelab.core.policy.robots_gate import RobotsGate
from scrapelab.core.policy.robots_rule_finder import RobotsRuleFinder
from scrapelab.core.policy.url_policy import UrlPolicy
from scrapelab.core.sources.request_guard import WATCHER_THREAD_NAME
from tests.support.robots_mode import RobotsMode
from tests.support.sample_site import SampleSite
from tests.support.trickle_mode import TrickleMode
from tests.support.trickle_server import TrickleServer

ROBOTS_PATH: Final[str] = "/robots.txt"
QUICK_DELAY_SECONDS: Final[float] = 0.2
UNREACHABLE_START_URL: Final[str] = "http://0.0.0.0:9/index.html"
MOVED_ROBOTS_PATH: Final[str] = "/robots-moved.txt"
SHORT_TOTAL_SECONDS: Final[float] = 0.5
TRICKLE_SECONDS: Final[float] = 3.0
PROMPT_END_SECONDS: Final[float] = 2.0
GUARD_TIMEOUT_SECONDS: Final[float] = 1.0
GUARD_SLACK_SECONDS: Final[float] = 1.0
STOP_AFTER_SECONDS: Final[float] = 0.3
HANGUP_WAIT_SECONDS: Final[float] = 2.0
LONG_TIMEOUT_SECONDS: Final[float] = 30.0


class TestRobotsGate:
    """Behaviour of RobotsGate against the local sample site."""

    def test_disallowed_page_is_refused_and_never_requested(
        self, sample_site: SampleSite, http_session: requests.Session
    ) -> None:
        """The staff page is refused with its rule, and only robots.txt was requested."""
        gate = self._gate(sample_site, http_session)
        verdict = gate.check(sample_site.url("/private/staff.html"))
        assert not verdict.allowed
        assert verdict.url == sample_site.url("/private/staff.html")
        assert verdict.robots_url == sample_site.url(ROBOTS_PATH)
        assert verdict.rule == "User-agent: *\nDisallow: /private/"
        assert sample_site.hits == (ROBOTS_PATH,)

    def test_allow_exception_is_allowed_with_its_rule(
        self, sample_site: SampleSite, http_session: requests.Session
    ) -> None:
        """The open page inside the disallowed folder is allowed by its ``Allow`` line."""
        verdict = self._gate(sample_site, http_session).check(sample_site.url("/private/open.html"))
        assert verdict.allowed
        assert verdict.rule == "User-agent: *\nAllow: /private/open.html"

    def test_page_no_rule_covers_is_allowed_without_a_rule(
        self, sample_site: SampleSite, http_session: requests.Session
    ) -> None:
        """A page no rule matches is allowed and shows no rule."""
        gate = self._gate(sample_site, http_session)
        verdict = gate.check(sample_site.url("/listing/page-1.html"))
        assert verdict.allowed
        assert verdict.rule == ""

    def test_robots_is_downloaded_once_for_many_checks(
        self, sample_site: SampleSite, http_session: requests.Session
    ) -> None:
        """Several checks in one run read robots.txt a single time."""
        gate = self._gate(sample_site, http_session)
        answers = [
            gate.check(sample_site.url(path)).allowed
            for path in ("/index.html", "/private/staff.html", "/private/open.html", "/tables.html")
        ]
        assert answers == [True, False, True, True]
        assert sample_site.hits == (ROBOTS_PATH,)

    def test_address_refused_by_the_policy_downloads_nothing(
        self, sample_site: SampleSite, http_session: requests.Session
    ) -> None:
        """An address on another host is refused before robots.txt is even read."""
        gate = self._gate(sample_site, http_session)
        with pytest.raises(UrlNotAllowedError):
            gate.check(sample_site.other_host_url("/index.html"))
        assert sample_site.hits == ()

    def test_missing_robots_allows_everything_and_is_kept(
        self, sample_site: SampleSite, http_session: requests.Session
    ) -> None:
        """A 404 for robots.txt allows every address, and is not asked for again."""
        sample_site.set_robots_mode(RobotsMode.MISSING)
        gate = self._gate(sample_site, http_session)
        staff = gate.check(sample_site.url("/private/staff.html"))
        home = gate.check(sample_site.url("/index.html"))
        assert staff.allowed and home.allowed
        assert staff.rule == home.rule == ""
        assert staff.robots_url == sample_site.url(ROBOTS_PATH)
        assert sample_site.hits == (ROBOTS_PATH,)

    def test_server_error_raises_and_is_not_kept(
        self, sample_site: SampleSite, http_session: requests.Session
    ) -> None:
        """A 503 refuses the check, and the next check downloads robots.txt again."""
        sample_site.set_robots_mode(RobotsMode.SERVER_ERROR)
        gate = self._gate(sample_site, http_session)
        with pytest.raises(RobotsUnavailableError, match="503"):
            gate.check(sample_site.url("/private/staff.html"))
        sample_site.set_robots_mode(RobotsMode.FILE)
        verdict = gate.check(sample_site.url("/private/staff.html"))
        assert not verdict.allowed
        assert sample_site.hits == (ROBOTS_PATH, ROBOTS_PATH)

    def test_server_error_never_turns_into_allowed(
        self, sample_site: SampleSite, http_session: requests.Session
    ) -> None:
        """Every check raises while the server keeps failing; none is answered as allowed."""
        sample_site.set_robots_mode(RobotsMode.SERVER_ERROR)
        gate = self._gate(sample_site, http_session)
        for path in ("/index.html", "/index.html"):
            with pytest.raises(RobotsUnavailableError):
                gate.check(sample_site.url(path))
        assert sample_site.hits == (ROBOTS_PATH, ROBOTS_PATH)

    def test_slow_robots_is_waited_for(
        self, sample_site: SampleSite, http_session: requests.Session
    ) -> None:
        """A robots.txt that arrives late, within the timeout, still decides."""
        sample_site.set_robots_mode(RobotsMode.SLOW, delay_seconds=QUICK_DELAY_SECONDS)
        gate = self._gate(sample_site, http_session)
        verdict = gate.check(sample_site.url("/private/staff.html"))
        assert not verdict.allowed
        assert verdict.rule == "User-agent: *\nDisallow: /private/"

    def test_connection_failure_raises_with_its_cause(self, http_session: requests.Session) -> None:
        """A host that cannot be reached makes robots.txt unavailable, keeping the cause."""
        policy = UrlPolicy(UNREACHABLE_START_URL)
        gate = RobotsGate(http_session, policy, RobotsRuleFinder())
        with pytest.raises(RobotsUnavailableError) as caught:
            gate.check(UNREACHABLE_START_URL)
        assert isinstance(caught.value.__cause__, requests.ConnectionError)

    def test_redirected_robots_is_read_from_where_it_moved(
        self, sample_site: SampleSite, http_session: requests.Session
    ) -> None:
        """A 302 for robots.txt is followed; the moved file decides and is named in the verdict."""
        sample_site.set_robots_mode(RobotsMode.REDIRECT)
        gate = self._gate(sample_site, http_session)
        listing = gate.check(sample_site.url("/listing/page-1.html"))
        staff = gate.check(sample_site.url("/private/staff.html"))
        assert not listing.allowed
        assert listing.rule == "User-agent: *\nDisallow: /listing/"
        assert listing.robots_url == sample_site.url(MOVED_ROBOTS_PATH)
        assert staff.allowed
        assert sample_site.hits == (ROBOTS_PATH, MOVED_ROBOTS_PATH)

    def test_robots_redirected_to_another_host_is_unavailable(
        self, sample_site: SampleSite, http_session: requests.Session
    ) -> None:
        """A redirect off the site is refused unrequested, so nothing may be requested."""
        sample_site.set_robots_mode(RobotsMode.REDIRECT_OUTSIDE)
        gate = self._gate(sample_site, http_session)
        with pytest.raises(RobotsUnavailableError, match="refused address") as caught:
            gate.check(sample_site.url("/index.html"))
        assert isinstance(caught.value.__cause__, UrlNotAllowedError)
        assert sample_site.hits == (ROBOTS_PATH,)

    def test_too_many_requests_is_unavailable_not_missing(
        self, sample_site: SampleSite, http_session: requests.Session
    ) -> None:
        """A 429 is not "no robots.txt": the check is refused, and it is asked for again."""
        sample_site.set_robots_mode(RobotsMode.TOO_MANY_REQUESTS)
        gate = self._gate(sample_site, http_session)
        with pytest.raises(RobotsUnavailableError, match="429"):
            gate.check(sample_site.url("/index.html"))
        sample_site.set_robots_mode(RobotsMode.FILE)
        assert not gate.check(sample_site.url("/private/staff.html")).allowed
        assert sample_site.hits == (ROBOTS_PATH, ROBOTS_PATH)

    def test_oversized_robots_is_cut_after_its_last_whole_line(
        self, sample_site: SampleSite, http_session: requests.Session
    ) -> None:
        """Rules within ``MAX_ROBOTS_BYTES`` count; a line cut by the limit and later ones don't."""
        sample_site.set_robots_mode(RobotsMode.OVERSIZED)
        gate = self._gate(sample_site, http_session)
        staff = gate.check(sample_site.url("/private/staff.html"))
        home = gate.check(sample_site.url("/index.html"))
        listing = gate.check(sample_site.url("/listing/page-1.html"))
        assert not staff.allowed
        assert staff.rule == "User-agent: *\nDisallow: /private/"
        assert home.allowed
        assert home.rule == ""
        assert listing.allowed
        assert sample_site.hits == (ROBOTS_PATH,)

    def test_robots_sent_too_slowly_in_all_is_unavailable(
        self, sample_site: SampleSite, http_session: requests.Session
    ) -> None:
        """Pieces that each come quickly but add up past the timeout make robots.txt unavailable."""
        sample_site.set_robots_mode(RobotsMode.TRICKLE)
        sample_site.set_trickle_seconds(TRICKLE_SECONDS)
        policy = UrlPolicy(sample_site.url("/index.html"))
        gate = RobotsGate(
            http_session, policy, RobotsRuleFinder(), timeout_seconds=SHORT_TOTAL_SECONDS
        )
        started = time.monotonic()
        with pytest.raises(RobotsUnavailableError, match="longer than"):
            gate.check(sample_site.url("/index.html"))
        assert time.monotonic() - started < PROMPT_END_SECONDS

    def test_robots_trickling_within_the_timeout_decides(
        self, sample_site: SampleSite, http_session: requests.Session
    ) -> None:
        """A file that trickles in within the total time is read whole and decides."""
        sample_site.set_robots_mode(RobotsMode.TRICKLE)
        sample_site.set_trickle_seconds(QUICK_DELAY_SECONDS)
        gate = self._gate(sample_site, http_session)
        verdict = gate.check(sample_site.url("/private/staff.html"))
        assert not verdict.allowed

    @pytest.mark.parametrize("timeout", [0.0, -1.0, math.inf, math.nan])
    def test_timeout_must_be_positive_and_finite(
        self, http_session: requests.Session, timeout: float
    ) -> None:
        """A total time that is not a positive finite number is refused."""
        policy = UrlPolicy("https://example.com/")
        with pytest.raises(ValueError, match="timeout_seconds"):
            RobotsGate(http_session, policy, RobotsRuleFinder(), timeout_seconds=timeout)

    def _gate(self, site: SampleSite, session: requests.Session) -> RobotsGate:
        """Build a gate for a run that starts on the sample site's home page."""
        return RobotsGate(session, UrlPolicy(site.url("/index.html")), RobotsRuleFinder())


class TestRobotsGateWording:
    """How RobotsGate words an error status of robots.txt (W2)."""

    @pytest.mark.parametrize(
        ("mode", "wording"),
        [
            (RobotsMode.SERVER_ERROR, "503 Service Unavailable: the site has a problem of its own"),
            (
                RobotsMode.TOO_MANY_REQUESTS,
                "429 Too Many Requests: the site says it is receiving too many requests",
            ),
        ],
    )
    def test_error_status_is_worded_with_its_meaning(
        self,
        sample_site: SampleSite,
        http_session: requests.Session,
        mode: RobotsMode,
        wording: str,
    ) -> None:
        """The status code stays in the message, followed by what it means."""
        sample_site.set_robots_mode(mode)
        gate = RobotsGate(
            http_session, UrlPolicy(sample_site.url("/index.html")), RobotsRuleFinder()
        )
        with pytest.raises(RobotsUnavailableError) as caught:
            gate.check(sample_site.url("/index.html"))
        assert f"{sample_site.url(ROBOTS_PATH)} answered {wording}" in str(caught.value)

    def test_unreachable_site_is_worded_plainly(self, http_session: requests.Session) -> None:
        """A site that cannot be reached says so, without the library's technical text."""
        gate = RobotsGate(http_session, UrlPolicy(UNREACHABLE_START_URL), RobotsRuleFinder())
        with pytest.raises(RobotsUnavailableError) as caught:
            gate.check(UNREACHABLE_START_URL)
        assert "could not connect to 0.0.0.0:9; the site is not reachable" in str(caught.value)


class TestRobotsGateGuard:
    """The deadline and Stop cover the whole robots.txt request, headers included (H2)."""

    @pytest.mark.parametrize("mode", list(TrickleMode))
    def test_deadline_ends_every_slow_answer(
        self, trickle_server: TrickleServer, http_session: requests.Session, mode: TrickleMode
    ) -> None:
        """Whatever the server trickles, robots.txt is unavailable soon after the deadline."""
        trickle_server.set_mode(mode)
        gate = self._gate(trickle_server, http_session, CancelFlag(), GUARD_TIMEOUT_SECONDS)
        started = time.monotonic()
        with pytest.raises(RobotsUnavailableError, match="longer than"):
            gate.check(trickle_server.url("/index.html"))
        elapsed = time.monotonic() - started
        assert GUARD_TIMEOUT_SECONDS * 0.9 <= elapsed < GUARD_TIMEOUT_SECONDS + GUARD_SLACK_SECONDS
        self._assert_closed_and_unwatched(trickle_server)

    @pytest.mark.parametrize("mode", list(TrickleMode))
    def test_stop_ends_every_slow_answer(
        self, trickle_server: TrickleServer, http_session: requests.Session, mode: TrickleMode
    ) -> None:
        """Stop during any phase of the answer ends the check as cancelled within a second."""
        trickle_server.set_mode(mode)
        cancel = CancelFlag()
        gate = self._gate(trickle_server, http_session, cancel, LONG_TIMEOUT_SECONDS)
        timer = threading.Timer(STOP_AFTER_SECONDS, cancel.cancel)
        started = time.monotonic()
        timer.start()
        try:
            with pytest.raises(RunCancelledError):
                gate.check(trickle_server.url("/index.html"))
        finally:
            timer.cancel()
        assert time.monotonic() - started < STOP_AFTER_SECONDS + GUARD_SLACK_SECONDS
        self._assert_closed_and_unwatched(trickle_server)

    def test_raised_flag_downloads_nothing(
        self, trickle_server: TrickleServer, http_session: requests.Session
    ) -> None:
        """A flag raised before the first check ends it at once, with nothing requested."""
        cancel = CancelFlag()
        cancel.cancel()
        gate = self._gate(trickle_server, http_session, cancel, LONG_TIMEOUT_SECONDS)
        with pytest.raises(RunCancelledError):
            gate.check(trickle_server.url("/index.html"))
        assert trickle_server.request_lines == ()

    def _assert_closed_and_unwatched(self, server: TrickleServer) -> None:
        """The client hung up on the server, and no guard thread is left running."""
        assert server.wait_for_hangups(1, HANGUP_WAIT_SECONDS)
        names = {thread.name for thread in threading.enumerate()}
        assert WATCHER_THREAD_NAME not in names

    def _gate(
        self,
        server: TrickleServer,
        session: requests.Session,
        cancel: CancelFlag,
        timeout_seconds: float,
    ) -> RobotsGate:
        """A gate for a run on the trickle server."""
        policy = UrlPolicy(server.url("/index.html"))
        return RobotsGate(session, policy, RobotsRuleFinder(), cancel, timeout_seconds)

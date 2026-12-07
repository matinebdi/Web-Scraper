import math
import threading
import time
from typing import Final

import pytest
import requests

from scrapelab.core.crawl.cancel_flag import CancelFlag
from scrapelab.core.errors import (
    DataLimitError,
    FetchError,
    RobotsDisallowedError,
    RunCancelledError,
    UrlNotAllowedError,
)
from scrapelab.core.limits import MAX_REDIRECTS, MAX_RESPONSE_BYTES, REQUEST_TIMEOUT_SECONDS
from scrapelab.core.policy.robots_gate import RobotsGate
from scrapelab.core.policy.robots_rule_finder import RobotsRuleFinder
from scrapelab.core.policy.url_policy import UrlPolicy
from scrapelab.core.sources.http_page_source import HttpPageSource
from scrapelab.core.sources.request_guard import WATCHER_THREAD_NAME
from tests.support.sample_site import SampleSite
from tests.support.sample_site_handler import UNREADABLE_REDIRECTS, UNUSABLE_CHARSETS
from tests.support.trickle_mode import TrickleMode
from tests.support.trickle_server import TrickleServer

HOME_PATH: Final[str] = "/index.html"
ROBOTS_PATH: Final[str] = "/robots.txt"
STAFF_PATH: Final[str] = "/private/staff.html"
SHORT_TIMEOUT_SECONDS: Final[float] = 0.2
SLOW_ANSWER_SECONDS: Final[float] = 0.6
QUICK_ANSWER_SECONDS: Final[float] = 0.05
UNREACHABLE_URL: Final[str] = "http://0.0.0.0:9/index.html"
TOTAL_TIMEOUT_SECONDS: Final[float] = 0.5
LONG_TRICKLE_SECONDS: Final[float] = 3.0
SHORT_TRICKLE_SECONDS: Final[float] = 0.3
CANCEL_AFTER_SECONDS: Final[float] = 0.3
PROMPT_END_SECONDS: Final[float] = 2.0
LOOKS_BEFORE_CANCELLING: Final[int] = 1
GUARD_TIMEOUT_SECONDS: Final[float] = 1.0
GUARD_SLACK_SECONDS: Final[float] = 1.0
STOP_AFTER_SECONDS: Final[float] = 0.3
HANGUP_WAIT_SECONDS: Final[float] = 2.0
CHARSET_TEXT: Final[str] = "<p>Café £5 €9</p>"
REFUSED_MEANING: Final[str] = "the site refused the request, as many sites do for automated"
STATUS_WORDING: Final[tuple[tuple[str, str], ...]] = (
    ("/error/401", f"answered 401 Unauthorized: {REFUSED_MEANING}"),
    ("/error/403", f"answered 403 Forbidden: {REFUSED_MEANING}"),
    ("/missing", "answered 404 Not Found: the page does not exist"),
    ("/error/410", "answered 410 Gone: the page does not exist any more"),
    (
        "/error/429",
        "answered 429 Too Many Requests: the site says it is receiving too many "
        "requests; try again later with a longer delay between pages",
    ),
    ("/error/503", "answered 503 Service Unavailable: the site has a problem of its own"),
)


class CancelledOnSecondLook(CancelFlag):
    """A stop flag that reads as raised from its second look on.

    It stands for a user pressing Stop right after the first request of a redirect chain
    was sent, without depending on timing.
    """

    def __init__(self) -> None:
        """Create a flag that has not been looked at yet."""
        super().__init__()
        self._looks: int = 0

    @property
    def is_cancelled(self) -> bool:
        """Whether a stop was requested: False on the first look, True afterwards."""
        self._looks += 1
        return self._looks > LOOKS_BEFORE_CANCELLING


class TestHttpPageSource:
    """Behaviour of HttpPageSource against the local sample site."""

    def test_page_is_downloaded_and_decoded(
        self, sample_site: SampleSite, http_session: requests.Session
    ) -> None:
        """The home page arrives whole, with its non-ASCII text decoded from UTF-8."""
        page = self._open_source(sample_site, http_session).fetch(sample_site.url(HOME_PATH), 3)
        assert page.url == sample_site.url(HOME_PATH)
        assert page.status_code == 200
        assert page.page_number == 3
        assert "<h1>Sample Shop</h1>" in page.html
        assert "€49.90" in page.html
        assert "Café Corner" in page.html
        assert sample_site.hits == (HOME_PATH,)

    def test_plain_text_is_accepted(
        self, sample_site: SampleSite, http_session: requests.Session
    ) -> None:
        """A ``text/plain`` answer is a page too."""
        page = self._open_source(sample_site, http_session).fetch(sample_site.url("/robots.txt"), 1)
        assert "Disallow: /private/" in page.html

    def test_redirect_chain_ends_at_the_final_address(
        self, sample_site: SampleSite, http_session: requests.Session
    ) -> None:
        """Two hops are followed by hand, each asked of robots.txt, and the page keeps its end.

        robots.txt is read once, before the first hop is requested.
        """
        page = self._open_source(sample_site, http_session).fetch(
            sample_site.url("/redirect/chain"), 1
        )
        assert page.url == sample_site.url(HOME_PATH)
        assert "<h1>Sample Shop</h1>" in page.html
        assert sample_site.hits == (
            "/redirect/chain",
            ROBOTS_PATH,
            "/redirect/chain/step-2",
            HOME_PATH,
        )

    def test_redirect_inside_the_site_is_followed(
        self, sample_site: SampleSite, http_session: requests.Session
    ) -> None:
        """A relative ``Location`` is resolved against the address that sent it."""
        page = self._open_source(sample_site, http_session).fetch(
            sample_site.url("/redirect/inside"), 1
        )
        assert page.url == sample_site.url(HOME_PATH)

    def test_redirect_to_another_host_is_refused_unrequested(
        self, sample_site: SampleSite, http_session: requests.Session
    ) -> None:
        """A hop to the ``localhost`` form is refused, and that address is never requested."""
        source = self._open_source(sample_site, http_session)
        with pytest.raises(UrlNotAllowedError, match="localhost"):
            source.fetch(sample_site.url("/redirect/outside"), 1)
        assert sample_site.hits == ("/redirect/outside",)

    def test_address_on_another_host_is_refused_unrequested(
        self, sample_site: SampleSite, http_session: requests.Session
    ) -> None:
        """An address the policy refuses is never requested."""
        source = self._open_source(sample_site, http_session)
        with pytest.raises(UrlNotAllowedError):
            source.fetch(sample_site.other_host_url(HOME_PATH), 1)
        assert sample_site.hits == ()

    def test_redirect_loop_stops_at_the_limit(
        self, sample_site: SampleSite, http_session: requests.Session
    ) -> None:
        """A redirect loop is followed ``MAX_REDIRECTS`` times, then refused."""
        source = self._open_source(sample_site, http_session)
        with pytest.raises(FetchError, match="redirects more than"):
            source.fetch(sample_site.url("/redirect/loop"), 1)
        loop_hits = [path for path in sample_site.hits if path != ROBOTS_PATH]
        assert loop_hits == ["/redirect/loop"] * (MAX_REDIRECTS + 1)
        assert sample_site.hits.count(ROBOTS_PATH) == 1

    def test_slow_answer_times_out(
        self, sample_site: SampleSite, http_session: requests.Session
    ) -> None:
        """An answer slower than ``timeout_seconds`` becomes a ``FetchError`` with its cause."""
        sample_site.set_slow_seconds(SLOW_ANSWER_SECONDS)
        source = self._open_source(sample_site, http_session, SHORT_TIMEOUT_SECONDS)
        with pytest.raises(FetchError) as caught:
            source.fetch(sample_site.url("/slow"), 1)
        assert isinstance(caught.value.__cause__, requests.Timeout)

    def test_slow_answer_within_the_timeout_arrives(
        self, sample_site: SampleSite, http_session: requests.Session
    ) -> None:
        """An answer faster than ``timeout_seconds`` is waited for."""
        sample_site.set_slow_seconds(QUICK_ANSWER_SECONDS)
        source = self._open_source(sample_site, http_session, SHORT_TIMEOUT_SECONDS * 5)
        assert "<h1>Sample Shop</h1>" in source.fetch(sample_site.url("/slow"), 1).html

    def test_connection_failure_raises_with_its_cause(self, http_session: requests.Session) -> None:
        """A host that cannot be reached becomes a ``FetchError`` with its cause."""
        source = self._source(http_session, UNREACHABLE_URL)
        source.open()
        with pytest.raises(FetchError) as caught:
            source.fetch(UNREACHABLE_URL, 1)
        assert isinstance(caught.value.__cause__, requests.ConnectionError)

    @pytest.mark.parametrize(("path", "status"), [("/error/503", "503"), ("/missing", "404")])
    def test_error_status_raises_naming_it(
        self, sample_site: SampleSite, http_session: requests.Session, path: str, status: str
    ) -> None:
        """A status of 400 or above is a ``FetchError`` that names the status."""
        source = self._open_source(sample_site, http_session)
        with pytest.raises(FetchError, match=status):
            source.fetch(sample_site.url(path), 1)

    @pytest.mark.parametrize("path", ["/big", "/big/unsized"])
    def test_body_over_the_limit_is_abandoned(
        self, sample_site: SampleSite, http_session: requests.Session, path: str
    ) -> None:
        """A body one byte over ``MAX_RESPONSE_BYTES`` is refused, with or without its length."""
        sample_site.set_big_bytes(MAX_RESPONSE_BYTES + 1)
        source = self._open_source(sample_site, http_session)
        with pytest.raises(DataLimitError):
            source.fetch(sample_site.url(path), 1)

    def test_body_at_the_limit_is_accepted(
        self, sample_site: SampleSite, http_session: requests.Session
    ) -> None:
        """A body of exactly ``MAX_RESPONSE_BYTES`` without a declared length is read whole."""
        sample_site.set_big_bytes(MAX_RESPONSE_BYTES)
        source = self._open_source(sample_site, http_session)
        page = source.fetch(sample_site.url("/big/unsized"), 1)
        assert len(page.html) == MAX_RESPONSE_BYTES

    def test_content_that_is_not_a_page_is_refused(
        self, sample_site: SampleSite, http_session: requests.Session
    ) -> None:
        """An ``application/octet-stream`` answer is refused, naming its type."""
        source = self._open_source(sample_site, http_session)
        with pytest.raises(FetchError, match="application/octet-stream"):
            source.fetch(sample_site.url("/not-html"), 1)

    def test_fetch_needs_an_open_source(
        self, sample_site: SampleSite, http_session: requests.Session
    ) -> None:
        """Fetching before ``open()`` or after ``close()`` is refused without a request."""
        source = self._source(http_session, sample_site.url(HOME_PATH))
        with pytest.raises(RuntimeError):
            source.fetch(sample_site.url(HOME_PATH), 1)
        source.open()
        source.close()
        with pytest.raises(RuntimeError):
            source.fetch(sample_site.url(HOME_PATH), 1)
        assert sample_site.hits == ()

    def test_open_twice_is_refused(
        self, sample_site: SampleSite, http_session: requests.Session
    ) -> None:
        """A source serves one run and is opened once."""
        source = self._open_source(sample_site, http_session)
        with pytest.raises(RuntimeError):
            source.open()

    def test_page_number_below_one_is_refused(
        self, sample_site: SampleSite, http_session: requests.Session
    ) -> None:
        """Page numbers start at 1."""
        source = self._open_source(sample_site, http_session)
        with pytest.raises(ValueError, match="page_number"):
            source.fetch(sample_site.url(HOME_PATH), 0)

    def test_redirect_into_a_disallowed_path_is_refused_unrequested(
        self, sample_site: SampleSite, http_session: requests.Session
    ) -> None:
        """A same-site hop robots.txt forbids raises with the verdict; that page is never asked."""
        source = self._open_source(sample_site, http_session)
        with pytest.raises(RobotsDisallowedError) as caught:
            source.fetch(sample_site.url("/redirect/private"), 1)
        verdict = caught.value.verdict
        assert verdict.url == sample_site.url(STAFF_PATH)
        assert verdict.rule == "User-agent: *\nDisallow: /private/"
        assert sample_site.hits == ("/redirect/private", ROBOTS_PATH)

    def test_redirect_through_encoded_dot_segments_is_refused_unrequested(
        self, sample_site: SampleSite, http_session: requests.Session
    ) -> None:
        """``/listing/%2e%2e/private/...`` is checked as the staff page it reaches."""
        source = self._open_source(sample_site, http_session)
        with pytest.raises(RobotsDisallowedError) as caught:
            source.fetch(sample_site.url("/redirect/dot-private"), 1)
        assert caught.value.verdict.url == sample_site.url(STAFF_PATH)
        assert sample_site.hits == ("/redirect/dot-private", ROBOTS_PATH)

    def test_dot_segment_address_is_requested_as_normalised(
        self, sample_site: SampleSite, http_session: requests.Session
    ) -> None:
        """The address requested is the one the policy returned, dot segments resolved."""
        source = self._open_source(sample_site, http_session)
        page = source.fetch(sample_site.url("/listing/%2E%2E/index.html"), 1)
        assert page.url == sample_site.url(HOME_PATH)
        assert sample_site.hits == (HOME_PATH,)

    @pytest.mark.parametrize("path", ["/redirect/other-port", "/redirect/https"])
    def test_redirect_to_another_port_or_scheme_is_refused_unrequested(
        self, sample_site: SampleSite, http_session: requests.Session, path: str
    ) -> None:
        """A hop to the same host on another port or scheme is refused before it is sent."""
        source = self._open_source(sample_site, http_session)
        with pytest.raises(UrlNotAllowedError, match="this run may only use"):
            source.fetch(sample_site.url(path), 1)
        assert sample_site.hits == (path,)

    def test_address_on_another_port_is_refused_unrequested(
        self, sample_site: SampleSite, http_session: requests.Session
    ) -> None:
        """The same host on another port is another origin and is never requested."""
        source = self._open_source(sample_site, http_session)
        other_port = sample_site.url(HOME_PATH).replace(
            f":{sample_site.port}/", f":{sample_site.port + 1}/"
        )
        with pytest.raises(UrlNotAllowedError):
            source.fetch(other_port, 1)
        assert sample_site.hits == ()

    def test_cancelled_run_requests_nothing(
        self, sample_site: SampleSite, http_session: requests.Session
    ) -> None:
        """A flag raised before ``fetch`` stops it before any request."""
        cancel = CancelFlag()
        cancel.cancel()
        source = self._open_source(sample_site, http_session, cancel=cancel)
        with pytest.raises(RunCancelledError):
            source.fetch(sample_site.url(HOME_PATH), 1)
        assert sample_site.hits == ()

    def test_stop_between_redirect_hops_requests_no_further_hop(
        self, sample_site: SampleSite, http_session: requests.Session
    ) -> None:
        """A stop noticed after the first hop leaves the rest of the chain unrequested."""
        source = self._open_source(sample_site, http_session, cancel=CancelledOnSecondLook())
        with pytest.raises(RunCancelledError):
            source.fetch(sample_site.url("/redirect/chain"), 1)
        assert sample_site.hits == ("/redirect/chain",)

    def test_stop_during_a_slow_body_ends_the_download_promptly(
        self, sample_site: SampleSite, http_session: requests.Session
    ) -> None:
        """A stop from another thread is noticed at the next piece of a trickling body."""
        sample_site.set_trickle_seconds(LONG_TRICKLE_SECONDS)
        cancel = CancelFlag()
        source = self._open_source(sample_site, http_session, cancel=cancel)
        timer = threading.Timer(CANCEL_AFTER_SECONDS, cancel.cancel)
        started = time.monotonic()
        timer.start()
        try:
            with pytest.raises(RunCancelledError):
                source.fetch(sample_site.url("/trickle"), 1)
        finally:
            timer.cancel()
        assert time.monotonic() - started < PROMPT_END_SECONDS

    def test_body_slower_than_the_total_timeout_fails(
        self, sample_site: SampleSite, http_session: requests.Session
    ) -> None:
        """Pieces that each arrive in time but add up past the timeout end in ``FetchError``."""
        sample_site.set_trickle_seconds(LONG_TRICKLE_SECONDS)
        source = self._open_source(sample_site, http_session, TOTAL_TIMEOUT_SECONDS)
        started = time.monotonic()
        with pytest.raises(FetchError, match="longer than"):
            source.fetch(sample_site.url("/trickle"), 1)
        assert time.monotonic() - started < PROMPT_END_SECONDS

    def test_body_within_the_total_timeout_is_read_whole(
        self, sample_site: SampleSite, http_session: requests.Session
    ) -> None:
        """A trickling body that ends in time arrives complete."""
        sample_site.set_trickle_seconds(SHORT_TRICKLE_SECONDS)
        page = self._open_source(sample_site, http_session).fetch(sample_site.url("/trickle"), 1)
        assert page.html.endswith("<h1>Trickle</h1></body></html>")
        assert page.html.count("<p>one more piece</p>") >= 1

    @pytest.mark.parametrize(
        ("path", "text"),
        [
            ("/charset/header", "<p>Café £5</p>"),
            ("/charset/meta", "<p>Café £5 €9</p>"),
            ("/charset/bom", "<p>Café £5 €9</p>"),
        ],
    )
    def test_character_set_is_found_and_used(
        self, sample_site: SampleSite, http_session: requests.Session, path: str, text: str
    ) -> None:
        """The header's charset, else ``<meta charset>``, decides; a UTF-8 byte order mark wins."""
        page = self._open_source(sample_site, http_session).fetch(sample_site.url(path), 1)
        assert text in page.html
        assert "\ufffd" not in page.html
        assert not page.html.startswith("\ufeff")

    @pytest.mark.parametrize("timeout", [0.0, -1.0, math.inf, math.nan])
    def test_timeout_must_be_positive_and_finite(
        self, http_session: requests.Session, timeout: float
    ) -> None:
        """A timeout that is not a positive finite number is refused."""
        with pytest.raises(ValueError, match="timeout_seconds"):
            self._source(http_session, "https://example.com/", timeout)

    def test_timeout_defaults_to_the_declared_limit(self, http_session: requests.Session) -> None:
        """Without a timeout argument the declared request timeout applies."""
        policy = UrlPolicy("https://example.com/")
        robots = RobotsGate(http_session, policy, RobotsRuleFinder())
        source = HttpPageSource(http_session, policy, robots, CancelFlag())
        assert source.timeout_seconds == REQUEST_TIMEOUT_SECONDS

    def _open_source(
        self,
        site: SampleSite,
        session: requests.Session,
        timeout_seconds: float = REQUEST_TIMEOUT_SECONDS,
        cancel: CancelFlag | None = None,
    ) -> HttpPageSource:
        """Build and open a source for a run that starts on the sample site's home page."""
        source = self._source(session, site.url(HOME_PATH), timeout_seconds, cancel)
        source.open()
        return source

    def _source(
        self,
        session: requests.Session,
        start_url: str,
        timeout_seconds: float = REQUEST_TIMEOUT_SECONDS,
        cancel: CancelFlag | None = None,
    ) -> HttpPageSource:
        """Build an unopened source with its own policy, robots gate and stop flag."""
        policy = UrlPolicy(start_url)
        robots = RobotsGate(session, policy, RobotsRuleFinder())
        flag = CancelFlag() if cancel is None else cancel
        return HttpPageSource(session, policy, robots, flag, timeout_seconds)


class TestHttpPageSourceWording:
    """How HttpPageSource words failures, and answers it cannot read (W2, M1)."""

    @pytest.mark.parametrize(("path", "wording"), STATUS_WORDING)
    def test_error_status_is_worded_with_its_meaning(
        self, sample_site: SampleSite, http_session: requests.Session, path: str, wording: str
    ) -> None:
        """Each error status keeps its code and says in one plain sentence what it means."""
        source = self._open_source(sample_site, http_session)
        with pytest.raises(FetchError) as caught:
            source.fetch(sample_site.url(path), 1)
        assert str(caught.value).startswith(f"{sample_site.url(path)} {wording}")
        assert sample_site.hits == (path,)

    def test_unreachable_site_is_worded_plainly(self, http_session: requests.Session) -> None:
        """A site that cannot be reached says so, without the library's technical text."""
        gate = self._gate(http_session, UNREACHABLE_URL)
        source = HttpPageSource(http_session, UrlPolicy(UNREACHABLE_URL), gate, CancelFlag())
        source.open()
        with pytest.raises(FetchError) as caught:
            source.fetch(UNREACHABLE_URL, 1)
        assert str(caught.value) == "could not connect to 0.0.0.0:9; the site is not reachable"

    @pytest.mark.parametrize("path", sorted(UNREADABLE_REDIRECTS))
    def test_unreadable_redirect_address_is_a_fetch_error(
        self, sample_site: SampleSite, http_session: requests.Session, path: str
    ) -> None:
        """A Location that is not UTF-8 or not a valid address is a ``FetchError``."""
        source = self._open_source(sample_site, http_session)
        with pytest.raises(FetchError, match="could not be read"):
            source.fetch(sample_site.url(path), 1)
        assert sample_site.hits == (path,)

    @pytest.mark.parametrize("name", sorted(UNUSABLE_CHARSETS))
    def test_declared_codec_that_is_no_web_encoding_falls_back_to_utf8(
        self, sample_site: SampleSite, http_session: requests.Session, name: str
    ) -> None:
        """A header naming a codec such as ``idna`` or ``base64`` is ignored for UTF-8."""
        url = sample_site.url(f"/charset/declared/{name}")
        page = self._open_source(sample_site, http_session).fetch(url, 1)
        assert CHARSET_TEXT in page.html

    def _open_source(self, site: SampleSite, session: requests.Session) -> HttpPageSource:
        """Build and open a source for a run that starts on the sample site's home page."""
        start = site.url(HOME_PATH)
        source = HttpPageSource(session, UrlPolicy(start), self._gate(session, start), CancelFlag())
        source.open()
        return source

    def _gate(self, session: requests.Session, start_url: str) -> RobotsGate:
        """A robots gate for a run that starts at ``start_url``."""
        return RobotsGate(session, UrlPolicy(start_url), RobotsRuleFinder(), CancelFlag())


class TestHttpPageSourceGuard:
    """The deadline and Stop cover the whole request, headers included (H2, L1)."""

    @pytest.mark.parametrize("mode", list(TrickleMode))
    def test_deadline_ends_every_slow_answer(
        self, trickle_server: TrickleServer, http_session: requests.Session, mode: TrickleMode
    ) -> None:
        """Whatever the server trickles, the request ends soon after ``timeout_seconds``."""
        trickle_server.set_mode(mode)
        source = self._open_source(trickle_server, http_session, CancelFlag())
        started = time.monotonic()
        with pytest.raises(FetchError, match=f"longer than {GUARD_TIMEOUT_SECONDS} s in all"):
            source.fetch(trickle_server.url(HOME_PATH), 1)
        elapsed = time.monotonic() - started
        assert GUARD_TIMEOUT_SECONDS * 0.9 <= elapsed < GUARD_TIMEOUT_SECONDS + GUARD_SLACK_SECONDS
        self._assert_closed_and_unwatched(trickle_server)

    @pytest.mark.parametrize("mode", list(TrickleMode))
    def test_stop_ends_every_slow_answer(
        self, trickle_server: TrickleServer, http_session: requests.Session, mode: TrickleMode
    ) -> None:
        """Stop during any phase of the answer ends the request as cancelled within a second."""
        trickle_server.set_mode(mode)
        cancel = CancelFlag()
        source = self._open_source(trickle_server, http_session, cancel, REQUEST_TIMEOUT_SECONDS)
        timer = threading.Timer(STOP_AFTER_SECONDS, cancel.cancel)
        started = time.monotonic()
        timer.start()
        try:
            with pytest.raises(RunCancelledError):
                source.fetch(trickle_server.url(HOME_PATH), 1)
        finally:
            timer.cancel()
        assert time.monotonic() - started < STOP_AFTER_SECONDS + GUARD_SLACK_SECONDS
        self._assert_closed_and_unwatched(trickle_server)

    def test_session_stays_usable_after_a_cut(
        self,
        trickle_server: TrickleServer,
        sample_site: SampleSite,
        http_session: requests.Session,
    ) -> None:
        """The same session downloads a normal page after one of its requests was cut."""
        trickle_server.set_mode(TrickleMode.SILENT)
        source = self._open_source(trickle_server, http_session, CancelFlag())
        with pytest.raises(FetchError):
            source.fetch(trickle_server.url(HOME_PATH), 1)
        start = sample_site.url(HOME_PATH)
        policy = UrlPolicy(start)
        robots = RobotsGate(http_session, policy, RobotsRuleFinder(), CancelFlag())
        normal = HttpPageSource(http_session, policy, robots, CancelFlag())
        normal.open()
        assert "<h1>Sample Shop</h1>" in normal.fetch(start, 1).html

    def _assert_closed_and_unwatched(self, server: TrickleServer) -> None:
        """The client hung up on the server, and no guard thread is left running."""
        assert server.wait_for_hangups(1, HANGUP_WAIT_SECONDS)
        names = {thread.name for thread in threading.enumerate()}
        assert WATCHER_THREAD_NAME not in names

    def _open_source(
        self,
        server: TrickleServer,
        session: requests.Session,
        cancel: CancelFlag,
        timeout_seconds: float = GUARD_TIMEOUT_SECONDS,
    ) -> HttpPageSource:
        """Build and open a source for a run on the trickle server."""
        start = server.url(HOME_PATH)
        policy = UrlPolicy(start)
        robots = RobotsGate(session, policy, RobotsRuleFinder(), cancel)
        source = HttpPageSource(session, policy, robots, cancel, timeout_seconds)
        source.open()
        return source

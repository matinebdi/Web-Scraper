import math
from collections.abc import Iterator
from typing import Final

import pytest
import requests

from scrapelab.core.errors import DataLimitError, FetchError, UrlNotAllowedError
from scrapelab.core.limits import MAX_REDIRECTS, MAX_RESPONSE_BYTES, REQUEST_TIMEOUT_SECONDS
from scrapelab.core.policy.url_policy import UrlPolicy
from scrapelab.core.sources.http_page_source import HttpPageSource
from tests.support.sample_site import SampleSite

HOME_PATH: Final[str] = "/index.html"
SHORT_TIMEOUT_SECONDS: Final[float] = 0.2
SLOW_ANSWER_SECONDS: Final[float] = 0.6
QUICK_ANSWER_SECONDS: Final[float] = 0.05
UNREACHABLE_URL: Final[str] = "http://0.0.0.0:9/index.html"


@pytest.fixture
def http_session() -> Iterator[requests.Session]:
    """Hand a test a real HTTP session and close it afterwards.

    Yields:
        A new ``requests.Session``.
    """
    with requests.Session() as session:
        yield session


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
        """Two hops are followed by hand and the page keeps the address it ended on."""
        page = self._open_source(sample_site, http_session).fetch(
            sample_site.url("/redirect/chain"), 1
        )
        assert page.url == sample_site.url(HOME_PATH)
        assert "<h1>Sample Shop</h1>" in page.html
        assert sample_site.hits == ("/redirect/chain", "/redirect/chain/step-2", HOME_PATH)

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
        assert sample_site.hits == ("/redirect/loop",) * (MAX_REDIRECTS + 1)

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
        source = HttpPageSource(http_session, UrlPolicy(UNREACHABLE_URL))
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
        source = HttpPageSource(http_session, UrlPolicy(sample_site.url(HOME_PATH)))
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

    @pytest.mark.parametrize("timeout", [0.0, -1.0, math.inf, math.nan])
    def test_timeout_must_be_positive_and_finite(
        self, http_session: requests.Session, timeout: float
    ) -> None:
        """A timeout that is not a positive finite number is refused."""
        with pytest.raises(ValueError, match="timeout_seconds"):
            HttpPageSource(http_session, UrlPolicy("https://example.com/"), timeout)

    def test_timeout_defaults_to_the_declared_limit(self, http_session: requests.Session) -> None:
        """Without a timeout argument the declared request timeout applies."""
        source = HttpPageSource(http_session, UrlPolicy("https://example.com/"))
        assert source.timeout_seconds == REQUEST_TIMEOUT_SECONDS

    def _open_source(
        self,
        site: SampleSite,
        session: requests.Session,
        timeout_seconds: float = REQUEST_TIMEOUT_SECONDS,
    ) -> HttpPageSource:
        """Build and open a source for a run that starts on the sample site's home page."""
        source = HttpPageSource(session, UrlPolicy(site.url(HOME_PATH)), timeout_seconds)
        source.open()
        return source

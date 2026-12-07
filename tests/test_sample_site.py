import http.client
from typing import Final

import pytest
import requests
from bs4 import BeautifulSoup

from scrapelab.core.limits import MAX_RESPONSE_BYTES
from tests.support.robots_mode import RobotsMode
from tests.support.sample_site import SampleSite

REQUEST_TIMEOUT_SECONDS: Final[float] = 5.0
SHORT_TIMEOUT_SECONDS: Final[float] = 0.3
LONGER_THAN_SHORT_SECONDS: Final[float] = 1.0
QUICK_WAIT_SECONDS: Final[float] = 0.05
SMALL_BODY_BYTES: Final[int] = 1_234
HTML_TYPE: Final[str] = "text/html; charset=utf-8"
LISTING_PAGES: Final[tuple[str, ...]] = (
    "/listing/page-1.html",
    "/listing/page-2.html",
    "/listing/page-3.html",
)


class TestSampleSite:
    """Behaviour of the local test site that the other tests download from."""

    def test_static_page_is_served_as_utf8_html(self, sample_site: SampleSite) -> None:
        """A file from the data folder arrives whole, as UTF-8 HTML."""
        response = requests.get(sample_site.url("/index.html"), timeout=REQUEST_TIMEOUT_SECONDS)
        assert response.status_code == 200
        assert response.headers["Content-Type"] == HTML_TYPE
        assert "<h1>Sample Shop</h1>" in response.text
        assert "€49.90" in response.text

    def test_root_and_folders_serve_their_index(self, sample_site: SampleSite) -> None:
        """``/`` and a folder path answer with that folder's ``index.html``."""
        root = requests.get(sample_site.url("/"), timeout=REQUEST_TIMEOUT_SECONDS)
        folder = requests.get(sample_site.url("/js/"), timeout=REQUEST_TIMEOUT_SECONDS)
        assert "<h1>Sample Shop</h1>" in root.text
        assert "<h1>Live offers</h1>" in folder.text

    def test_hits_record_every_path_in_order(self, sample_site: SampleSite) -> None:
        """Each request path is recorded once, in order, without its query string."""
        for path in ("/index.html", "/missing", "/listing/page-2.html?sort=price"):
            requests.get(sample_site.url(path), timeout=REQUEST_TIMEOUT_SECONDS)
        assert sample_site.hits == ("/index.html", "/missing", "/listing/page-2.html")
        sample_site.clear_hits()
        assert not sample_site.hits

    def test_requests_are_not_logged(
        self, sample_site: SampleSite, capfd: pytest.CaptureFixture[str]
    ) -> None:
        """Answering requests, errors included, prints nothing."""
        for path in ("/index.html", "/missing", "/error/503"):
            requests.get(sample_site.url(path), timeout=REQUEST_TIMEOUT_SECONDS)
        captured = capfd.readouterr()
        assert captured.err == ""
        assert captured.out == ""

    def test_robots_file_mode_serves_the_data_file(self, sample_site: SampleSite) -> None:
        """By default robots.txt is the data file, with its two groups."""
        response = requests.get(sample_site.url("/robots.txt"), timeout=REQUEST_TIMEOUT_SECONDS)
        assert response.status_code == 200
        assert response.headers["Content-Type"].startswith("text/plain")
        assert "Disallow: /private/" in response.text
        assert "Allow: /private/open.html" in response.text
        assert "User-agent: archivebot" in response.text

    def test_robots_missing_mode_answers_404(self, sample_site: SampleSite) -> None:
        """In missing mode robots.txt is not found."""
        sample_site.set_robots_mode(RobotsMode.MISSING)
        response = requests.get(sample_site.url("/robots.txt"), timeout=REQUEST_TIMEOUT_SECONDS)
        assert response.status_code == 404

    def test_robots_server_error_mode_answers_503(self, sample_site: SampleSite) -> None:
        """In server-error mode robots.txt answers 503."""
        sample_site.set_robots_mode(RobotsMode.SERVER_ERROR)
        response = requests.get(sample_site.url("/robots.txt"), timeout=REQUEST_TIMEOUT_SECONDS)
        assert response.status_code == 503

    def test_robots_slow_mode_outlasts_the_client_timeout(self, sample_site: SampleSite) -> None:
        """In slow mode a client with a shorter timeout gives up first."""
        sample_site.set_robots_mode(RobotsMode.SLOW, delay_seconds=LONGER_THAN_SHORT_SECONDS)
        with pytest.raises(requests.Timeout):
            requests.get(sample_site.url("/robots.txt"), timeout=SHORT_TIMEOUT_SECONDS)

    def test_robots_slow_mode_still_serves_the_file(self, sample_site: SampleSite) -> None:
        """A patient client gets the data file after the delay."""
        sample_site.set_robots_mode(RobotsMode.SLOW, delay_seconds=QUICK_WAIT_SECONDS)
        response = requests.get(sample_site.url("/robots.txt"), timeout=REQUEST_TIMEOUT_SECONDS)
        assert response.status_code == 200
        assert "Disallow: /private/" in response.text

    def test_reset_brings_back_the_defaults(self, sample_site: SampleSite) -> None:
        """After a reset robots.txt and the big body are back to their defaults."""
        sample_site.set_robots_mode(RobotsMode.MISSING)
        sample_site.set_big_bytes(SMALL_BODY_BYTES)
        sample_site.reset()
        robots = requests.get(sample_site.url("/robots.txt"), timeout=REQUEST_TIMEOUT_SECONDS)
        with requests.get(
            sample_site.url("/big"), timeout=REQUEST_TIMEOUT_SECONDS, stream=True
        ) as big:
            declared = big.headers["Content-Length"]
        assert robots.status_code == 200
        assert declared == str(MAX_RESPONSE_BYTES + 1)

    def test_inside_redirect_points_to_the_home_page(self, sample_site: SampleSite) -> None:
        """``/redirect/inside`` is one 302 to ``/index.html``."""
        response = requests.get(
            sample_site.url("/redirect/inside"),
            timeout=REQUEST_TIMEOUT_SECONDS,
            allow_redirects=False,
        )
        assert response.status_code == 302
        assert response.headers["Location"] == "/index.html"

    def test_chain_redirect_takes_two_hops_to_the_home_page(self, sample_site: SampleSite) -> None:
        """``/redirect/chain`` reaches ``/index.html`` after exactly two redirects."""
        first = requests.get(
            sample_site.url("/redirect/chain"),
            timeout=REQUEST_TIMEOUT_SECONDS,
            allow_redirects=False,
        )
        second = requests.get(
            sample_site.url(first.headers["Location"]),
            timeout=REQUEST_TIMEOUT_SECONDS,
            allow_redirects=False,
        )
        assert first.status_code == second.status_code == 302
        assert second.headers["Location"] == "/index.html"
        followed = requests.get(sample_site.url("/redirect/chain"), timeout=REQUEST_TIMEOUT_SECONDS)
        assert len(followed.history) == 2
        assert followed.url == sample_site.url("/index.html")

    def test_outside_redirect_points_to_the_other_host(self, sample_site: SampleSite) -> None:
        """``/redirect/outside`` sends the client to the ``localhost`` name of the site."""
        response = requests.get(
            sample_site.url("/redirect/outside"),
            timeout=REQUEST_TIMEOUT_SECONDS,
            allow_redirects=False,
        )
        assert response.status_code == 302
        assert response.headers["Location"] == sample_site.other_host_url("/index.html")

    def test_loop_redirect_points_to_itself(self, sample_site: SampleSite) -> None:
        """``/redirect/loop`` redirects to its own path, forever."""
        response = requests.get(
            sample_site.url("/redirect/loop"),
            timeout=REQUEST_TIMEOUT_SECONDS,
            allow_redirects=False,
        )
        assert response.status_code == 302
        assert response.headers["Location"] == "/redirect/loop"

    def test_slow_route_outlasts_a_short_timeout(self, sample_site: SampleSite) -> None:
        """With the default two-second wait, a short client timeout runs out."""
        with pytest.raises(requests.Timeout):
            requests.get(sample_site.url("/slow"), timeout=SHORT_TIMEOUT_SECONDS)

    def test_slow_route_answers_after_its_wait(self, sample_site: SampleSite) -> None:
        """A shortened wait lets the slow route answer with the home page."""
        sample_site.set_slow_seconds(QUICK_WAIT_SECONDS)
        response = requests.get(sample_site.url("/slow"), timeout=REQUEST_TIMEOUT_SECONDS)
        assert response.status_code == 200
        assert "<h1>Sample Shop</h1>" in response.text

    def test_error_route_answers_503(self, sample_site: SampleSite) -> None:
        """``/error/503`` is a server error."""
        response = requests.get(sample_site.url("/error/503"), timeout=REQUEST_TIMEOUT_SECONDS)
        assert response.status_code == 503

    def test_missing_and_unknown_paths_answer_404(self, sample_site: SampleSite) -> None:
        """``/missing`` and a path with no file behind it are not found."""
        for path in ("/missing", "/listing/item-01.html", "/private/"):
            response = requests.get(sample_site.url(path), timeout=REQUEST_TIMEOUT_SECONDS)
            assert response.status_code == 404, path

    def test_big_route_is_one_byte_over_the_response_limit(self, sample_site: SampleSite) -> None:
        """By default ``/big`` is ``MAX_RESPONSE_BYTES + 1`` bytes and declares its length."""
        response = requests.get(sample_site.url("/big"), timeout=REQUEST_TIMEOUT_SECONDS)
        assert response.headers["Content-Length"] == str(MAX_RESPONSE_BYTES + 1)
        assert len(response.content) == MAX_RESPONSE_BYTES + 1

    def test_big_route_size_can_be_chosen(self, sample_site: SampleSite) -> None:
        """Both big routes send exactly the chosen size; the unsized one omits the length."""
        sample_site.set_big_bytes(SMALL_BODY_BYTES)
        sized = requests.get(sample_site.url("/big"), timeout=REQUEST_TIMEOUT_SECONDS)
        unsized = requests.get(sample_site.url("/big/unsized"), timeout=REQUEST_TIMEOUT_SECONDS)
        assert len(sized.content) == len(unsized.content) == SMALL_BODY_BYTES
        assert "Content-Length" not in unsized.headers
        assert sized.headers["Content-Type"] == HTML_TYPE

    def test_not_html_route_is_binary(self, sample_site: SampleSite) -> None:
        """``/not-html`` is a small ``application/octet-stream`` body."""
        response = requests.get(sample_site.url("/not-html"), timeout=REQUEST_TIMEOUT_SECONDS)
        assert response.status_code == 200
        assert response.headers["Content-Type"] == "application/octet-stream"
        assert 0 < len(response.content) < 1_000

    def test_encoded_traversal_cannot_leave_the_site_folder(self, sample_site: SampleSite) -> None:
        """Percent-encoded dot segments and backslashes never reach files outside the folder."""
        for path in (
            "/%2e%2e/%2e%2e/conftest.py",
            "/..%2f..%2fconftest.py",
            "/..%5c..%5cconftest.py",
            "/%2e%2e/%2e%2e/%2e%2e/pyproject.toml",
        ):
            response = requests.get(sample_site.url(path), timeout=REQUEST_TIMEOUT_SECONDS)
            assert response.status_code == 404, path
        assert len(sample_site.hits) == 4

    def test_raw_traversal_cannot_leave_the_site_folder(self, sample_site: SampleSite) -> None:
        """A request line with literal ``..`` segments, sent unnormalised, gets 404."""
        connection = http.client.HTTPConnection(
            "127.0.0.1", sample_site.port, timeout=REQUEST_TIMEOUT_SECONDS
        )
        try:
            connection.request("GET", "/../../conftest.py")
            response = connection.getresponse()
            response.read()
        finally:
            connection.close()
        assert response.status == 404
        assert sample_site.hits == ("/../../conftest.py",)

    def test_other_host_url_reaches_the_same_server(self, sample_site: SampleSite) -> None:
        """The ``localhost`` address serves the same page and is recorded in the same hits."""
        other = sample_site.other_host_url("/tables.html")
        response = requests.get(other, timeout=REQUEST_TIMEOUT_SECONDS)
        assert other.startswith(f"http://localhost:{sample_site.port}/")
        assert response.status_code == 200
        assert "<caption>Shipping rates</caption>" in response.text
        assert sample_site.hits == ("/tables.html",)

    def test_url_rejects_a_path_without_leading_slash(self, sample_site: SampleSite) -> None:
        """Addresses are built from absolute paths only."""
        with pytest.raises(ValueError, match="must start with"):
            sample_site.url("index.html")

    def test_listing_pages_hold_twelve_distinct_cards(self, sample_site: SampleSite) -> None:
        """The three listing pages carry four cards each, all different, and two next links."""
        titles: list[str] = []
        next_links: list[str] = []
        for path in LISTING_PAGES:
            response = requests.get(sample_site.url(path), timeout=REQUEST_TIMEOUT_SECONDS)
            soup = BeautifulSoup(response.text, "lxml")
            assert len(soup.select("article.card")) == 4, path
            assert len(soup.select("article.card > img[src][alt]")) == 4, path
            assert len(soup.select("article.card > span.price")) == 4, path
            assert len(soup.select("article.card > a.more[href]")) == 4, path
            titles.extend(tag.get_text(strip=True) for tag in soup.select("article.card h2.title"))
            next_links.extend(str(link["href"]) for link in soup.select("a.next"))
        assert len(set(titles)) == 12
        assert next_links == ["page-2.html", "page-3.html"]

    def test_script_page_has_no_cards_without_a_browser(self, sample_site: SampleSite) -> None:
        """A plain download of the JavaScript page finds no cards; a browser has to build them."""
        response = requests.get(sample_site.url("/js/index.html"), timeout=REQUEST_TIMEOUT_SECONDS)
        soup = BeautifulSoup(response.text, "lxml")
        assert soup.select(".card") == []
        assert soup.select_one("#offers") is not None

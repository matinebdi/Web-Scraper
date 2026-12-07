import http.client
import time
from typing import Final

import pytest
import requests
from bs4 import BeautifulSoup

from scrapelab.core.limits import MAX_RESPONSE_BYTES
from scrapelab.core.policy.robots_gate import MAX_ROBOTS_BYTES
from tests.support.robots_mode import RobotsMode
from tests.support.sample_site import SampleSite
from tests.support.sample_site_handler import (
    DISGUISED_STAFF_REDIRECTS,
    ERROR_ROUTES,
    UNREADABLE_REDIRECTS,
    UNUSABLE_CHARSETS,
)

REQUEST_TIMEOUT_SECONDS: Final[float] = 5.0
TRICKLE_SECONDS: Final[float] = 0.6
SHORT_TIMEOUT_SECONDS: Final[float] = 0.3
LONGER_THAN_SHORT_SECONDS: Final[float] = 1.0
QUICK_WAIT_SECONDS: Final[float] = 0.05
SMALL_BODY_BYTES: Final[int] = 1_234
HTML_TYPE: Final[str] = "text/html; charset=utf-8"
ENCODED_LINK_CLASSES: Final[tuple[str, ...]] = (
    "encoded-slash",
    "encoded-dot-slash",
    "encoded-backslash",
    "backslash",
)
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

    @pytest.mark.parametrize(
        ("path", "location"),
        [
            ("/redirect/private", "/private/staff.html"),
            ("/redirect/dot-private", "/listing/%2e%2e/private/staff.html"),
        ],
    )
    def test_redirects_into_the_private_folder(
        self, sample_site: SampleSite, path: str, location: str
    ) -> None:
        """Two routes lead into ``/private/``, the second behind an encoded ``..``."""
        response = requests.get(
            sample_site.url(path), timeout=REQUEST_TIMEOUT_SECONDS, allow_redirects=False
        )
        assert response.status_code == 302
        assert response.headers["Location"] == location

    def test_redirects_to_another_port_and_scheme(self, sample_site: SampleSite) -> None:
        """Two routes stay on ``127.0.0.1`` but change the port or the scheme."""
        other_port = requests.get(
            sample_site.url("/redirect/other-port"),
            timeout=REQUEST_TIMEOUT_SECONDS,
            allow_redirects=False,
        )
        https = requests.get(
            sample_site.url("/redirect/https"),
            timeout=REQUEST_TIMEOUT_SECONDS,
            allow_redirects=False,
        )
        port = sample_site.port
        assert other_port.headers["Location"] == f"http://127.0.0.1:{port + 1}/index.html"
        assert https.headers["Location"] == f"https://127.0.0.1:{port}/index.html"

    def test_trickle_route_sends_its_body_over_the_trickle_time(
        self, sample_site: SampleSite
    ) -> None:
        """The headers come at once; the whole body takes about the configured time."""
        sample_site.set_trickle_seconds(TRICKLE_SECONDS)
        started = time.monotonic()
        response = requests.get(sample_site.url("/trickle"), timeout=REQUEST_TIMEOUT_SECONDS)
        elapsed = time.monotonic() - started
        assert response.status_code == 200
        assert response.text.endswith("<h1>Trickle</h1></body></html>")
        assert len(response.content) == int(response.headers["Content-Length"])
        assert elapsed >= TRICKLE_SECONDS * 0.8

    def test_trickle_pieces_each_beat_a_short_timeout(self, sample_site: SampleSite) -> None:
        """No single wait is long, so a per-read timeout alone never ends a trickling answer."""
        sample_site.set_trickle_seconds(TRICKLE_SECONDS)
        response = requests.get(sample_site.url("/trickle"), timeout=SHORT_TIMEOUT_SECONDS)
        assert response.status_code == 200

    @pytest.mark.parametrize(
        ("mode", "status", "location"),
        [
            (RobotsMode.TOO_MANY_REQUESTS, 429, ""),
            (RobotsMode.REDIRECT, 302, "/robots-moved.txt"),
            (RobotsMode.REDIRECT_OUTSIDE, 302, "OTHER/robots.txt"),
        ],
    )
    def test_robots_status_and_redirect_modes(
        self, sample_site: SampleSite, mode: RobotsMode, status: int, location: str
    ) -> None:
        """429 and the two redirects are answered as ``RobotsMode`` describes them."""
        sample_site.set_robots_mode(mode)
        response = requests.get(
            sample_site.url("/robots.txt"), timeout=REQUEST_TIMEOUT_SECONDS, allow_redirects=False
        )
        expected = location.replace("OTHER", sample_site.other_host_url("/").removesuffix("/"))
        assert response.status_code == status
        assert response.headers.get("Location", "") == expected

    def test_robots_oversized_mode_straddles_the_limit(self, sample_site: SampleSite) -> None:
        """The oversized file is longer than the limit and cuts ``Disallow: /index.html``."""
        sample_site.set_robots_mode(RobotsMode.OVERSIZED)
        response = requests.get(sample_site.url("/robots.txt"), timeout=REQUEST_TIMEOUT_SECONDS)
        body = response.content
        assert len(body) > MAX_ROBOTS_BYTES
        assert body[:MAX_ROBOTS_BYTES].endswith(b"\nDisallow: /ind")
        assert body.startswith(b"User-agent: *\nDisallow: /private/\n")
        assert body.endswith(b"Disallow: /index.html\nDisallow: /listing/\n")

    def test_robots_trickle_mode_ends_with_the_file(self, sample_site: SampleSite) -> None:
        """The trickling robots.txt is comment lines, then the data file."""
        sample_site.set_robots_mode(RobotsMode.TRICKLE)
        sample_site.set_trickle_seconds(QUICK_WAIT_SECONDS)
        response = requests.get(sample_site.url("/robots.txt"), timeout=REQUEST_TIMEOUT_SECONDS)
        assert response.text.startswith("# still coming\n")
        assert response.text.endswith("Disallow: /listing/\n")

    @pytest.mark.parametrize(
        ("path", "charset", "body"),
        [
            ("/charset/header", "iso-8859-1", b"Caf\xe9 \xa35"),
            ("/charset/meta", None, b"Caf\xe9 \xa35 \x809"),
            ("/charset/bom", "iso-8859-1", "Café £5 €9".encode()),
        ],
    )
    def test_charset_routes_encode_their_text(
        self, sample_site: SampleSite, path: str, charset: str | None, body: bytes
    ) -> None:
        """Each charset page holds its text in the encoding the route describes."""
        response = requests.get(sample_site.url(path), timeout=REQUEST_TIMEOUT_SECONDS)
        assert body in response.content
        assert response.headers["Content-Type"].startswith("text/html")
        declared = response.headers["Content-Type"].partition("charset=")[2]
        assert declared == (charset or "")

    def test_trail_pages_link_into_the_private_folder(self, sample_site: SampleSite) -> None:
        """The two trail pages' next links lead to the staff page, directly or by redirect."""
        hrefs = []
        for path in ("/trail/to-private.html", "/trail/to-redirect.html"):
            response = requests.get(sample_site.url(path), timeout=REQUEST_TIMEOUT_SECONDS)
            link = BeautifulSoup(response.text, "lxml").select_one("a.next")
            assert link is not None
            hrefs.append(link["href"])
        assert hrefs == ["/private/staff.html", "/redirect/private"]

    @pytest.mark.parametrize(
        ("path", "location"),
        [
            *DISGUISED_STAFF_REDIRECTS.items(),
            *UNREADABLE_REDIRECTS.items(),
        ],
    )
    def test_disguised_and_unreadable_redirects(
        self, sample_site: SampleSite, path: str, location: str
    ) -> None:
        """Each route answers 302 with its Location exactly as listed, read as ISO-8859-1.

        ``http.client`` reads them, because ``requests`` fails on the unreadable ones.
        """
        status, headers, _ = self._raw_get(sample_site, path)
        assert status == 302
        assert headers["Location"] == location

    @pytest.mark.parametrize("path", sorted(DISGUISED_STAFF_REDIRECTS.values()))
    def test_lenient_site_serves_the_staff_page_for_disguised_paths(
        self, sample_site: SampleSite, path: str
    ) -> None:
        """The site reads every disguised spelling as the staff page, as lenient servers do."""
        status, _, body = self._raw_get(sample_site, path)
        assert status == 200
        assert b"<h1>Staff only</h1>" in body

    @pytest.mark.parametrize(("path", "status"), sorted(ERROR_ROUTES.items()))
    def test_error_routes_answer_their_status(
        self, sample_site: SampleSite, path: str, status: int
    ) -> None:
        """Each ``/error/<code>`` route answers that status."""
        response = requests.get(sample_site.url(path), timeout=REQUEST_TIMEOUT_SECONDS)
        assert response.status_code == status

    @pytest.mark.parametrize("name", sorted(UNUSABLE_CHARSETS))
    def test_declared_charset_routes_send_utf8(self, sample_site: SampleSite, name: str) -> None:
        """``/charset/declared/<name>`` declares ``<name>`` but holds UTF-8 bytes."""
        url = sample_site.url(f"/charset/declared/{name}")
        response = requests.get(url, timeout=REQUEST_TIMEOUT_SECONDS)
        assert response.headers["Content-Type"] == f"text/html; charset={name}"
        assert "Café £5 €9".encode() in response.content

    def test_encoded_trail_links_to_every_disguised_spelling(
        self, sample_site: SampleSite
    ) -> None:
        """The encoded trail page has one link per disguised spelling of the staff page."""
        response = requests.get(
            sample_site.url("/trail/to-encoded.html"), timeout=REQUEST_TIMEOUT_SECONDS
        )
        soup = BeautifulSoup(response.text, "lxml")
        hrefs = {}
        for name in ENCODED_LINK_CLASSES:
            link = soup.select_one(f"a.{name}")
            assert link is not None, name
            hrefs[name] = link["href"]
        assert set(hrefs.values()) == set(DISGUISED_STAFF_REDIRECTS.values())

    def _raw_get(
        self, sample_site: SampleSite, path: str
    ) -> tuple[int, http.client.HTTPMessage, bytes]:
        """Send one GET with ``http.client``, path as written; return status, headers, body."""
        connection = http.client.HTTPConnection(
            "127.0.0.1", sample_site.port, timeout=REQUEST_TIMEOUT_SECONDS
        )
        try:
            connection.request("GET", path)
            response = connection.getresponse()
            return response.status, response.headers, response.read()
        finally:
            connection.close()

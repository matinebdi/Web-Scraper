from typing import Final

import pytest
import requests
from scrapelab.core.crawl.cancel_flag import CancelFlag
from scrapelab.core.downloads.download_sites import DownloadSites
from scrapelab.core.downloads.file_namer import FileNamer
from scrapelab.core.errors import UrlNotAllowedError
from scrapelab.core.limits import FILE_TIMEOUT_SECONDS, MAX_FILE_BYTES, MAX_PICTURE_SITES

PAGE_URL: Final[str] = "https://shop.example/gallery/"
HOME_PICTURE: Final[str] = "https://shop.example/img/a.png"
SERVER_PICTURE: Final[str] = "https://images.shop-cdn.example/a.png"


class TestDownloadSites:
    """Which addresses a download accepts; no test here requests anything."""

    def test_home_only_refuses_every_other_site(self) -> None:
        """Without other sites, only the site of the page is accepted."""
        sites = self._sites(0)
        assert sites.check(HOME_PICTURE) == HOME_PICTURE
        with pytest.raises(UrlNotAllowedError):
            sites.check(SERVER_PICTURE)

    def test_picture_on_an_image_server_is_accepted(self) -> None:
        """An https address under a dotted host name is accepted as another site."""
        sites = self._sites(MAX_PICTURE_SITES)
        assert sites.check(SERVER_PICTURE) == SERVER_PICTURE
        assert sites.is_home(HOME_PICTURE)
        assert not sites.is_home(SERVER_PICTURE)

    @pytest.mark.parametrize(
        "url",
        [
            pytest.param("http://images.shop-cdn.example/a.png", id="plain-http"),
            pytest.param("https://images.shop-cdn.example:8443/a.png", id="other-port"),
            pytest.param("https://192.168.1.10/a.png", id="private-number"),
            pytest.param("https://127.0.0.1/a.png", id="loopback-number"),
            pytest.param("https://[::1]/a.png", id="loopback-ipv6"),
            pytest.param("https://router/a.png", id="bare-name"),
            pytest.param("https://user:pw@images.shop-cdn.example/a.png", id="credentials"),
            pytest.param("ftp://images.shop-cdn.example/a.png", id="other-scheme"),
        ],
    )
    def test_unsafe_other_sites_are_refused(self, url: str) -> None:
        """Other sites are reached only over https, on port 443, under a dotted name."""
        with pytest.raises(UrlNotAllowedError):
            self._sites(MAX_PICTURE_SITES).check(url)

    def test_no_more_other_sites_than_the_limit(self) -> None:
        """The first ``max_other_sites`` other sites are taken in; later ones are refused."""
        sites = self._sites(2)
        assert sites.check("https://one.example/a.png")
        assert sites.check("https://two.example/a.png")
        with pytest.raises(UrlNotAllowedError):
            sites.check("https://three.example/a.png")
        assert sites.check("https://one.example/b.png") == "https://one.example/b.png"

    def test_closing_a_site_leaves_the_others_open(self) -> None:
        """``close`` closes the site of one address only."""
        sites = self._sites(MAX_PICTURE_SITES)
        sites.check(SERVER_PICTURE)
        sites.close(SERVER_PICTURE)
        assert sites.is_closed("https://images.shop-cdn.example/b.png")
        assert not sites.is_closed(HOME_PICTURE)

    def test_each_site_has_its_own_gate_and_fetcher(self) -> None:
        """The gate and the fetcher of a site are made once and differ between sites."""
        sites = self._sites(MAX_PICTURE_SITES)
        sites.check(SERVER_PICTURE)
        assert sites.robots_for(HOME_PICTURE) is sites.robots_for(PAGE_URL)
        assert sites.robots_for(HOME_PICTURE) is not sites.robots_for(SERVER_PICTURE)
        assert sites.fetcher_for(SERVER_PICTURE) is sites.fetcher_for(SERVER_PICTURE)
        assert sites.fetcher_for(HOME_PICTURE) is not sites.fetcher_for(SERVER_PICTURE)

    def test_unknown_site_has_no_gate(self) -> None:
        """Asking for the gate of a site that was never accepted is a programming error."""
        with pytest.raises(ValueError, match="not a site of this download"):
            self._sites(MAX_PICTURE_SITES).robots_for("https://never.example/a.png")

    def test_limit_out_of_range_is_refused(self) -> None:
        """More other sites than ``MAX_PICTURE_SITES`` cannot be asked for."""
        with pytest.raises(ValueError, match="max_other_sites"):
            self._sites(MAX_PICTURE_SITES + 1)

    def _sites(self, max_other_sites: int) -> DownloadSites:
        """The sites of a download from ``PAGE_URL``, on a session that is never used."""
        return DownloadSites(
            requests.Session(),
            PAGE_URL,
            FileNamer(),
            CancelFlag(),
            FILE_TIMEOUT_SECONDS,
            MAX_FILE_BYTES,
            max_other_sites,
        )

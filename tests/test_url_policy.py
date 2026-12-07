from typing import Final

import pytest
from scrapelab.core.errors import UrlNotAllowedError
from scrapelab.core.limits import MAX_URL_LENGTH
from scrapelab.core.policy.url_policy import UrlPolicy

START_URL: Final[str] = "https://Books.Example.com/catalogue/page-1.html"
LOCAL_START_URL: Final[str] = "http://127.0.0.1:8765/index.html"


class TestUrlPolicyStart:
    """Checks which start addresses a run may begin with."""

    def test_start_address_is_normalised(self) -> None:
        """Scheme and host are lower-cased and the fragment is dropped."""
        policy = UrlPolicy("HTTPS://Books.Example.COM/catalogue/page-1.html#top")
        assert policy.start_url == "https://books.example.com/catalogue/page-1.html"
        assert policy.allowed_host == "books.example.com"

    def test_path_case_and_query_are_kept(self) -> None:
        """Only scheme and host are case-insensitive; path and query stay as typed."""
        policy = UrlPolicy("http://example.com/Search?Q=Books&page=2")
        assert policy.start_url == "http://example.com/Search?Q=Books&page=2"

    def test_empty_path_becomes_root(self) -> None:
        """A bare host is the same address as its root page."""
        assert UrlPolicy("https://example.com").start_url == "https://example.com/"

    def test_surrounding_whitespace_is_ignored(self) -> None:
        """Spaces pasted around the address do not matter."""
        assert UrlPolicy("  https://example.com/a  ").start_url == "https://example.com/a"

    def test_local_start_address_is_allowed(self) -> None:
        """A loopback address is accepted when the user typed it, port included."""
        policy = UrlPolicy(LOCAL_START_URL)
        assert policy.allowed_host == "127.0.0.1"
        assert policy.start_url == LOCAL_START_URL

    @pytest.mark.parametrize(
        "url",
        [
            "ftp://example.com/file.txt",
            "file:///etc/passwd",
            "file://localhost/C:/Windows/win.ini",
            "javascript:alert(1)",
            "data:text/html,<p>hi</p>",
            "mailto:someone@example.com",
            "example.com/page",
            "/catalogue/page-1.html",
            "",
        ],
    )
    def test_other_schemes_and_relative_addresses_are_refused(self, url: str) -> None:
        """Only absolute http and https addresses can start a run."""
        with pytest.raises(UrlNotAllowedError):
            UrlPolicy(url)

    @pytest.mark.parametrize(
        "url",
        [
            "https://user:secret@example.com/",
            "https://user@example.com/",
            "https://:secret@example.com/",
            "https://@example.com/",
        ],
    )
    def test_credentials_are_refused(self, url: str) -> None:
        """An address carrying a user name or password is refused."""
        with pytest.raises(UrlNotAllowedError, match="credentials"):
            UrlPolicy(url)

    def test_address_at_the_length_limit_is_allowed(self) -> None:
        """An address of exactly ``MAX_URL_LENGTH`` characters is accepted."""
        prefix = "https://example.com/"
        url = prefix + "a" * (MAX_URL_LENGTH - len(prefix))
        assert UrlPolicy(url).start_url == url

    def test_address_over_the_length_limit_is_refused(self) -> None:
        """An address longer than ``MAX_URL_LENGTH`` characters is refused."""
        prefix = "https://example.com/"
        with pytest.raises(UrlNotAllowedError, match="longer"):
            UrlPolicy(prefix + "a" * (MAX_URL_LENGTH - len(prefix) + 1))

    @pytest.mark.parametrize("url", ["https://", "http:///path", "https://:8080/"])
    def test_address_without_host_is_refused(self, url: str) -> None:
        """An address must name a host."""
        with pytest.raises(UrlNotAllowedError, match="host"):
            UrlPolicy(url)

    @pytest.mark.parametrize(
        "url", ["http://[::1/", "http://example.com:99999/", "http://example.com:port/"]
    )
    def test_malformed_address_is_refused(self, url: str) -> None:
        """An address Python cannot parse, or with an impossible port, is refused."""
        with pytest.raises(UrlNotAllowedError):
            UrlPolicy(url)

    def test_control_characters_are_refused(self) -> None:
        """Hidden line breaks or tabs inside an address are refused, not silently removed."""
        with pytest.raises(UrlNotAllowedError, match="control"):
            UrlPolicy("https://example.com/a\nb")


class TestUrlPolicyCheck:
    """Checks the same-host rule for every address after the start."""

    def test_same_host_is_accepted_in_any_case(self) -> None:
        """Host names are compared without regard to case."""
        policy = UrlPolicy(START_URL)
        assert policy.check("https://BOOKS.example.com/x") == "https://books.example.com/x"

    def test_scheme_change_on_the_same_host_is_accepted(self) -> None:
        """Moving from https to http on the same host keeps the run on its site."""
        policy = UrlPolicy(START_URL)
        assert policy.check("http://books.example.com/") == "http://books.example.com/"

    @pytest.mark.parametrize(
        "url",
        [
            "https://example.com/",
            "https://evil.example.com/",
            "https://books.example.com.evil.net/",
            "https://other.host/catalogue/page-1.html",
        ],
    )
    def test_other_hosts_are_refused(self, url: str) -> None:
        """Parent domains, sibling hosts and look-alike hosts are other sites."""
        policy = UrlPolicy(START_URL)
        with pytest.raises(UrlNotAllowedError, match="may only visit"):
            policy.check(url)

    def test_localhost_and_loopback_address_are_different_hosts(self) -> None:
        """Hosts are compared literally; no name is resolved."""
        policy = UrlPolicy(LOCAL_START_URL)
        with pytest.raises(UrlNotAllowedError):
            policy.check("http://localhost:8765/index.html")

    def test_public_start_cannot_reach_local_addresses(self) -> None:
        """A page on a public site can never lead the run to a local address."""
        policy = UrlPolicy(START_URL)
        with pytest.raises(UrlNotAllowedError):
            policy.check("http://127.0.0.1/admin")

    def test_fragment_is_removed(self) -> None:
        """Two addresses that differ only in their fragment are one page."""
        policy = UrlPolicy(START_URL)
        checked = policy.check("https://books.example.com/a?b=1#c")
        assert checked == "https://books.example.com/a?b=1"

    def test_refusal_applies_after_start(self) -> None:
        """Every rule of the start address also applies to later addresses."""
        policy = UrlPolicy(START_URL)
        with pytest.raises(UrlNotAllowedError, match="credentials"):
            policy.check("https://user@books.example.com/")


class TestUrlPolicyResolve:
    """Checks how links found on a page are joined and checked."""

    def test_relative_link_is_joined_to_its_page(self) -> None:
        """A relative link points beside the page it was found on."""
        policy = UrlPolicy(START_URL)
        resolved = policy.resolve(policy.start_url, "page-2.html")
        assert resolved == "https://books.example.com/catalogue/page-2.html"

    def test_parent_and_root_relative_links_are_joined(self) -> None:
        """Links starting with ``..`` or ``/`` resolve against the same host."""
        policy = UrlPolicy(START_URL)
        parent = policy.resolve(policy.start_url, "../index.html")
        root = policy.resolve(policy.start_url, "/about")
        assert parent == "https://books.example.com/index.html"
        assert root == "https://books.example.com/about"

    def test_query_only_link_keeps_the_page_path(self) -> None:
        """A link made of a query string changes only the query."""
        policy = UrlPolicy(START_URL)
        resolved = policy.resolve(policy.start_url, "?page=3")
        assert resolved == "https://books.example.com/catalogue/page-1.html?page=3"

    def test_link_whitespace_and_fragment_are_dropped(self) -> None:
        """Whitespace around an ``href`` and its fragment do not change the target."""
        policy = UrlPolicy(START_URL)
        resolved = policy.resolve(policy.start_url, "  page-2.html#reviews\n")
        assert resolved == "https://books.example.com/catalogue/page-2.html"

    def test_absolute_link_on_the_same_host_is_accepted(self) -> None:
        """An absolute link to the run's own host is allowed."""
        policy = UrlPolicy(START_URL)
        resolved = policy.resolve(policy.start_url, "https://books.example.com/x")
        assert resolved == "https://books.example.com/x"

    def test_protocol_relative_link_to_another_host_is_refused(self) -> None:
        """``//other.host/x`` takes the page's scheme but names another host."""
        policy = UrlPolicy(START_URL)
        with pytest.raises(UrlNotAllowedError, match="other.host"):
            policy.resolve(policy.start_url, "//other.host/x")

    def test_protocol_relative_link_to_the_same_host_is_accepted(self) -> None:
        """``//host/x`` on the run's own host is allowed."""
        policy = UrlPolicy(START_URL)
        resolved = policy.resolve(policy.start_url, "//books.example.com/x")
        assert resolved == "https://books.example.com/x"

    @pytest.mark.parametrize(
        "link",
        [
            "javascript:void(0)",
            "mailto:shop@books.example.com",
            "ftp://books.example.com/file",
            "https://evil.example.net/",
        ],
    )
    def test_links_leaving_the_site_are_refused(self, link: str) -> None:
        """Links to other schemes or hosts never become requests."""
        policy = UrlPolicy(START_URL)
        with pytest.raises(UrlNotAllowedError):
            policy.resolve(policy.start_url, link)

    def test_overlong_link_is_refused(self) -> None:
        """A link longer than ``MAX_URL_LENGTH`` is refused before joining."""
        policy = UrlPolicy(START_URL)
        with pytest.raises(UrlNotAllowedError, match="longer"):
            policy.resolve(policy.start_url, "a" * (MAX_URL_LENGTH + 1))

    def test_link_growing_past_the_limit_when_joined_is_refused(self) -> None:
        """The joined address is measured too, not only the link."""
        policy = UrlPolicy(START_URL)
        with pytest.raises(UrlNotAllowedError, match="longer"):
            policy.resolve(policy.start_url, "a" * (MAX_URL_LENGTH - 10))

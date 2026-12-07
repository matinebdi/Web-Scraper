from typing import Final
from urllib.parse import SplitResult, urljoin, urlsplit, urlunsplit

from scrapelab.core.errors import UrlNotAllowedError
from scrapelab.core.limits import MAX_URL_LENGTH

ALLOWED_SCHEMES: Final[frozenset[str]] = frozenset({"http", "https"})
FIRST_PRINTABLE_CODE: Final[int] = 0x20
DELETE_CODE: Final[int] = 0x7F
SHOWN_URL_CHARS: Final[int] = 120


class UrlPolicy:
    """Decides which addresses one run may request.

    An address is accepted only when it uses http or https, carries no user name or
    password, is at most ``MAX_URL_LENGTH`` characters long, names a host, and that host is
    the host of the start address. Hosts are compared case-insensitively and literally, so
    ``localhost`` and ``127.0.0.1`` are different hosts. A loopback or private host is
    reachable only when the user typed it as the start address.

    Attributes:
        start_url: The address the user typed, normalised.
        allowed_host: The only host this run may contact, in lower case.
    """

    def __init__(self, start_url: str) -> None:
        """Create the policy for one run.

        Args:
            start_url: The address the user typed; its host becomes the only allowed host.

        Raises:
            UrlNotAllowedError: If the start address itself is refused.
        """
        host, _ = self._address_of(self._split(start_url), start_url)
        self._allowed_host: Final[str] = host
        self._start_url: Final[str] = self.check(start_url)

    @property
    def start_url(self) -> str:
        """The address the user typed, normalised."""
        return self._start_url

    @property
    def allowed_host(self) -> str:
        """The only host this run may contact, in lower case."""
        return self._allowed_host

    def check(self, url: str) -> str:
        """Accept or refuse one absolute address.

        Args:
            url: Absolute address to request; surrounding whitespace is ignored.

        Returns:
            The address normalised: scheme and host in lower case, the port as a plain
            number, the fragment removed, and an empty path written as ``/``.

        Raises:
            UrlNotAllowedError: If the scheme is not http or https, the address carries
                credentials, is too long or malformed, has no host, or points at another host.
        """
        parts = self._split(url)
        host, netloc = self._address_of(parts, url)
        if host != self._allowed_host:
            message = f"{self._shown(url)} is on {host!r}; this run may only visit"
            raise UrlNotAllowedError(f"{message} {self._allowed_host!r}")
        return urlunsplit((parts.scheme, netloc, parts.path or "/", parts.query, ""))

    def resolve(self, base_url: str, link: str) -> str:
        """Join a link found on a page to that page's address, then check the result.

        Args:
            base_url: Absolute address of the page the link was found on.
            link: The link as written in the page: absolute, protocol-relative such as
                ``//host/path``, or relative.

        Returns:
            The absolute address the link points to, normalised as by ``check``.

        Raises:
            UrlNotAllowedError: If the joined address is refused, or the link is too long or
                malformed.
        """
        trimmed = link.strip()
        if len(trimmed) > MAX_URL_LENGTH:
            raise UrlNotAllowedError(f"link is longer than {MAX_URL_LENGTH} characters")
        try:
            joined = urljoin(base_url, trimmed)
        except ValueError as error:
            raise UrlNotAllowedError(f"link {self._shown(link)} is malformed") from error
        return self.check(joined)

    def _split(self, url: str) -> SplitResult:
        """Split an address into parts after the checks that need no host comparison.

        Raises:
            UrlNotAllowedError: If the address is too long, holds control characters, is
                malformed, uses another scheme, or carries credentials.
        """
        trimmed = url.strip()
        if len(trimmed) > MAX_URL_LENGTH:
            raise UrlNotAllowedError(f"address is longer than {MAX_URL_LENGTH} characters")
        if any(ord(char) < FIRST_PRINTABLE_CODE or ord(char) == DELETE_CODE for char in trimmed):
            raise UrlNotAllowedError(f"{self._shown(url)} contains control characters")
        try:
            parts = urlsplit(trimmed)
        except ValueError as error:
            raise UrlNotAllowedError(f"{self._shown(url)} is malformed") from error
        if parts.scheme not in ALLOWED_SCHEMES:
            raise UrlNotAllowedError(f"{self._shown(url)}: only http and https are allowed")
        if "@" in parts.netloc:
            raise UrlNotAllowedError(f"{self._shown(url)}: addresses with credentials are refused")
        return parts

    def _address_of(self, parts: SplitResult, url: str) -> tuple[str, str]:
        """Return the lower-case host and the normalised host-and-port of a split address.

        Raises:
            UrlNotAllowedError: If the address names no host or its port is not a valid number.
        """
        if not parts.hostname:
            raise UrlNotAllowedError(f"{self._shown(url)} names no host")
        try:
            port = parts.port
        except ValueError as error:
            raise UrlNotAllowedError(f"{self._shown(url)} has an invalid port") from error
        host = parts.hostname.lower()
        bracketed = f"[{host}]" if ":" in host else host
        netloc = bracketed if port is None else f"{bracketed}:{port}"
        return host, netloc

    def _shown(self, url: str) -> str:
        """Quote an address for an error message, cut to a readable length."""
        if len(url) <= SHOWN_URL_CHARS:
            return repr(url)
        return repr(url[:SHOWN_URL_CHARS] + "...")

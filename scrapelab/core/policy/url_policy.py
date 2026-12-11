import ipaddress
from collections.abc import Mapping
from types import MappingProxyType
from typing import Final
from urllib.parse import SplitResult, urljoin, urlsplit, urlunsplit

from scrapelab.core.errors import UrlNotAllowedError
from scrapelab.core.limits import MAX_URL_LENGTH

ALLOWED_SCHEMES: Final[frozenset[str]] = frozenset({"http", "https"})
DEFAULT_PORTS: Final[Mapping[str, int]] = MappingProxyType({"http": 80, "https": 443})
UPGRADE_FROM: Final[tuple[str, int]] = ("http", 80)
UPGRADE_TO: Final[tuple[str, int]] = ("https", 443)
SECURE_SCHEME: Final[str] = "https"
NAME_SEPARATOR: Final[str] = "."
DOT_SEGMENTS: Final[Mapping[str, str]] = MappingProxyType(
    {
        ".": ".",
        "%2e": ".",
        "..": "..",
        ".%2e": "..",
        "%2e.": "..",
        "%2e%2e": "..",
    }
)
PARENT_SEGMENT: Final[str] = ".."
PATH_SEPARATOR: Final[str] = "/"
AMBIGUOUS_PATH_PARTS: Final[tuple[str, ...]] = ("\\", "%5c", "%2f")
FIRST_PRINTABLE_CODE: Final[int] = 0x20
DELETE_CODE: Final[int] = 0x7F
SHOWN_URL_CHARS: Final[int] = 120


class UrlPolicy:
    """Decides which addresses one run may request.

    An address is accepted only when it uses http or https, carries no user name or
    password, is at most ``MAX_URL_LENGTH`` characters long, names a host, that host is
    the host of the start address, and its scheme and port are those of the start address.
    The one change allowed is the upgrade from plain http on port 80 to https on port 443;
    a start address on https is never followed back to plain http, and no other port is
    reached. Hosts are compared case-insensitively and as written, without resolving them,
    so ``localhost`` and ``127.0.0.1`` are different hosts and the policy cannot see which
    machine a name stands for. A loopback or private host is reachable only when the user
    typed it as the start address.

    ``check`` also resolves ``.`` and ``..`` path segments (RFC 3986, section 5.2.4),
    including their percent-encoded forms such as ``%2e%2e``, so the address robots.txt is
    asked about is exactly the address that is requested. A path holding a backslash, or
    an encoded slash or backslash (``%2F``, ``%5C``, in either case), is refused: servers
    and browsers read those as folder separators in different ways, and robots.txt does
    not, so such a path could reach a folder robots.txt forbids.

    Attributes:
        start_url: The address the user typed, normalised.
        allowed_host: The only host this run may contact, in lower case.
    """

    def __init__(self, start_url: str) -> None:
        """Create the policy for one run.

        Args:
            start_url: The address the user typed; its host, scheme and port become the
                only ones allowed.

        Raises:
            UrlNotAllowedError: If the start address itself is refused.
        """
        parts = self._split(start_url)
        host, _, port = self._address_of(parts, start_url)
        origin = (parts.scheme, port)
        origins = {origin, UPGRADE_TO} if origin == UPGRADE_FROM else {origin}
        self._allowed_host: Final[str] = host
        self._allowed_origins: Final[frozenset[tuple[str, int]]] = frozenset(origins)
        self._start_url: Final[str] = self.check(start_url)

    @classmethod
    def for_public_site(cls, url: str) -> "UrlPolicy":
        """Create the policy of a site the user did not type: one a page or a redirect names.

        Such a site is reached only over https on its usual port and only under a host
        name with a dot in it, never a bare name or a numeric address, so a page or a
        redirect cannot send the program to a machine of the user's own network.

        Args:
            url: An absolute address on that site.

        Returns:
            The policy that allows https on port 443 on the host of ``url`` and nothing else.

        Raises:
            UrlNotAllowedError: If ``url`` is malformed, is not an https address, or its
                host is a bare name or a numeric address.
        """
        try:
            parts = urlsplit(url.strip())
            host = (parts.hostname or "").lower()
        except ValueError as error:
            raise UrlNotAllowedError("the address of the other site is malformed") from error
        named = NAME_SEPARATOR in host and not cls._is_number(host)
        if parts.scheme.lower() != SECURE_SCHEME or not named:
            message = f"{host!r} is not reached: another site is visited only over https,"
            raise UrlNotAllowedError(f"{message} under a host name with a dot in it")
        return cls(f"{SECURE_SCHEME}://{host}/")

    @staticmethod
    def _is_number(host: str) -> bool:
        """Whether a host is written as a numeric address (IPv4 or IPv6)."""
        try:
            ipaddress.ip_address(host)
        except ValueError:
            return False
        return True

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
            number, the fragment removed, ``.`` and ``..`` path segments resolved (also
            when percent-encoded), and an empty path written as ``/``. This is the address
            to check against robots.txt and to request.

        Raises:
            UrlNotAllowedError: If the scheme is not http or https, the address carries
                credentials, is too long or malformed, has no host, points at another host,
                uses another scheme or port than the start address (other than the
                upgrade from http on port 80 to https on port 443), or its path holds a
                backslash, ``%2F`` or ``%5C``.
        """
        parts = self._split(url)
        host, netloc, port = self._address_of(parts, url)
        if any(part in parts.path.lower() for part in AMBIGUOUS_PATH_PARTS):
            message = f"{self._shown(url)} is refused: its path holds a backslash or an encoded"
            raise UrlNotAllowedError(f"{message} slash, which sites read in different ways")
        if host != self._allowed_host:
            message = f"{self._shown(url)} is on {host!r}; this run may only visit"
            raise UrlNotAllowedError(f"{message} {self._allowed_host!r}")
        if (parts.scheme, port) not in self._allowed_origins:
            allowed = " or ".join(
                f"{scheme} on port {number}" for scheme, number in sorted(self._allowed_origins)
            )
            message = f"{self._shown(url)} uses {parts.scheme} on port {port}"
            raise UrlNotAllowedError(f"{message}; this run may only use {allowed}")
        path = self._without_dot_segments(parts.path)
        return urlunsplit((parts.scheme, netloc, path, parts.query, ""))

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

    def _address_of(self, parts: SplitResult, url: str) -> tuple[str, str, int]:
        """Return the lower-case host, the normalised host-and-port and the port in use.

        The port in use is the one written in the address, or else the scheme's default.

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
        return host, netloc, DEFAULT_PORTS[parts.scheme] if port is None else port

    def _without_dot_segments(self, path: str) -> str:
        """Resolve the ``.`` and ``..`` segments of an absolute path, as RFC 3986 does.

        A segment counts as a dot segment also when its dots are percent-encoded
        (``%2e``, in either case), because a server decodes them before it resolves the
        path. A ``..`` at the root stays at the root, and a path that ends in a dot
        segment ends with ``/``. An empty path becomes ``/``.
        """
        segments = path.split(PATH_SEPARATOR)
        if path.startswith(PATH_SEPARATOR):
            segments = segments[1:]
        kept: list[str] = []
        for segment in segments:
            dots = DOT_SEGMENTS.get(segment.lower(), "")
            if dots == PARENT_SEGMENT and kept:
                kept.pop()
            elif not dots:
                kept.append(segment)
        if segments and segments[-1].lower() in DOT_SEGMENTS:
            kept.append("")
        return PATH_SEPARATOR + PATH_SEPARATOR.join(kept)

    def _shown(self, url: str) -> str:
        """Quote an address for an error message, cut to a readable length."""
        if len(url) <= SHOWN_URL_CHARS:
            return repr(url)
        return repr(url[:SHOWN_URL_CHARS] + "...")

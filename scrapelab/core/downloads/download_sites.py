import ipaddress
from typing import Final
from urllib.parse import urlsplit

import requests

from scrapelab.core.crawl.cancel_flag import CancelFlag
from scrapelab.core.downloads.file_fetcher import FileFetcher
from scrapelab.core.downloads.file_namer import FileNamer
from scrapelab.core.errors import UrlNotAllowedError
from scrapelab.core.limits import MAX_PICTURE_SITES
from scrapelab.core.policy.robots_gate import RobotsGate
from scrapelab.core.policy.robots_rule_finder import RobotsRuleFinder
from scrapelab.core.policy.url_policy import UrlPolicy

SECURE_SCHEME: Final[str] = "https"
NAME_SEPARATOR: Final[str] = "."


class DownloadSites:
    """The sites one download may take files from, each held to its own rules.

    The home site is the site of the page the files were listed on. A download of
    pictures may also take them from other sites, because most pages keep their pictures
    on a separate image server: at most ``max_other_sites`` of them, in the order their
    addresses are first checked. Another site is accepted only over https on its usual
    port and only under a host name with a dot in it, never a bare name or a numeric
    address, so a page cannot send the program to a machine of the user's own network.

    Every site gets its own ``UrlPolicy``, ``RobotsGate`` and ``FileFetcher``, made when
    first needed: an address and each of its redirect hops stay on the site of the
    address, and that site's robots.txt is asked before anything is requested from it. A
    site whose robots.txt cannot be read is closed with ``close``; the download then
    leaves its other files alone.

    Attributes:
        max_other_sites: Most sites besides the home site files are taken from.
    """

    def __init__(
        self,
        session: requests.Session,
        page_url: str,
        namer: FileNamer,
        cancel: CancelFlag,
        timeout_seconds: float,
        max_file_bytes: int,
        max_other_sites: int = 0,
    ) -> None:
        """Create the sites of one download; nothing is requested yet.

        Args:
            session: HTTP session every request is made with; owned by the caller.
            page_url: Address of the page the files were listed on; its site is home.
            namer: Gives each saved file its name, whichever site it comes from.
            cancel: The download's stop request.
            timeout_seconds: Longest time one request for a file may take, in seconds.
            max_file_bytes: Most bytes one file may have.
            max_other_sites: Most sites besides the home site, from 0 (home only) to
                ``MAX_PICTURE_SITES``.

        Raises:
            ValueError: If ``max_other_sites`` is out of range.
            UrlNotAllowedError: If ``page_url`` is not an address a run may start at.
        """
        if not 0 <= max_other_sites <= MAX_PICTURE_SITES:
            message = f"max_other_sites must be between 0 and {MAX_PICTURE_SITES}"
            raise ValueError(f"{message}, got {max_other_sites}")
        home = UrlPolicy(page_url)
        self._session: Final[requests.Session] = session
        self._namer: Final[FileNamer] = namer
        self._cancel: Final[CancelFlag] = cancel
        self._timeout_seconds: Final[float] = timeout_seconds
        self._max_file_bytes: Final[int] = max_file_bytes
        self._max_other_sites: Final[int] = max_other_sites
        self._home: Final[UrlPolicy] = home
        self._policies: Final[dict[str, UrlPolicy]] = {home.allowed_host: home}
        self._gates: Final[dict[str, RobotsGate]] = {}
        self._fetchers: Final[dict[str, FileFetcher]] = {}
        self._closed: Final[set[str]] = set()

    @property
    def max_other_sites(self) -> int:
        """Most sites besides the home site files are taken from."""
        return self._max_other_sites

    def check(self, url: str) -> str:
        """Accept an address on the home site or on one of the other sites allowed.

        Args:
            url: Absolute address of a file.

        Returns:
            The address as the policy of its site normalises it.

        Raises:
            UrlNotAllowedError: If no site of this download may be asked for the address;
                the message is the home site's refusal.
        """
        try:
            return self._home.check(url)
        except UrlNotAllowedError:
            other = self._other_policy(url)
            if other is None:
                raise
            return other.check(url)

    def is_home(self, address: str) -> bool:
        """Tell the home site from the other sites.

        Args:
            address: An address accepted by ``check``.

        Returns:
            Whether the address is on the home site.
        """
        return self._host(address) == self._home.allowed_host

    def close(self, address: str) -> None:
        """Take nothing more from one site.

        Args:
            address: An address accepted by ``check``; its site is closed.
        """
        self._closed.add(self._host(address))

    def is_closed(self, address: str) -> bool:
        """Tell whether a site was closed with ``close``.

        Args:
            address: An address accepted by ``check``.

        Returns:
            Whether the site of the address was closed.
        """
        return self._host(address) in self._closed

    def robots_for(self, address: str) -> RobotsGate:
        """The robots gate of the site an address is on.

        Args:
            address: An address accepted by ``check``.

        Returns:
            The site's gate, made on the first call for that site.

        Raises:
            ValueError: If the address is on no site of this download.
            UrlNotAllowedError: If the site's own robots.txt address is refused.
        """
        host = self._host(address)
        gate = self._gates.get(host)
        if gate is None:
            policy = self._policy_of(host)
            gate = RobotsGate(self._session, policy, RobotsRuleFinder(), self._cancel)
            self._gates[host] = gate
        return gate

    def fetcher_for(self, address: str) -> FileFetcher:
        """The fetcher that saves files from the site an address is on.

        Args:
            address: An address accepted by ``check``.

        Returns:
            The site's fetcher, made on the first call for that site.

        Raises:
            ValueError: If the address is on no site of this download.
            UrlNotAllowedError: If the site's own robots.txt address is refused.
        """
        host = self._host(address)
        fetcher = self._fetchers.get(host)
        if fetcher is None:
            fetcher = FileFetcher(
                self._session,
                self._policy_of(host),
                self.robots_for(address),
                self._namer,
                self._cancel,
                self._timeout_seconds,
                self._max_file_bytes,
            )
            self._fetchers[host] = fetcher
        return fetcher

    def _policy_of(self, host: str) -> UrlPolicy:
        """The policy of a site of this download.

        Raises:
            ValueError: If the host is not one of this download's sites.
        """
        policy = self._policies.get(host)
        if policy is None:
            raise ValueError(f"{host!r} is not a site of this download")
        return policy

    def _other_policy(self, url: str) -> UrlPolicy | None:
        """The policy of the other site an address is on, or None when it has none.

        A site not seen before is taken in while fewer than ``max_other_sites`` are.
        """
        host = self._other_host(url)
        if host is None:
            return None
        known = self._policies.get(host)
        if known is not None:
            return known
        if len(self._policies) > self._max_other_sites:
            return None
        try:
            policy = UrlPolicy(f"{SECURE_SCHEME}://{host}/")
        except UrlNotAllowedError:
            return None
        self._policies[host] = policy
        return policy

    def _other_host(self, url: str) -> str | None:
        """Host of an https address under a dotted name, in lower case, or None."""
        try:
            parts = urlsplit(url.strip())
            host = (parts.hostname or "").lower()
        except ValueError:
            return None
        if parts.scheme.lower() != SECURE_SCHEME or NAME_SEPARATOR not in host:
            return None
        try:
            ipaddress.ip_address(host)
        except ValueError:
            return host
        return None

    def _host(self, address: str) -> str:
        """Host of an address, in lower case; empty when it cannot be read."""
        try:
            return (urlsplit(address).hostname or "").lower()
        except ValueError:
            return ""

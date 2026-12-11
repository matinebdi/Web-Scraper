import math
from collections.abc import Mapping
from http import HTTPStatus
from types import MappingProxyType
from typing import Final
from urllib.parse import urljoin

import requests
from protego import Protego
from urllib3.exceptions import HTTPError as TransportError

from scrapelab.core.crawl.cancel_flag import CancelFlag
from scrapelab.core.errors import (
    RobotsUnavailableError,
    RunCancelledError,
    ScraperError,
    UrlNotAllowedError,
)
from scrapelab.core.limits import MAX_REDIRECTS, REQUEST_TIMEOUT_SECONDS, USER_AGENT
from scrapelab.core.models import RobotsVerdict
from scrapelab.core.policy.robots_rule_finder import RobotsRuleFinder
from scrapelab.core.policy.url_policy import UrlPolicy
from scrapelab.core.sources.guarded_adapter import GuardedAdapter
from scrapelab.core.sources.request_failure_wording import RequestFailureWording
from scrapelab.core.sources.request_guard import RequestGuard

ROBOTS_PATH: Final[str] = "/robots.txt"
MAX_ROBOTS_BYTES: Final[int] = 512_000
READ_CHUNK_BYTES: Final[int] = 65_536
ROBOTS_ENCODING: Final[str] = "utf-8-sig"
REQUEST_HEADERS: Final[Mapping[str, str]] = MappingProxyType({"User-Agent": USER_AGENT})
REDIRECT_STATUSES: Final[frozenset[int]] = frozenset({301, 302, 303, 307, 308})
SUCCESS_STATUSES: Final[range] = range(200, 300)
CLIENT_ERROR_STATUSES: Final[range] = range(400, 500)
FIRST_ERROR_STATUS: Final[int] = 400


class RobotsGate:
    """Reads a site's robots.txt once per run and answers whether an address may be requested.

    The file is downloaded on the first ``check()`` from the root of the run's host, with
    this program's user agent. Redirects are followed one hop at a time, at most
    ``MAX_REDIRECTS``. A hop stays on the site or, as RFC 9309 asks of a crawler, goes
    on to another site that ``UrlPolicy.for_public_site`` allows (https, a host name
    with a dot in it); the rules found at the end of the redirects are the site's rules.
    Each hop has
    ``timeout_seconds`` in all, from sending the request to the last byte read, and ends
    at once when the user presses Stop: a ``RequestGuard`` watches every hop and cuts its
    connection when the time is up or the run's ``CancelFlag`` is raised, also while the
    server is still trickling its headers, so a slow server cannot hold the run longer.
    At most ``MAX_ROBOTS_BYTES`` of the body are read; a longer file is cut after its
    last complete line within that size, as RFC 9309 allows.

    What the download gives is kept for the rest of the run: a 2xx answer is the rule file,
    and a 4xx answer (other than 429) means the site has none, so every address is allowed.
    A failure is not kept: a 5xx or 429 answer, an answer over its time, a connection
    error, an unreadable, refused or endless redirect raise ``RobotsUnavailableError``
    with the reason in plain words (``RequestFailureWording``), so nothing is
    requested, and the next ``check()`` tries again. Stop raises ``RunCancelledError``
    instead, also when it ends a request under way. Protego makes every decision;
    ``RobotsRuleFinder`` only finds the lines to show.

    The HTTP session belongs to the caller; a ``GuardedAdapter`` is mounted on it for
    http and https unless one is there, so the guard can cut its requests.
    """

    def __init__(
        self,
        session: requests.Session,
        policy: UrlPolicy,
        rule_finder: RobotsRuleFinder,
        cancel: CancelFlag | None = None,
        timeout_seconds: float = REQUEST_TIMEOUT_SECONDS,
    ) -> None:
        """Create the gate for one run; nothing is downloaded until the first check.

        Args:
            session: HTTP session the robots.txt is downloaded with; owned by the caller.
                A ``GuardedAdapter`` is mounted on it for http and https unless one is.
            policy: The run's policy; it locates robots.txt and checks every address and hop.
            rule_finder: Finds the robots.txt lines shown with each verdict.
            cancel: The run's stop request, looked at before every hop and watched while
                a request is under way. None gives the gate a flag of its own that is
                never raised, for callers that have no run to stop.
            timeout_seconds: Longest time one request for robots.txt may take in all, in
                seconds; tests pass a shorter one. Must be positive and finite.

        Raises:
            ValueError: If ``timeout_seconds`` is not positive and finite.
            UrlNotAllowedError: If the policy refuses the robots.txt address of its own host.
        """
        if not (math.isfinite(timeout_seconds) and timeout_seconds > 0):
            raise ValueError(f"timeout_seconds must be positive and finite, got {timeout_seconds}")
        GuardedAdapter.install(session)
        self._session: Final[requests.Session] = session
        self._policy: Final[UrlPolicy] = policy
        self._rule_finder: Final[RobotsRuleFinder] = rule_finder
        self._cancel: Final[CancelFlag] = CancelFlag() if cancel is None else cancel
        self._timeout_seconds: Final[float] = timeout_seconds
        self._robots_url: str = policy.resolve(policy.start_url, ROBOTS_PATH)
        self._robots_text: str = ""
        self._parser: Protego | None = None

    def check(self, url: str) -> RobotsVerdict:
        """Answer whether robots.txt lets this program request an address.

        Args:
            url: Absolute address about to be requested.

        Returns:
            The verdict for the address as normalised by the policy, with where robots.txt
            was read from and the lines that decided it; the lines are empty when the site
            has no robots.txt or no rule matches.

        Raises:
            UrlNotAllowedError: If the policy refuses the address; nothing is downloaded then.
            RobotsUnavailableError: If robots.txt has not been read yet and cannot be read now.
            RunCancelledError: If robots.txt has not been read yet and the run's flag is
                raised before or while it is downloaded.
        """
        address = self._policy.check(url)
        parser = self._parser
        if parser is None:
            parser = self._load()
        allowed = parser.can_fetch(address, USER_AGENT)
        rule = self._rule_finder.find(self._robots_text, address)
        return RobotsVerdict(url=address, allowed=allowed, robots_url=self._robots_url, rule=rule)

    def _load(self) -> Protego:
        """Download robots.txt, then parse and keep it for the rest of the run.

        Raises:
            RobotsUnavailableError: If the file cannot be read; nothing is kept then.
            RunCancelledError: If the run's flag is raised; nothing is kept then.
        """
        text = self._download()
        parser = Protego.parse(text)
        self._robots_text = text
        self._parser = parser
        return parser

    def _download(self) -> str:
        """Fetch robots.txt, following at most ``MAX_REDIRECTS`` redirects by hand.

        Returns:
            The text of the file, or an empty string when the site answers 4xx.

        Raises:
            RobotsUnavailableError: If the server fails, the request fails, or a redirect is
                refused or one too many.
            RunCancelledError: If the run's flag is raised before or during a hop.
        """
        address = self._robots_url
        policy = self._policy
        for _ in range(MAX_REDIRECTS + 1):
            if self._cancel.is_cancelled:
                raise RunCancelledError(f"the run was stopped before {address} was read")
            guard = RequestGuard(self._cancel, self._timeout_seconds)
            with guard, self._request(address, guard) as response:
                status = response.status_code
                if status not in REDIRECT_STATUSES:
                    text = self._text_of(address, response, guard)
                    self._robots_url = address
                    return text
                address, policy = self._next_hop(address, response, policy)
        message = f"{self._robots_url} redirects more than {MAX_REDIRECTS} times"
        raise RobotsUnavailableError(message)

    def _request(self, address: str, guard: RequestGuard) -> requests.Response:
        """Send one GET for robots.txt without following redirects.

        Raises:
            RobotsUnavailableError: If the request fails, times out, cannot connect, or its
                answer, a redirect address included, cannot be read.
            RunCancelledError: If the run's flag is raised while the request is under way.
        """
        try:
            return self._session.get(
                address,
                headers=REQUEST_HEADERS,
                timeout=self._timeout_seconds,
                allow_redirects=False,
                stream=True,
            )
        except (requests.RequestException, TransportError, OSError, ValueError) as error:
            raise self._failure(address, guard, error) from error

    def _failure(self, address: str, guard: RequestGuard, error: Exception) -> ScraperError:
        """Turn an error of a request or a read into the project error that explains it.

        Returns:
            ``RunCancelledError`` when the run's flag is raised, ``RobotsUnavailableError``
            saying the time ran out when the guard cut the request or its time is up, and
            otherwise ``RobotsUnavailableError`` with the failure in plain words.
        """
        interrupted = self._interruption(address, guard)
        if interrupted is not None:
            return interrupted
        return RobotsUnavailableError(RequestFailureWording.describe(address, error))

    def _interruption(self, address: str, guard: RequestGuard) -> ScraperError | None:
        """The error for a download the user stopped or whose time is up, or None."""
        if self._cancel.is_cancelled:
            return RunCancelledError(f"the run was stopped while {address} was being read")
        if guard.tripped or guard.expired:
            return RobotsUnavailableError(
                f"{address} took longer than {self._timeout_seconds} s in all"
            )
        return None

    def _next_hop(
        self, address: str, response: requests.Response, policy: UrlPolicy
    ) -> tuple[str, UrlPolicy]:
        """Return the address a redirect points to and the policy of the site it is on.

        Args:
            address: The address that answered with the redirect.
            response: Its answer.
            policy: The policy of the site ``address`` is on.

        Returns:
            The target, normalised, with ``policy`` when it stays on the same site, or
            with the policy of the other public site it leads to.

        Raises:
            RobotsUnavailableError: If the redirect has no target, or the target is on
                neither the same site nor another site that may be visited.
        """
        location = response.headers.get("Location")
        if not location:
            raise RobotsUnavailableError(f"{address} redirects without a Location header")
        try:
            return policy.resolve(address, location), policy
        except UrlNotAllowedError:
            return self._other_site_hop(address, location)

    def _other_site_hop(self, address: str, location: str) -> tuple[str, UrlPolicy]:
        """Return a redirect target on another public site, with that site's policy.

        Raises:
            RobotsUnavailableError: If the target is not on a site that may be visited.
        """
        try:
            target = urljoin(address, location.strip())
            other = UrlPolicy.for_public_site(target)
            return other.check(target), other
        except (UrlNotAllowedError, ValueError) as error:
            raise RobotsUnavailableError(f"{address} redirects to a refused address") from error

    def _text_of(self, address: str, response: requests.Response, guard: RequestGuard) -> str:
        """Turn a final answer into the robots.txt text.

        Raises:
            RobotsUnavailableError: If the status is a server error, 429, or not a
                success or client error, or the body cannot be read within the guard's time.
            RunCancelledError: If the run's flag is raised while the body is read.
        """
        status = response.status_code
        is_missing = status in CLIENT_ERROR_STATUSES and status != HTTPStatus.TOO_MANY_REQUESTS
        if is_missing:
            return ""
        if status < FIRST_ERROR_STATUS and status not in SUCCESS_STATUSES:
            raise RobotsUnavailableError(f"{address} answered with unexpected status {status}")
        if status not in SUCCESS_STATUSES:
            reason = response.reason or ""
            raise RobotsUnavailableError(
                RequestFailureWording.describe_status(address, status, reason)
            )
        body = self._read_body(address, response, guard)
        text = body[:MAX_ROBOTS_BYTES].decode(ROBOTS_ENCODING, errors="replace")
        if len(body) > MAX_ROBOTS_BYTES:
            text = text.rpartition("\n")[0]
        return text

    def _read_body(self, address: str, response: requests.Response, guard: RequestGuard) -> bytes:
        """Read the body up to one byte past ``MAX_ROBOTS_BYTES``, abandoning the rest.

        Each step reads what has arrived, at most ``READ_CHUNK_BYTES``, so the clock and
        the stop request are looked at between steps; a step that waits too long is cut
        by the guard. A body the guard cut short is never kept.

        Returns:
            The body; longer than ``MAX_ROBOTS_BYTES`` only when the file is longer.

        Raises:
            RobotsUnavailableError: If the connection fails while the body is read, or the
                guard's time runs out first.
            RunCancelledError: If the run's flag is raised while the body is read.
        """
        body = bytearray()
        wanted = MAX_ROBOTS_BYTES + 1
        try:
            # Every step but the last adds at least one byte, so wanted + 1 steps suffice.
            for _ in range(wanted + 1):
                self._stop_if_interrupted(address, guard)
                chunk = response.raw.read1(READ_CHUNK_BYTES, decode_content=True)
                body.extend(chunk[: wanted - len(body)])
                if not chunk or len(body) >= wanted:
                    break
        except (TransportError, requests.RequestException, OSError, ValueError) as error:
            raise self._failure(address, guard, error) from error
        self._stop_if_interrupted(address, guard)
        return bytes(body)

    def _stop_if_interrupted(self, address: str, guard: RequestGuard) -> None:
        """Raise when the user stopped the run or the download's time is up.

        Raises:
            RunCancelledError: If the run's flag is raised.
            RobotsUnavailableError: If the guard cut the download or its time is up.
        """
        interrupted = self._interruption(address, guard)
        if interrupted is not None:
            raise interrupted

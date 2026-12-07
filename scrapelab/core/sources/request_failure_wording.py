import http.client
import logging
import socket
import ssl
from collections.abc import Mapping
from types import MappingProxyType
from typing import Final
from urllib.parse import urlsplit

import requests
from urllib3.exceptions import DecodeError as TransportDecodeError
from urllib3.exceptions import NameResolutionError, NewConnectionError, ProtocolError
from urllib3.exceptions import SSLError as TransportSslError
from urllib3.exceptions import TimeoutError as TransportTimeoutError

MAX_CAUSE_DEPTH: Final[int] = 12
LOGGER: Final[logging.Logger] = logging.getLogger(__name__)
TLS_ERRORS: Final[tuple[type[BaseException], ...]] = (
    ssl.SSLError,
    ssl.CertificateError,
    TransportSslError,
    requests.exceptions.SSLError,
)
NAME_ERRORS: Final[tuple[type[BaseException], ...]] = (NameResolutionError, socket.gaierror)
CONNECT_ERRORS: Final[tuple[type[BaseException], ...]] = (
    NewConnectionError,
    ConnectionRefusedError,
)
TIMEOUT_ERRORS: Final[tuple[type[BaseException], ...]] = (
    requests.exceptions.Timeout,
    TransportTimeoutError,
    TimeoutError,
)
UNREADABLE_ERRORS: Final[tuple[type[BaseException], ...]] = (
    requests.exceptions.ContentDecodingError,
    TransportDecodeError,
    ValueError,
    UnicodeError,
    http.client.HTTPException,
)
BROKEN_ERRORS: Final[tuple[type[BaseException], ...]] = (ProtocolError, ConnectionError)
REFUSED_MEANING: Final[str] = (
    "the site refused the request, as many sites do for automated visitors, "
    "and this program does not try to get around that"
)
STATUS_MEANINGS: Final[Mapping[int, str]] = MappingProxyType(
    {
        401: REFUSED_MEANING,
        403: REFUSED_MEANING,
        404: "the page does not exist",
        410: "the page does not exist any more",
        429: (
            "the site says it is receiving too many requests; "
            "try again later with a longer delay between pages"
        ),
    }
)
SERVER_ERROR_STATUSES: Final[range] = range(500, 600)
SERVER_TROUBLE: Final[str] = "the site has a problem of its own right now"
CLIENT_TROUBLE: Final[str] = "the site did not accept the request"


class RequestFailureWording:
    """Words why an HTTP request failed as a short phrase a non-programmer understands.

    The phrase names the site (host and port as in the address) and says what went
    wrong in plain words, checked in this order: the secure connection failed, the name
    could not be found, the site could not be reached, it did not answer in time, the
    connection broke off, or the answer could not be read. The technical detail, the
    exception and the chain of exceptions behind it, goes only to Python's ``logging``
    at ``DEBUG`` level (logger ``scrapelab.core.sources.request_failure_wording``).

    The phrase starts in lower case, so it can follow ``"...: "`` in a longer message.

    ``describe_status`` words an HTTP error status the same way: 401 and 403 as a
    refusal this program does not try to get around, 404 and 410 as a page that does
    not exist, 429 as too many requests, any 5xx as a problem of the site's own, and
    any other status of 400 or above as a request the site did not accept.
    """

    @staticmethod
    def describe(address: str, error: BaseException) -> str:
        """Word one request failure.

        Args:
            address: The address that was requested.
            error: What the request raised.

        Returns:
            A short phrase without a full stop, such as ``could not connect to
            127.0.0.1:1; the site is not reachable``.
        """
        LOGGER.debug("the request for %s failed", address, exc_info=error)
        site = urlsplit(address).netloc or address
        causes = RequestFailureWording._causes(error)
        if RequestFailureWording._any(causes, TLS_ERRORS):
            return f"could not open a secure connection to {site}; its certificate was not accepted"
        if RequestFailureWording._any(causes, NAME_ERRORS):
            return f"could not find the site {site}; check the address"
        if RequestFailureWording._any(causes, CONNECT_ERRORS):
            return f"could not connect to {site}; the site is not reachable"
        if RequestFailureWording._any(causes, TIMEOUT_ERRORS):
            return f"{site} did not answer in time"
        if RequestFailureWording._any(causes, BROKEN_ERRORS):
            return f"the connection to {site} broke off before the answer was complete"
        if RequestFailureWording._any(causes, UNREADABLE_ERRORS):
            return f"{site} sent an answer that could not be read"
        return f"the request to {site} failed"

    @staticmethod
    def describe_status(address: str, status: int, reason: str) -> str:
        """Word an HTTP error status as what it means for the user.

        The status code and its reason phrase stay in the phrase. Nothing is retried and
        nothing about the request is changed to get past a refusal.

        Args:
            address: The address that was requested.
            status: The HTTP status of the answer, 400 or above.
            reason: The reason phrase the server sent, possibly empty.

        Returns:
            A short phrase without a full stop, such as ``https://example.com/ answered
            404 Not Found: the page does not exist``.
        """
        answered = f"{address} answered {status} {reason}".rstrip()
        meaning = STATUS_MEANINGS.get(status)
        if meaning is None:
            meaning = SERVER_TROUBLE if status in SERVER_ERROR_STATUSES else CLIENT_TROUBLE
        return f"{answered}: {meaning}"

    @staticmethod
    def _causes(error: BaseException) -> tuple[BaseException, ...]:
        """The error and the errors behind it, at most ``MAX_CAUSE_DEPTH`` of them."""
        found: list[BaseException] = []
        current: BaseException | None = error
        for _ in range(MAX_CAUSE_DEPTH):
            if current is None or current in found:
                break
            found.append(current)
            current = current.__cause__ or current.__context__
        return tuple(found)

    @staticmethod
    def _any(
        causes: tuple[BaseException, ...], kinds: tuple[type[BaseException], ...]
    ) -> bool:
        """Whether any of the errors is one of the given kinds."""
        return any(isinstance(cause, kinds) for cause in causes)

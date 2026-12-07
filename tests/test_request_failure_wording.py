import logging
import socket
import ssl
from typing import Final

import pytest
import requests
from urllib3.exceptions import ProtocolError

from scrapelab.core.sources.request_failure_wording import RequestFailureWording

ADDRESS: Final[str] = "https://shop.example.com:8443/listing/page-1.html"
SITE: Final[str] = "shop.example.com:8443"
WORDING_LOGGER: Final[str] = "scrapelab.core.sources.request_failure_wording"
REFUSED: Final[str] = (
    "the site refused the request, as many sites do for automated visitors, "
    "and this program does not try to get around that"
)


class TestRequestFailureWording:
    """Behaviour of RequestFailureWording: plain phrases for failed requests."""

    @pytest.mark.parametrize(
        ("error", "phrase"),
        [
            (
                requests.exceptions.SSLError("certificate verify failed"),
                f"could not open a secure connection to {SITE}; its certificate was not accepted",
            ),
            (ssl.SSLError("handshake"), f"could not open a secure connection to {SITE}"),
            (socket.gaierror("getaddrinfo failed"), f"could not find the site {SITE}"),
            (ConnectionRefusedError("refused"), f"could not connect to {SITE}"),
            (requests.exceptions.ReadTimeout("read timed out"), f"{SITE} did not answer in time"),
            (TimeoutError("timed out"), f"{SITE} did not answer in time"),
            (
                ProtocolError("Connection aborted."),
                f"the connection to {SITE} broke off before the answer was complete",
            ),
            (
                UnicodeDecodeError("utf-8", b"\xe9", 0, 1, "invalid"),
                f"{SITE} sent an answer that could not be read",
            ),
            (ValueError("Invalid IPv6 URL"), f"{SITE} sent an answer that could not be read"),
            (
                requests.exceptions.ContentDecodingError("incorrect header check"),
                f"{SITE} sent an answer that could not be read",
            ),
            (RuntimeError("something else"), f"the request to {SITE} failed"),
        ],
    )
    def test_each_kind_of_failure_has_its_phrase(self, error: Exception, phrase: str) -> None:
        """The phrase names the site and what went wrong, without the technical text."""
        described = RequestFailureWording.describe(ADDRESS, error)
        assert described.startswith(phrase)
        assert str(error) not in described

    def test_cause_behind_a_library_error_decides(self) -> None:
        """A name that cannot be found, wrapped in a connection error, is still worded as such."""
        outer = requests.exceptions.ConnectionError("Max retries exceeded")
        outer.__cause__ = socket.gaierror("getaddrinfo failed")
        described = RequestFailureWording.describe(ADDRESS, outer)
        assert described == f"could not find the site {SITE}; check the address"

    def test_secure_connection_comes_before_a_timeout(self) -> None:
        """When a TLS error lies behind a timeout, the TLS phrase is used."""
        outer = requests.exceptions.ConnectTimeout("timed out")
        outer.__context__ = ssl.SSLError("handshake")
        described = RequestFailureWording.describe(ADDRESS, outer)
        assert described.startswith("could not open a secure connection")

    def test_cycle_of_causes_ends(self) -> None:
        """Two errors that name each other as cause are walked once each."""
        first = RuntimeError("first")
        second = RuntimeError("second")
        first.__cause__ = second
        second.__cause__ = first
        assert RequestFailureWording.describe(ADDRESS, first) == f"the request to {SITE} failed"

    def test_detail_goes_to_the_debug_log(self, caplog: pytest.LogCaptureFixture) -> None:
        """The exception itself is written to ``logging`` at ``DEBUG`` level."""
        error = ConnectionRefusedError("refused by the host")
        with caplog.at_level(logging.DEBUG, logger=WORDING_LOGGER):
            RequestFailureWording.describe(ADDRESS, error)
        records = [record for record in caplog.records if record.name == WORDING_LOGGER]
        assert len(records) == 1
        assert records[0].levelno == logging.DEBUG
        assert records[0].exc_info is not None
        assert records[0].exc_info[1] is error

    def test_address_without_a_host_is_named_whole(self) -> None:
        """An address with no host part is named as it was given."""
        described = RequestFailureWording.describe("not an address", RuntimeError("x"))
        assert described == "the request to not an address failed"

    @pytest.mark.parametrize(
        ("status", "reason", "meaning"),
        [
            (401, "Unauthorized", REFUSED),
            (403, "Forbidden", REFUSED),
            (404, "Not Found", "the page does not exist"),
            (410, "Gone", "the page does not exist any more"),
            (
                429,
                "Too Many Requests",
                "the site says it is receiving too many requests; "
                "try again later with a longer delay between pages",
            ),
            (500, "Internal Server Error", "the site has a problem of its own right now"),
            (503, "Service Unavailable", "the site has a problem of its own right now"),
            (599, "Odd", "the site has a problem of its own right now"),
            (418, "I'm a teapot", "the site did not accept the request"),
        ],
    )
    def test_status_keeps_its_code_and_says_what_it_means(
        self, status: int, reason: str, meaning: str
    ) -> None:
        """Each status is worded as the address, the code, the reason and its meaning."""
        described = RequestFailureWording.describe_status(ADDRESS, status, reason)
        assert described == f"{ADDRESS} answered {status} {reason}: {meaning}"

    def test_status_without_a_reason_has_no_stray_space(self) -> None:
        """An empty reason phrase leaves just the code."""
        described = RequestFailureWording.describe_status(ADDRESS, 503, "")
        assert described == f"{ADDRESS} answered 503: the site has a problem of its own right now"

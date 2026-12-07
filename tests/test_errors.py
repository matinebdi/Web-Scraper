import dataclasses
from typing import Final

import pytest
from scrapelab.core.errors import (
    BrowserError,
    DataLimitError,
    ExportError,
    ExtractionError,
    FetchError,
    RobotsDisallowedError,
    RobotsUnavailableError,
    RunCancelledError,
    RunInProgressError,
    ScraperError,
    StorageError,
    UrlNotAllowedError,
)
from scrapelab.core.models import RobotsVerdict

SPECIFIC_ERRORS: Final[tuple[type[ScraperError], ...]] = (
    BrowserError,
    DataLimitError,
    ExportError,
    ExtractionError,
    FetchError,
    RobotsDisallowedError,
    RobotsUnavailableError,
    RunCancelledError,
    RunInProgressError,
    StorageError,
    UrlNotAllowedError,
)
MESSAGE_ERRORS: Final[tuple[type[ScraperError], ...]] = tuple(
    error for error in SPECIFIC_ERRORS if error is not RobotsDisallowedError
)
STAFF_URL: Final[str] = "https://example.com/private/staff.html"
REFUSAL: Final[RobotsVerdict] = RobotsVerdict(
    url=STAFF_URL,
    allowed=False,
    robots_url="https://example.com/robots.txt",
    rule="User-agent: *\nDisallow: /private/",
)


class TestErrors:
    """Checks the shape of the project's exception hierarchy."""

    def test_every_error_derives_from_the_project_base(self) -> None:
        """One ``except ScraperError`` catches every failure the project raises on purpose."""
        assert all(issubclass(error, ScraperError) for error in SPECIFIC_ERRORS)

    def test_base_error_is_not_a_builtin_failure(self) -> None:
        """The base derives from ``Exception`` directly, so it never hides a programming error."""
        assert ScraperError.__bases__ == (Exception,)

    def test_specific_errors_are_siblings(self) -> None:
        """No specific error is a kind of another, so a handler for one never catches another."""
        for error in SPECIFIC_ERRORS:
            assert error.__bases__ == (ScraperError,)
            others = [other for other in SPECIFIC_ERRORS if other is not error]
            assert not any(issubclass(error, other) for other in others)

    @pytest.mark.parametrize("error_type", MESSAGE_ERRORS)
    def test_error_is_caught_by_the_base_with_its_message(
        self, error_type: type[ScraperError]
    ) -> None:
        """A handler for ``ScraperError`` catches each error and reads the message it was given."""
        with pytest.raises(ScraperError) as caught:
            raise error_type("page-3 could not be handled")
        assert type(caught.value) is error_type
        assert str(caught.value) == "page-3 could not be handled"

    def test_robots_disallowed_error_carries_its_verdict(self) -> None:
        """The refusing verdict is kept, and the message names the refused address."""
        error = RobotsDisallowedError(REFUSAL)
        assert error.verdict is REFUSAL
        assert str(error) == f"robots.txt does not allow {STAFF_URL}"

    def test_robots_disallowed_error_needs_a_refusal(self) -> None:
        """A verdict that allows its address is not a refusal and is rejected."""
        allowing = dataclasses.replace(REFUSAL, allowed=True)
        with pytest.raises(ValueError, match="not a refusal"):
            RobotsDisallowedError(allowing)

    def test_robots_disallowed_error_verdict_is_read_only(self) -> None:
        """The verdict is a property without a setter, so a handler cannot swap it."""
        error = RobotsDisallowedError(REFUSAL)
        with pytest.raises(AttributeError):
            error.verdict = REFUSAL  # type: ignore[misc]  # the assignment must fail

    def test_run_cancelled_error_is_not_a_failure_to_fetch(self) -> None:
        """A stop is its own error, so the crawl can end ``CANCELLED`` instead of ``FAILED``."""
        assert not issubclass(RunCancelledError, FetchError)
        assert not issubclass(RunCancelledError, BrowserError)

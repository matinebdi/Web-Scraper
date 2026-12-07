from typing import Final

import pytest
from scrapelab.core.errors import (
    BrowserError,
    DataLimitError,
    ExportError,
    ExtractionError,
    FetchError,
    RobotsUnavailableError,
    RunInProgressError,
    ScraperError,
    StorageError,
    UrlNotAllowedError,
)

SPECIFIC_ERRORS: Final[tuple[type[ScraperError], ...]] = (
    BrowserError,
    DataLimitError,
    ExportError,
    ExtractionError,
    FetchError,
    RobotsUnavailableError,
    RunInProgressError,
    StorageError,
    UrlNotAllowedError,
)


class TestErrors:
    """Checks the shape of the project's exception hierarchy."""

    def test_every_error_derives_from_the_project_base(self) -> None:
        """One ``except ScraperError`` catches every failure the project raises on purpose."""
        assert all(issubclass(error, ScraperError) for error in SPECIFIC_ERRORS)

    def test_base_error_is_not_a_builtin_failure(self) -> None:
        """The base derives from ``Exception`` directly, so it never hides a programming error."""
        assert ScraperError.__bases__ == (Exception,)

    def test_error_keeps_its_message(self) -> None:
        """The message given when raising is the message a handler reads."""
        with pytest.raises(FetchError, match="page-3 could not be downloaded"):
            raise FetchError("page-3 could not be downloaded")

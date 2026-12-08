from typing import Final

from scrapelab.core.models import RobotsVerdict


class ScraperError(Exception):
    """Base class of every error this project raises on purpose."""


class UrlNotAllowedError(ScraperError):
    """Raised when the policy refuses an address.

    The address has the wrong scheme, carries credentials, is too long, or points at another
    site than the one the run started on.
    """


class RobotsUnavailableError(ScraperError):
    """Raised when robots.txt cannot be read, so nothing may be requested."""


class FetchError(ScraperError):
    """Raised when a page cannot be downloaded."""


class NotAFileError(FetchError):
    """Raised when an address to save answers with a web page instead of a file.

    A page is scraped, not saved, so the download leaves it alone and counts it as
    skipped rather than failed. It is a ``FetchError``, so a caller that does not tell
    the two apart treats it as any download that did not succeed.
    """


class BrowserError(ScraperError):
    """Raised when Chrome cannot be started or driven."""


class ExtractionError(ScraperError):
    """Raised when a selector is not valid CSS or a page cannot be parsed."""


class DataLimitError(ScraperError):
    """Raised when a declared size limit is reached.

    The limit can be the response size, the rows of a dataset, the size of a file to save,
    how deeply a page nests its elements, or the size of a preview picture.
    """


class DownloadFullError(DataLimitError):
    """Raised when a file within the limit on one file does not fit in what a download has left.

    The file itself is not too large: the download as a whole would pass its limit on
    bytes, so the download ends instead of skipping the file.
    """


class ExportError(ScraperError):
    """Raised when a file cannot be written or the target is outside the export folder."""


class StorageError(ScraperError):
    """Raised when a recipe or history file cannot be read, written or understood."""


class RunInProgressError(ScraperError):
    """Raised when a run is started while another is still going."""


class RobotsDisallowedError(ScraperError):
    """Raised when a redirect leads to an address robots.txt does not allow.

    The page the redirect points at is not read. The crawl ends the run as blocked and shows
    the verdict, exactly as it does for a start address robots.txt refuses.

    Attributes:
        verdict: The answer robots.txt gave for the address the redirect led to.
    """

    def __init__(self, verdict: RobotsVerdict) -> None:
        """Keep the verdict and word the message from it.

        Args:
            verdict: The refusing answer of robots.txt.

        Raises:
            ValueError: If the verdict allows its address, which is not a refusal.
        """
        if verdict.allowed:
            raise ValueError(f"robots.txt allows {verdict.url}; this is not a refusal")
        super().__init__(f"robots.txt does not allow {verdict.url}")
        self._verdict: Final[RobotsVerdict] = verdict

    @property
    def verdict(self) -> RobotsVerdict:
        """The answer robots.txt gave for the address the redirect led to."""
        return self._verdict


class RunCancelledError(ScraperError):
    """Raised when the user stops the run while a page is being downloaded or loaded."""

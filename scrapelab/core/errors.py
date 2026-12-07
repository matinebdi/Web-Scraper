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


class BrowserError(ScraperError):
    """Raised when headless Chrome cannot be started or driven."""


class ExtractionError(ScraperError):
    """Raised when a selector is not valid CSS or a page cannot be parsed."""


class DataLimitError(ScraperError):
    """Raised when a declared size limit is reached.

    The limit can be the response size, the rows of a dataset, the number of datasets or the
    size of a preview picture.
    """


class ExportError(ScraperError):
    """Raised when a file cannot be written or the target is outside the export folder."""


class StorageError(ScraperError):
    """Raised when a recipe or history file cannot be read, written or understood."""


class RunInProgressError(ScraperError):
    """Raised when a run is started while another is still going."""

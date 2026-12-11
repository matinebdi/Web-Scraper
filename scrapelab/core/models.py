import re
from dataclasses import dataclass
from datetime import datetime
from enum import Enum
from pathlib import Path
from typing import Final

from scrapelab.core.limits import (
    MAX_DELAY_SECONDS,
    MAX_FIELDS,
    MAX_PAGES,
    MAX_RESPONSE_BYTES,
    MAX_SCREENSHOT_BYTES,
    MIN_DELAY_SECONDS,
)

PAGE_URL_COLUMN: Final[str] = "page_url"
FILE_COLUMN: Final[str] = "file"
LOWEST_HTTP_STATUS: Final[int] = 100
HIGHEST_HTTP_STATUS: Final[int] = 599
UTF8_MAX_BYTES_PER_CHAR: Final[int] = 4
RECIPE_NAME_PATTERN: Final[re.Pattern[str]] = re.compile(r"\w(?:[\w -]{0,62}\w)?")
RESERVED_FILE_NAMES: Final[frozenset[str]] = frozenset(
    {
        "CON", "PRN", "AUX", "NUL",
        "COM0", "COM1", "COM2", "COM3", "COM4", "COM5", "COM6", "COM7", "COM8", "COM9",
        "COM¹", "COM²", "COM³",
        "LPT0", "LPT1", "LPT2", "LPT3", "LPT4", "LPT5", "LPT6", "LPT7", "LPT8", "LPT9",
        "LPT¹", "LPT²", "LPT³",
    }
)
EXTENSION_MARK: Final[str] = "."
IGNORED_NAME_ENDINGS: Final[str] = ". "


class FetchMode(Enum):
    """How the pages of a job are loaded.

    Attributes:
        HTTP: Plain HTTP requests; fast, but sees only the HTML the server sends.
        BROWSER: Hidden (headless) Chrome; slower, but sees pages built by JavaScript,
            and its pictures are shown in the live preview.
        BROWSER_WINDOW: Chrome in its own window on the screen, where the user watches
            it work; otherwise the same as ``BROWSER``.
    """

    HTTP = "http"
    BROWSER = "browser"
    BROWSER_WINDOW = "browser_window"


class ExtractMode(Enum):
    """Whether a job auto-detects content or uses the user's selectors.

    Attributes:
        AUTO: Detect the content kinds listed in ``ScrapeJob.auto_kinds``.
        SELECTORS: Build records from ``ScrapeJob.item_selector`` and ``ScrapeJob.fields``.
    """

    AUTO = "auto"
    SELECTORS = "selectors"


class DatasetKind(Enum):
    """The kind of content a dataset holds.

    Attributes:
        TABLE: The cells of one HTML table.
        LINKS: Link texts and absolute addresses.
        IMAGES: Image addresses and descriptions.
        HEADINGS: Headings h1 to h6 in document order.
        METADATA: The title and ``meta`` values of a page.
        JSON_LD: Flattened JSON-LD values.
        RECORDS: Records built from the user's selectors.
    """

    TABLE = "table"
    LINKS = "links"
    IMAGES = "images"
    HEADINGS = "headings"
    METADATA = "metadata"
    JSON_LD = "json_ld"
    RECORDS = "records"


class RunStatus(Enum):
    """How a run ended.

    Attributes:
        COMPLETED: The listing ended before the page limit.
        PAGE_LIMIT: The run stopped because it reached ``max_pages``.
        CANCELLED: The user stopped the run.
        BLOCKED: robots.txt refused an address, so it was not requested.
        FAILED: An error ended the run.
    """

    COMPLETED = "completed"
    PAGE_LIMIT = "page_limit"
    CANCELLED = "cancelled"
    BLOCKED = "blocked"
    FAILED = "failed"


class LogLevel(Enum):
    """The severity of an activity log line.

    Attributes:
        INFO: Normal progress.
        WARNING: Something was skipped, but the run goes on.
        ERROR: Something failed.
    """

    INFO = "info"
    WARNING = "warning"
    ERROR = "error"


class FrameStage(Enum):
    """The moment a preview picture was taken.

    Attributes:
        LOADING: While the page was still loading.
        SCROLLING: At one step of scrolling down the loaded page.
        MATCHED: With the matched elements outlined.
    """

    LOADING = "loading"
    SCROLLING = "scrolling"
    MATCHED = "matched"


class ExportFormat(Enum):
    """A file format results can be exported to; each value is the file extension.

    Attributes:
        CSV: One comma-separated file per dataset.
        JSON: One JSON file holding every dataset.
        XLSX: One Excel workbook with a sheet per dataset.
        SQLITE: One SQLite database with a table per dataset.
    """

    CSV = "csv"
    JSON = "json"
    XLSX = "xlsx"
    SQLITE = "sqlite"


@dataclass(frozen=True, slots=True)
class FieldSpec:
    """One field of a record: its name and the CSS selector that finds it inside an item.

    Attributes:
        name: Column name, unique within a job. Must not be blank.
        selector: CSS selector evaluated inside each item. Must not be blank.
        attribute: HTML attribute to read; empty means the element's text.
    """

    name: str
    selector: str
    attribute: str

    def __post_init__(self) -> None:
        """Reject a field that could not name a column or find a value.

        Raises:
            ValueError: If the name or the selector is blank.
        """
        if not self.name.strip():
            raise ValueError("field name must not be blank")
        if not self.selector.strip():
            raise ValueError(f"field {self.name!r} needs a selector")


@dataclass(frozen=True, slots=True)
class ScrapeJob:
    """Everything the user chose for one run.

    Attributes:
        start_url: First page of the run. Checked by ``UrlPolicy``, not here.
        fetch_mode: Plain HTTP, hidden Chrome, or Chrome in its own window.
        extract_mode: Auto-detect or selectors.
        auto_kinds: Kinds to detect in auto mode.
        item_selector: CSS selector of one record in selector mode.
        fields: Fields of each record, at most ``MAX_FIELDS``, with unique names.
        next_page: Empty, a CSS selector of the next-page link, or an address pattern
            containing ``{page}``.
        max_pages: Most pages the run may scrape, between 1 and ``MAX_PAGES``.
        delay_seconds: Pause between pages, in seconds, between ``MIN_DELAY_SECONDS``
            and ``MAX_DELAY_SECONDS``.
        sign_in_first: Whether the run opens the start address in Chrome's window and waits
            for the user to sign in before it reads anything; only with
            ``FetchMode.BROWSER_WINDOW``.
    """

    start_url: str
    fetch_mode: FetchMode
    extract_mode: ExtractMode
    auto_kinds: frozenset[DatasetKind]
    item_selector: str
    fields: tuple[FieldSpec, ...]
    next_page: str
    max_pages: int
    delay_seconds: float
    sign_in_first: bool = False

    def __post_init__(self) -> None:
        """Reject settings outside the declared limits.

        Raises:
            ValueError: If ``max_pages`` or ``delay_seconds`` is out of range, the fields
                are too many or share a name, or ``sign_in_first`` is set without
                ``FetchMode.BROWSER_WINDOW``.
        """
        if self.sign_in_first and self.fetch_mode is not FetchMode.BROWSER_WINDOW:
            needed = FetchMode.BROWSER_WINDOW.name
            raise ValueError(f"sign_in_first needs {needed}, got {self.fetch_mode.name}")
        if not 1 <= self.max_pages <= MAX_PAGES:
            raise ValueError(f"max_pages must be between 1 and {MAX_PAGES}, got {self.max_pages}")
        if not MIN_DELAY_SECONDS <= self.delay_seconds <= MAX_DELAY_SECONDS:
            message = (
                f"delay_seconds must be between {MIN_DELAY_SECONDS} and {MAX_DELAY_SECONDS}, "
                f"got {self.delay_seconds}"
            )
            raise ValueError(message)
        if len(self.fields) > MAX_FIELDS:
            raise ValueError(f"at most {MAX_FIELDS} fields are allowed, got {len(self.fields)}")
        names = [field.name for field in self.fields]
        if len(set(names)) != len(names):
            raise ValueError(f"field names must be unique, got {names}")


@dataclass(frozen=True, slots=True)
class FetchedPage:
    """One downloaded page.

    Attributes:
        url: Address after redirects.
        status_code: HTTP status, 200 for browser pages.
        html: The page's HTML, at most ``MAX_RESPONSE_BYTES`` when encoded as UTF-8.
        page_number: Position in the run, starting at 1.
    """

    url: str
    status_code: int
    html: str
    page_number: int

    def __post_init__(self) -> None:
        """Reject a page that breaks the declared size or numbering.

        Raises:
            ValueError: If the status is not an HTTP status, the HTML is too large, or the
                page number is below 1.
        """
        if not LOWEST_HTTP_STATUS <= self.status_code <= HIGHEST_HTTP_STATUS:
            raise ValueError(f"not an HTTP status: {self.status_code}")
        if self.page_number < 1:
            raise ValueError(f"page_number starts at 1, got {self.page_number}")
        if self._encoded_size() > MAX_RESPONSE_BYTES:
            raise ValueError(f"html is larger than {MAX_RESPONSE_BYTES} bytes")

    def _encoded_size(self) -> int:
        """Size of the HTML in UTF-8, encoding it only when it could exceed the limit."""
        if len(self.html) * UTF8_MAX_BYTES_PER_CHAR <= MAX_RESPONSE_BYTES:
            return len(self.html)
        return len(self.html.encode("utf-8", errors="surrogatepass"))


@dataclass(frozen=True, slots=True)
class Dataset:
    """One table of extracted text: named columns and rows of string cells.

    Attributes:
        name: Label shown on the results tab, unique within a result. Must not be blank.
        kind: What the rows are.
        columns: Unique column names; the first is ``PAGE_URL_COLUMN`` (``page_url``).
        rows: One tuple per row, each as long as ``columns``.
    """

    name: str
    kind: DatasetKind
    columns: tuple[str, ...]
    rows: tuple[tuple[str, ...], ...]

    def __post_init__(self) -> None:
        """Reject a table whose rows and columns do not line up.

        Raises:
            ValueError: If the name is blank, the first column is not ``page_url``, a column
                name repeats, or a row has the wrong number of cells.
        """
        if not self.name.strip():
            raise ValueError("dataset name must not be blank")
        if not self.columns or self.columns[0] != PAGE_URL_COLUMN:
            raise ValueError(f"the first column must be {PAGE_URL_COLUMN!r}, got {self.columns}")
        if len(set(self.columns)) != len(self.columns):
            raise ValueError(f"column names must be unique, got {self.columns}")
        width = len(self.columns)
        for index, row in enumerate(self.rows):
            if len(row) != width:
                raise ValueError(f"row {index} has {len(row)} cells, expected {width}")


@dataclass(frozen=True, slots=True)
class RobotsVerdict:
    """The answer robots.txt gave for one address.

    Attributes:
        url: The address that was checked.
        allowed: Whether it may be requested.
        robots_url: Where the robots.txt was read from.
        rule: The lines that decided it, for display; empty when no rule matched.
    """

    url: str
    allowed: bool
    robots_url: str
    rule: str


@dataclass(frozen=True, slots=True)
class LogEntry:
    """One line of the activity log.

    Attributes:
        at: When it happened.
        level: Severity.
        message: Text for the user.
    """

    at: datetime
    level: LogLevel
    message: str


@dataclass(frozen=True, slots=True)
class PreviewFrame:
    """One picture of the hidden browser, taken while a page was being worked on.

    Attributes:
        page_url: Address of the page in the picture.
        page_number: Position in the run, starting at 1.
        stage: When the picture was taken.
        png: The picture as PNG bytes, not empty and at most ``MAX_SCREENSHOT_BYTES``.
        matched_count: Elements outlined in the picture; 0 before the ``MATCHED`` stage.
    """

    page_url: str
    page_number: int
    stage: FrameStage
    png: bytes
    matched_count: int

    def __post_init__(self) -> None:
        """Reject a picture that is empty, too large or wrongly labelled.

        Raises:
            ValueError: If the page number is below 1, the picture is empty or too large, or
                the matched count is negative or set before the ``MATCHED`` stage.
        """
        if self.page_number < 1:
            raise ValueError(f"page_number starts at 1, got {self.page_number}")
        if not self.png:
            raise ValueError("png must not be empty")
        if len(self.png) > MAX_SCREENSHOT_BYTES:
            raise ValueError(f"png is larger than {MAX_SCREENSHOT_BYTES} bytes")
        if self.matched_count < 0:
            raise ValueError(f"matched_count must not be negative, got {self.matched_count}")
        if self.stage is not FrameStage.MATCHED and self.matched_count != 0:
            raise ValueError(f"matched_count must be 0 at stage {self.stage.name}")


@dataclass(frozen=True, slots=True)
class ScrapeResult:
    """The outcome of one run.

    Attributes:
        job: What was asked for.
        status: How the run ended.
        datasets: Everything extracted, merged across pages, with unique names.
        pages_scraped: Pages downloaded and extracted, between 0 and ``job.max_pages``.
        message: One sentence for the user about how it ended.
        started_at: Start time.
        finished_at: End time, not before ``started_at``.
    """

    job: ScrapeJob
    status: RunStatus
    datasets: tuple[Dataset, ...]
    pages_scraped: int
    message: str
    started_at: datetime
    finished_at: datetime

    def __post_init__(self) -> None:
        """Reject an outcome that contradicts its own job or clock.

        Raises:
            ValueError: If the page count is outside the job's range, the run ends before it
                starts, or two datasets share a name.
        """
        if not 0 <= self.pages_scraped <= self.job.max_pages:
            message = f"pages_scraped must be between 0 and {self.job.max_pages}"
            raise ValueError(f"{message}, got {self.pages_scraped}")
        if self.finished_at < self.started_at:
            raise ValueError("finished_at must not be before started_at")
        names = [dataset.name for dataset in self.datasets]
        if len(set(names)) != len(names):
            raise ValueError(f"dataset names must be unique, got {names}")


@dataclass(frozen=True, slots=True)
class PickedPart:
    """The part of a page the user picked by clicking it, ready to be used as selectors.

    Attributes:
        page_url: Address of the page the part was picked on.
        item_selector: CSS selector of the part; when the part repeats on the page, the
            selector matches every one of them. Must not be blank.
        fields: The fields read from each item by default, in column order.
        match_count: How many parts of the page the selector matched when it was picked,
            at least 1.
    """

    page_url: str
    item_selector: str
    fields: tuple[FieldSpec, ...]
    match_count: int

    def __post_init__(self) -> None:
        """Reject a part that could not be scraped.

        Raises:
            ValueError: If the selector is blank or nothing was matched.
        """
        if not self.item_selector.strip():
            raise ValueError("a picked part needs a selector")
        if self.match_count < 1:
            raise ValueError(f"a picked part matches at least 1 element, got {self.match_count}")


@dataclass(frozen=True, slots=True)
class DownloadResult:
    """How saving the files behind one column of a dataset ended.

    Attributes:
        dataset: The dataset that was given, with one more column holding the full path of
            each saved file and an empty cell where no file was saved. The column is named
            ``FILE_COLUMN`` (``file``), with a number when the dataset already had that name.
        folder: The folder the files are in.
        saved: Files saved.
        skipped: Addresses left alone: another site, refused by robots.txt, a page and not
            a file, too large, or beyond a limit.
        failed: Addresses that could not be downloaded.
        cancelled: Whether the user stopped it.
        message: One sentence for the user about how it ended. Must not be blank.
    """

    dataset: Dataset
    folder: Path
    saved: int
    skipped: int
    failed: int
    cancelled: bool
    message: str

    def __post_init__(self) -> None:
        """Reject counts below zero and a blank message.

        Raises:
            ValueError: If a count is negative or the message is blank.
        """
        counts = {"saved": self.saved, "skipped": self.skipped, "failed": self.failed}
        for name, count in counts.items():
            if count < 0:
                raise ValueError(f"{name} must not be negative, got {count}")
        if not self.message.strip():
            raise ValueError("message must not be blank")


@dataclass(frozen=True, slots=True)
class Recipe:
    """A named job, so it can be saved and run again.

    Attributes:
        name: File-safe name chosen by the user: 1 to 64 letters, digits, underscores,
            spaces or hyphens, starting and ending with a letter, digit or underscore, and
            not a name Windows reserves for a device (``CON``, ``PRN``, ``AUX``, ``NUL``,
            ``COM0`` to ``COM9``, ``LPT0`` to ``LPT9`` and ``COM`` or ``LPT`` with a
            superscript 1, 2 or 3) in any case, also with an extension or trailing dots
            or spaces, as Windows reads ``nul.txt`` or ``con .``.
        job: The saved settings.
    """

    name: str
    job: ScrapeJob

    def __post_init__(self) -> None:
        """Reject a name that cannot safely become a file name.

        Raises:
            ValueError: If the name is a device name Windows reserves, in any of the forms
                Windows reads as one, or has characters outside the allowed set.
        """
        device = self.name.split(EXTENSION_MARK, 1)[0].rstrip(IGNORED_NAME_ENDINGS)
        if device.upper() in RESERVED_FILE_NAMES:
            raise ValueError(f"recipe name is reserved by the system: {self.name!r}")
        if RECIPE_NAME_PATTERN.fullmatch(self.name) is None:
            raise ValueError(f"recipe name is not file-safe: {self.name!r}")


@dataclass(frozen=True, slots=True)
class RunRecord:
    """One line of the run history.

    Attributes:
        started_at: Start time.
        start_url: First page of the run.
        status: How the run ended.
        pages_scraped: Pages downloaded, between 0 and ``MAX_PAGES``.
        row_count: Rows across all datasets, not negative.
        duration_seconds: How long the run took, in seconds, not negative.
    """

    started_at: datetime
    start_url: str
    status: RunStatus
    pages_scraped: int
    row_count: int
    duration_seconds: float

    def __post_init__(self) -> None:
        """Reject counts and durations that no run can produce.

        Raises:
            ValueError: If a count or the duration is negative, or the page count is above
                ``MAX_PAGES``.
        """
        if not 0 <= self.pages_scraped <= MAX_PAGES:
            raise ValueError(f"pages_scraped must be between 0 and {MAX_PAGES}")
        if self.row_count < 0:
            raise ValueError(f"row_count must not be negative, got {self.row_count}")
        if not self.duration_seconds >= 0:
            raise ValueError(f"duration_seconds must not be negative, got {self.duration_seconds}")

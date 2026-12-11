import dataclasses
from datetime import UTC, datetime, timedelta
from typing import Final

import pytest
from scrapelab.core.limits import (
    MAX_DELAY_SECONDS,
    MAX_FIELDS,
    MAX_PAGES,
    MAX_RESPONSE_BYTES,
    MAX_SCREENSHOT_BYTES,
    MIN_DELAY_SECONDS,
)
from scrapelab.core.models import (
    PAGE_URL_COLUMN,
    Dataset,
    DatasetKind,
    ExportFormat,
    ExtractMode,
    FetchedPage,
    FetchMode,
    FieldSpec,
    FrameStage,
    PickedPart,
    PreviewFrame,
    Recipe,
    RunRecord,
    RunStatus,
    ScrapeJob,
    ScrapeResult,
)

START_TIME: Final[datetime] = datetime(2026, 1, 5, 9, 30, tzinfo=UTC)
PAGE_URL: Final[str] = "https://example.com/catalogue/page-1.html"
TITLE_FIELD: Final[FieldSpec] = FieldSpec("title", "h3 a", "title")
PRICE_FIELD: Final[FieldSpec] = FieldSpec("price", "p.price", "")
JOB: Final[ScrapeJob] = ScrapeJob(
    start_url=PAGE_URL,
    fetch_mode=FetchMode.HTTP,
    extract_mode=ExtractMode.SELECTORS,
    auto_kinds=frozenset({DatasetKind.TABLE}),
    item_selector="article.product",
    fields=(TITLE_FIELD, PRICE_FIELD),
    next_page="li.next a",
    max_pages=5,
    delay_seconds=2.0,
)
DATASET: Final[Dataset] = Dataset(
    name="records",
    kind=DatasetKind.RECORDS,
    columns=(PAGE_URL_COLUMN, "title", "price"),
    rows=((PAGE_URL, "A Light in the Attic", "51.77"),),
)
FRAME: Final[PreviewFrame] = PreviewFrame(PAGE_URL, 1, FrameStage.LOADING, b"\x89PNG", 0)
RESULT: Final[ScrapeResult] = ScrapeResult(
    job=JOB,
    status=RunStatus.COMPLETED,
    datasets=(DATASET,),
    pages_scraped=1,
    message="Finished after 1 page.",
    started_at=START_TIME,
    finished_at=START_TIME + timedelta(seconds=3),
)
RECORD: Final[RunRecord] = RunRecord(START_TIME, PAGE_URL, RunStatus.COMPLETED, 1, 1, 3.0)


class TestEnums:
    """Checks the closed sets of values."""

    def test_export_format_values_are_file_extensions(self) -> None:
        """Each export format's value can be used as a file extension."""
        assert {item.value for item in ExportFormat} == {"csv", "json", "xlsx", "sqlite"}

    def test_dataset_kinds_cover_auto_detection_and_records(self) -> None:
        """Every auto-detected kind and the selector records have a member."""
        assert len(DatasetKind) == 7
        assert DatasetKind.RECORDS in set(DatasetKind)


class TestDataclassShape:
    """Checks that the data classes are frozen and slotted."""

    def test_instances_cannot_be_changed(self) -> None:
        """Assigning to a field of a frozen instance fails."""
        with pytest.raises(dataclasses.FrozenInstanceError):
            JOB.max_pages = 7  # type: ignore[misc]  # the assignment itself is under test

    def test_instances_have_no_attribute_dictionary(self) -> None:
        """Slotted instances cannot grow undeclared attributes."""
        assert not hasattr(DATASET, "__dict__")
        assert not hasattr(RESULT, "__dict__")

    def test_job_fields_are_in_the_documented_order(self) -> None:
        """The fields of ``ScrapeJob`` match the design document, in order."""
        names = [field.name for field in dataclasses.fields(ScrapeJob)]
        assert names == [
            "start_url",
            "fetch_mode",
            "extract_mode",
            "auto_kinds",
            "item_selector",
            "fields",
            "next_page",
            "max_pages",
            "delay_seconds",
            "sign_in_first",
        ]


class TestFieldSpec:
    """Checks the invariants of one record field."""

    def test_blank_name_is_rejected(self) -> None:
        """A field without a name could not become a column."""
        with pytest.raises(ValueError, match="name"):
            FieldSpec("  ", "h3 a", "")

    def test_blank_selector_is_rejected(self) -> None:
        """A field without a selector could never find a value."""
        with pytest.raises(ValueError, match="selector"):
            FieldSpec("title", "", "")


class TestPickedPart:
    """Checks the invariants of a part picked by clicking it."""

    def test_part_keeps_what_was_picked(self) -> None:
        """A part holds its page, selector, fields and match count, and is frozen."""
        part = PickedPart(PAGE_URL, "article.product", (TITLE_FIELD,), 20)
        assert (part.page_url, part.item_selector, part.fields, part.match_count) == (
            PAGE_URL,
            "article.product",
            (TITLE_FIELD,),
            20,
        )
        with pytest.raises(dataclasses.FrozenInstanceError):
            part.match_count = 3  # type: ignore[misc]  # the assignment itself is under test

    @pytest.mark.parametrize("selector", ["", "   "])
    def test_blank_selector_is_rejected(self, selector: str) -> None:
        """A part without a selector could not be scraped."""
        with pytest.raises(ValueError, match="selector"):
            PickedPart(PAGE_URL, selector, (), 1)

    @pytest.mark.parametrize("count", [0, -1])
    def test_part_that_matches_nothing_is_rejected(self, count: int) -> None:
        """The clicked part itself is always matched, so the count is at least 1."""
        with pytest.raises(ValueError, match="at least 1"):
            PickedPart(PAGE_URL, "article.product", (), count)


class TestScrapeJob:
    """Checks the limits a job must respect."""

    def test_page_limit_bounds_are_accepted(self) -> None:
        """One page and ``MAX_PAGES`` pages are both valid."""
        assert dataclasses.replace(JOB, max_pages=1).max_pages == 1
        assert dataclasses.replace(JOB, max_pages=MAX_PAGES).max_pages == MAX_PAGES

    @pytest.mark.parametrize("max_pages", [0, -1, MAX_PAGES + 1])
    def test_page_limit_outside_range_is_rejected(self, max_pages: int) -> None:
        """A page limit outside 1 to ``MAX_PAGES`` is refused."""
        with pytest.raises(ValueError, match="max_pages"):
            dataclasses.replace(JOB, max_pages=max_pages)

    def test_delay_bounds_are_accepted(self) -> None:
        """The smallest and the largest declared delays are both valid."""
        assert dataclasses.replace(JOB, delay_seconds=MIN_DELAY_SECONDS).delay_seconds > 0
        assert dataclasses.replace(JOB, delay_seconds=MAX_DELAY_SECONDS).delay_seconds > 0

    @pytest.mark.parametrize(
        "delay", [0.0, MIN_DELAY_SECONDS - 0.1, MAX_DELAY_SECONDS + 0.1, float("nan")]
    )
    def test_delay_outside_range_is_rejected(self, delay: float) -> None:
        """A delay that would be impolite, absurdly long or not a number is refused."""
        with pytest.raises(ValueError, match="delay_seconds"):
            dataclasses.replace(JOB, delay_seconds=delay)

    def test_too_many_fields_are_rejected(self) -> None:
        """More than ``MAX_FIELDS`` fields are refused."""
        fields = tuple(FieldSpec(f"field_{index}", "p", "") for index in range(MAX_FIELDS + 1))
        with pytest.raises(ValueError, match="fields"):
            dataclasses.replace(JOB, fields=fields)

    def test_exactly_the_field_limit_is_accepted(self) -> None:
        """``MAX_FIELDS`` fields are allowed."""
        fields = tuple(FieldSpec(f"field_{index}", "p", "") for index in range(MAX_FIELDS))
        assert len(dataclasses.replace(JOB, fields=fields).fields) == MAX_FIELDS

    def test_duplicate_field_names_are_rejected(self) -> None:
        """Two fields with the same name would produce two columns with one name."""
        with pytest.raises(ValueError, match="unique"):
            dataclasses.replace(JOB, fields=(TITLE_FIELD, FieldSpec("title", "h1", "")))

    def test_does_not_sign_in_first_unless_asked(self) -> None:
        """A job made without the tick reads pages without waiting for a sign-in."""
        assert JOB.sign_in_first is False

    def test_sign_in_first_is_allowed_with_chrome_in_its_window(self) -> None:
        """Signing in first works only where the user can see the browser."""
        job = dataclasses.replace(JOB, fetch_mode=FetchMode.BROWSER_WINDOW, sign_in_first=True)
        assert job.sign_in_first is True

    @pytest.mark.parametrize("mode", [FetchMode.HTTP, FetchMode.BROWSER], ids=["http", "hidden"])
    def test_sign_in_first_without_a_window_is_rejected(self, mode: FetchMode) -> None:
        """Without Chrome's window there is nowhere to sign in."""
        with pytest.raises(ValueError, match="sign_in_first"):
            dataclasses.replace(JOB, fetch_mode=mode, sign_in_first=True)


class TestFetchedPage:
    """Checks the invariants of a downloaded page."""

    def test_valid_page_keeps_its_values(self) -> None:
        """A normal page is stored as given."""
        page = FetchedPage(PAGE_URL, 200, "<html></html>", 1)
        assert (page.url, page.status_code, page.page_number) == (PAGE_URL, 200, 1)

    def test_page_number_below_one_is_rejected(self) -> None:
        """Pages are numbered from 1."""
        with pytest.raises(ValueError, match="page_number"):
            FetchedPage(PAGE_URL, 200, "", 0)

    @pytest.mark.parametrize("status_code", [0, 99, 600])
    def test_impossible_status_is_rejected(self, status_code: int) -> None:
        """Only real HTTP status codes are accepted."""
        with pytest.raises(ValueError, match="HTTP status"):
            FetchedPage(PAGE_URL, status_code, "", 1)

    def test_html_at_the_size_limit_is_accepted(self) -> None:
        """HTML of exactly ``MAX_RESPONSE_BYTES`` bytes is allowed."""
        page = FetchedPage(PAGE_URL, 200, "a" * MAX_RESPONSE_BYTES, 1)
        assert len(page.html) == MAX_RESPONSE_BYTES

    def test_html_over_the_size_limit_is_rejected(self) -> None:
        """The limit counts encoded bytes, so multi-byte characters count more than once."""
        with pytest.raises(ValueError, match="larger"):
            FetchedPage(PAGE_URL, 200, "é" * (MAX_RESPONSE_BYTES // 2 + 1), 1)


class TestDataset:
    """Checks that a dataset's rows and columns line up."""

    def test_row_with_wrong_width_is_rejected(self) -> None:
        """Every row must have one cell per column."""
        with pytest.raises(ValueError, match="row 1"):
            dataclasses.replace(DATASET, rows=(DATASET.rows[0], (PAGE_URL, "only title")))

    def test_duplicate_columns_are_rejected(self) -> None:
        """Column names must be unique."""
        with pytest.raises(ValueError, match="unique"):
            Dataset("links", DatasetKind.LINKS, (PAGE_URL_COLUMN, "text", "text"), ())

    def test_first_column_must_be_page_url(self) -> None:
        """Every dataset starts with the address its row came from."""
        with pytest.raises(ValueError, match=PAGE_URL_COLUMN):
            Dataset("links", DatasetKind.LINKS, ("text", PAGE_URL_COLUMN), ())

    def test_blank_name_is_rejected(self) -> None:
        """A dataset needs a name for its results tab."""
        with pytest.raises(ValueError, match="name"):
            dataclasses.replace(DATASET, name="")

    def test_empty_dataset_is_allowed(self) -> None:
        """A dataset may have columns and no rows yet."""
        assert dataclasses.replace(DATASET, rows=()).rows == ()


class TestPreviewFrame:
    """Checks the invariants of one preview picture."""

    def test_matched_count_is_only_allowed_at_the_matched_stage(self) -> None:
        """Before the ``MATCHED`` stage nothing is outlined."""
        assert dataclasses.replace(FRAME, stage=FrameStage.MATCHED, matched_count=3).matched_count
        with pytest.raises(ValueError, match="matched_count"):
            dataclasses.replace(FRAME, stage=FrameStage.SCROLLING, matched_count=3)

    def test_oversized_picture_is_rejected(self) -> None:
        """A picture over ``MAX_SCREENSHOT_BYTES`` is refused."""
        with pytest.raises(ValueError, match="larger"):
            dataclasses.replace(FRAME, png=b"x" * (MAX_SCREENSHOT_BYTES + 1))

    def test_empty_picture_is_rejected(self) -> None:
        """A frame always carries picture bytes."""
        with pytest.raises(ValueError, match="empty"):
            dataclasses.replace(FRAME, png=b"")

    def test_negative_matched_count_is_rejected(self) -> None:
        """A count of outlined elements cannot be negative."""
        with pytest.raises(ValueError, match="negative"):
            dataclasses.replace(FRAME, stage=FrameStage.MATCHED, matched_count=-1)


class TestScrapeResult:
    """Checks that a result agrees with its job and its clock."""

    def test_more_pages_than_the_job_allows_are_rejected(self) -> None:
        """A run cannot scrape more pages than its own limit."""
        with pytest.raises(ValueError, match="pages_scraped"):
            dataclasses.replace(RESULT, pages_scraped=JOB.max_pages + 1)

    def test_finishing_before_starting_is_rejected(self) -> None:
        """The end time cannot come before the start time."""
        with pytest.raises(ValueError, match="finished_at"):
            dataclasses.replace(RESULT, finished_at=START_TIME - timedelta(seconds=1))

    def test_duplicate_dataset_names_are_rejected(self) -> None:
        """Each dataset gets its own tab, so names are unique."""
        with pytest.raises(ValueError, match="unique"):
            dataclasses.replace(RESULT, datasets=(DATASET, DATASET))


class TestRecipe:
    """Checks that recipe names are safe to use as file names."""

    @pytest.mark.parametrize(
        "name", ["books", "Books 2026", "my_recipe-v2", "_draft", "کتاب"]
    )
    def test_file_safe_names_are_accepted(self, name: str) -> None:
        """Letters of any script, digits, spaces, underscores and hyphens are allowed."""
        assert Recipe(name, JOB).name == name

    @pytest.mark.parametrize(
        "name", ["", " books", "books ", "../secret", "a/b", "a\\b", "c:x", "x.json", "a" * 65]
    )
    def test_unsafe_names_are_rejected(self, name: str) -> None:
        """Separators, dots, colons, edge spaces and overlong names are refused."""
        with pytest.raises(ValueError, match="file-safe"):
            Recipe(name, JOB)

    @pytest.mark.parametrize(
        "name",
        [
            "CON",
            "nul",
            "Com1",
            "aux",
            "PRN",
            "COM0",
            "lpt0",
            "LPT9",
            "COM¹",
            "com²",
            "LPT³",
            "nul.txt",
            "con .",
            "CON.",
            "Con  ",
            "com1.tar.gz",
            "lpt¹ .json",
        ],
    )
    def test_device_names_are_rejected(self, name: str) -> None:
        """Names Windows reserves for devices are refused in every form Windows reads as one.

        Any case, the superscript digits, an extension and trailing dots or spaces.
        """
        with pytest.raises(ValueError, match="reserved"):
            Recipe(name, JOB)

    @pytest.mark.parametrize("name", ["CONSOLE", "nully", "COM10", "LPT", "com 1", "my con"])
    def test_names_that_only_contain_a_device_name_are_accepted(self, name: str) -> None:
        """A device name inside a longer name is no device name."""
        assert Recipe(name, JOB).name == name


class TestRunRecord:
    """Checks the counts of one history line."""

    def test_valid_record_keeps_its_values(self) -> None:
        """A normal record is stored as given."""
        assert (RECORD.pages_scraped, RECORD.row_count) == (1, 1)

    @pytest.mark.parametrize("pages_scraped", [-1, MAX_PAGES + 1])
    def test_impossible_page_count_is_rejected(self, pages_scraped: int) -> None:
        """Pages are never negative and never exceed ``MAX_PAGES``."""
        with pytest.raises(ValueError, match="pages_scraped"):
            dataclasses.replace(RECORD, pages_scraped=pages_scraped)

    def test_negative_row_count_is_rejected(self) -> None:
        """A run cannot produce a negative number of rows."""
        with pytest.raises(ValueError, match="row_count"):
            dataclasses.replace(RECORD, row_count=-1)

    def test_negative_duration_is_rejected(self) -> None:
        """A run cannot take negative time."""
        with pytest.raises(ValueError, match="duration_seconds"):
            dataclasses.replace(RECORD, duration_seconds=-0.5)

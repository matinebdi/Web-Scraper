import pytest
from scrapelab.core import limits


class TestLimits:
    """Checks that the declared limits agree with each other."""

    def test_default_delay_lies_between_its_bounds(self) -> None:
        """The default politeness delay is inside the range the user may choose from."""
        assert limits.MIN_DELAY_SECONDS <= limits.DEFAULT_DELAY_SECONDS <= limits.MAX_DELAY_SECONDS

    def test_minimum_delay_keeps_the_crawl_polite(self) -> None:
        """No setting lets the crawl request more than one page a second."""
        assert limits.MIN_DELAY_SECONDS >= 1.0

    def test_frame_count_never_ends_a_load_before_the_clock(self) -> None:
        """The pauses between loading pictures alone reach the page-load timeout.

        Taking each picture costs time as well, so a slow page is ended by the clock limit
        ``PAGE_LOAD_TIMEOUT_SECONDS``, as documented, and never early by running out of
        ``MAX_LOADING_FRAMES``.
        """
        paused = limits.MAX_LOADING_FRAMES * limits.PREVIEW_FRAME_INTERVAL_SECONDS
        assert paused >= limits.PAGE_LOAD_TIMEOUT_SECONDS - 1e-9
        assert paused == pytest.approx(limits.PAGE_LOAD_TIMEOUT_SECONDS)

    def test_window_waits_longer_than_one_page_load(self) -> None:
        """Closing the window waits long enough for the page being loaded to finish or time out."""
        assert limits.RUNNER_STOP_TIMEOUT_SECONDS > limits.PAGE_LOAD_TIMEOUT_SECONDS
        assert limits.RUNNER_STOP_TIMEOUT_SECONDS > limits.REQUEST_TIMEOUT_SECONDS

    def test_hung_browser_command_ends_well_before_the_window_gives_up(self) -> None:
        """A hung browser command, plus closing the browser, ends before the window stops waiting.

        One command waits at most ``DRIVER_COMMAND_TIMEOUT_SECONDS``, then the page is given
        up; closing a hung browser takes moments, so the run ends well within
        ``RUNNER_STOP_TIMEOUT_SECONDS``.
        """
        assert limits.DRIVER_COMMAND_TIMEOUT_SECONDS == 15.0
        assert limits.DRIVER_COMMAND_TIMEOUT_SECONDS + 5.0 < limits.RUNNER_STOP_TIMEOUT_SECONDS

    def test_table_limits_allow_a_full_dataset(self) -> None:
        """The page's cell limit holds a large table, and every dataset can be inspected."""
        assert limits.MAX_TABLES_PER_PAGE == 200
        assert limits.MAX_TABLE_CELLS_PER_PAGE == 1_000_000
        assert limits.MAX_TABLE_DEPTH == 10
        assert limits.MAX_TABLES_PER_PAGE > limits.MAX_DATASETS
        assert limits.MAX_TABLE_CELLS_PER_PAGE >= limits.MAX_ROWS_PER_DATASET * 20

    def test_extractor_limits_allow_ordinary_pages(self) -> None:
        """The nesting and reading limits leave room for real nested data and full pages."""
        assert limits.MAX_ITEM_DEPTH == 10
        assert limits.MAX_NESTED_ITEM_NODES == 10_000_000
        assert limits.MAX_RECORD_TEXT_CHARS == limits.MAX_FIELDS * limits.MAX_RESPONSE_BYTES
        assert limits.MAX_HEADING_DEPTH == 6
        assert limits.MAX_LINK_DEPTH == 6
        assert limits.MAX_JSON_LD_BLOCKS == 1_000
        assert limits.MAX_NESTED_ITEM_NODES >= limits.MAX_RESPONSE_BYTES
        assert limits.MAX_JSON_LD_BLOCKS <= limits.MAX_JSON_LD_NODES

    def test_column_limit_holds_every_record_field(self) -> None:
        """A dataset can always hold ``page_url`` and every field a selector job may declare."""
        assert limits.MAX_COLUMNS_PER_DATASET == 500
        assert limits.MAX_COLUMNS_PER_DATASET > limits.MAX_FIELDS + 1

    def test_declared_values(self) -> None:
        """The limits have the values ``docs/structure.md`` gives and explains."""
        assert limits.MAX_PAGES == 50
        assert limits.REQUEST_TIMEOUT_SECONDS == 15.0
        assert limits.PAGE_LOAD_TIMEOUT_SECONDS == 30.0
        assert limits.MAX_REDIRECTS == 5
        assert limits.MAX_RESPONSE_BYTES == 5_000_000
        assert limits.MAX_URL_LENGTH == 2_000
        assert limits.MAX_ROWS_PER_DATASET == 50_000
        assert limits.MAX_DATASETS == 40

    def test_page_and_size_limits_are_positive(self) -> None:
        """Every count and size limit allows at least one unit of work."""
        counts = (
            limits.MAX_PAGES,
            limits.MAX_REDIRECTS,
            limits.MAX_RESPONSE_BYTES,
            limits.MAX_URL_LENGTH,
            limits.MAX_FIELDS,
            limits.MAX_ROWS_PER_DATASET,
            limits.MAX_DATASETS,
            limits.MAX_TABLES_PER_PAGE,
            limits.MAX_TABLE_CELLS_PER_PAGE,
            limits.MAX_TABLE_DEPTH,
            limits.MAX_ITEM_DEPTH,
            limits.MAX_NESTED_ITEM_NODES,
            limits.MAX_RECORD_TEXT_CHARS,
            limits.MAX_HEADING_DEPTH,
            limits.MAX_LINK_DEPTH,
            limits.MAX_JSON_LD_BLOCKS,
            limits.MAX_JSON_LD_NODES,
            limits.MAX_LOG_LINES,
            limits.MAX_SCROLL_STEPS,
            limits.MAX_HIGHLIGHTED_ELEMENTS,
            limits.MAX_SCREENSHOT_BYTES,
            limits.MAX_HTML_PREVIEW_CHARS,
            limits.MAX_PREVIEW_PAGES,
            limits.MAX_RECIPES,
            limits.MAX_HISTORY_RECORDS,
        )
        assert all(count > 0 for count in counts)

    def test_pick_limits(self) -> None:
        """A pick waits minutes, looks often, and proposes fewer fields than a job holds."""
        assert limits.PICK_TIMEOUT_SECONDS == 300.0
        assert limits.PICK_POLL_SECONDS == 0.3
        assert limits.MAX_PICK_FIELDS == 8
        assert limits.MAX_PICK_SELECTOR_CHARS == 500
        assert 0 < limits.PICK_POLL_SECONDS < limits.PICK_TIMEOUT_SECONDS
        assert 0 < limits.MAX_PICK_FIELDS <= limits.MAX_FIELDS

    def test_user_agent_names_the_program(self) -> None:
        """The user agent is a plain product token, so robots.txt rules can address it."""
        assert limits.USER_AGENT.startswith("scrapelab")
        assert " " not in limits.USER_AGENT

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

    def test_loading_frames_add_up_to_the_page_load_timeout(self) -> None:
        """Waiting for a page in live-preview steps takes exactly the page-load timeout."""
        waited = limits.MAX_LOADING_FRAMES * limits.PREVIEW_FRAME_INTERVAL_SECONDS
        assert waited == pytest.approx(limits.PAGE_LOAD_TIMEOUT_SECONDS)

    def test_window_waits_longer_than_one_page_load(self) -> None:
        """Closing the window waits long enough for the page being loaded to finish or time out."""
        assert limits.RUNNER_STOP_TIMEOUT_SECONDS > limits.PAGE_LOAD_TIMEOUT_SECONDS
        assert limits.RUNNER_STOP_TIMEOUT_SECONDS > limits.REQUEST_TIMEOUT_SECONDS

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

    def test_user_agent_names_the_program(self) -> None:
        """The user agent is a plain product token, so robots.txt rules can address it."""
        assert limits.USER_AGENT.startswith("scrapelab")
        assert " " not in limits.USER_AGENT

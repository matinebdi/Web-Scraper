import subprocess
import sys
from pathlib import Path
from typing import Final

import pytest

from scrapelab.core.crawl.console_app import (
    EXIT_BAD_INPUT,
    EXIT_BLOCKED,
    EXIT_COMPLETED,
    EXIT_PAGE_LIMIT,
)
from tests.support.sample_site import SampleSite

PROJECT_FOLDER: Final[Path] = Path(__file__).resolve().parent.parent
MAIN_SCRIPT: Final[Path] = PROJECT_FOLDER / "main.py"
RUN_TIMEOUT_SECONDS: Final[float] = 120.0


class TestMain:
    """Behaviour of ``main.py`` run as a program with ``--headless URL`` and its options."""

    def test_headless_run_prints_verdict_and_datasets(self, sample_site: SampleSite) -> None:
        """The home page completes with code 0, printing the verdict and dataset summaries."""
        url = sample_site.url("/index.html")
        completed = self._run_headless(url)
        assert completed.returncode == EXIT_COMPLETED, completed.stderr
        assert f"robots.txt allows {url}" in completed.stdout
        assert f"Page 1 scraped: {url}" in completed.stdout
        assert "  Links [links]: " in completed.stdout
        assert "  Metadata [metadata]: " in completed.stdout
        assert "Result: COMPLETED - " in completed.stdout
        assert "Traceback" not in completed.stderr

    def test_headless_blocked_run_shows_the_rule(self, sample_site: SampleSite) -> None:
        """A page robots.txt forbids gives a non-zero code and prints the deciding rule."""
        url = sample_site.url("/private/staff.html")
        completed = self._run_headless(url)
        assert completed.returncode == EXIT_BLOCKED
        assert f"robots.txt BLOCKS {url}" in completed.stdout
        assert "Disallow: /private/" in completed.stdout
        assert "Result: BLOCKED - " in completed.stdout
        assert sample_site.hits == ("/robots.txt",)

    def test_headless_run_follows_the_next_link(self, sample_site: SampleSite) -> None:
        """``--max-pages 2 --next a.next`` scrapes two listing pages and stops at the limit."""
        url = sample_site.url("/listing/page-1.html")
        completed = self._run_headless(url, "--max-pages", "2", "--next", "a.next")
        assert completed.returncode == EXIT_PAGE_LIMIT, completed.stderr
        assert "Page 2 scraped: " in completed.stdout
        assert sample_site.hits == ("/robots.txt", "/listing/page-1.html", "/listing/page-2.html")

    def test_headless_run_follows_a_page_pattern(self, sample_site: SampleSite) -> None:
        """A ``--next`` value with ``{page}`` numbers the pages instead of following a link."""
        pattern = sample_site.url("/listing/page-{page}.html")
        url = sample_site.url("/listing/page-1.html")
        completed = self._run_headless(url, "--max-pages", "2", "--next", pattern)
        assert completed.returncode == EXIT_PAGE_LIMIT, completed.stderr
        assert sample_site.hits == ("/robots.txt", "/listing/page-1.html", "/listing/page-2.html")

    @pytest.mark.parametrize(
        "options",
        [
            ("--max-pages", "two"),
            ("--max-pages", "0"),
            ("--next", "a.next[["),
            ("--next", "   "),
        ],
    )
    def test_bad_option_values_are_bad_input(
        self, sample_site: SampleSite, options: tuple[str, str]
    ) -> None:
        """An unusable page count or next-page value exits with ``EXIT_BAD_INPUT``, unrequested."""
        completed = self._run_headless(sample_site.url("/listing/page-1.html"), *options)
        assert completed.returncode == EXIT_BAD_INPUT
        assert "Traceback" not in completed.stderr
        assert sample_site.hits == ()

    @pytest.mark.parametrize("options", [("--max-pages", "2"), ("--next", "a.next")])
    def test_options_without_headless_are_bad_input(self, options: tuple[str, str]) -> None:
        """``--max-pages`` and ``--next`` shape a console run, so they need ``--headless``."""
        completed = self._run_main(*options)
        assert completed.returncode == EXIT_BAD_INPUT
        assert "--headless" in completed.stderr

    def _run_headless(self, url: str, *options: str) -> subprocess.CompletedProcess[str]:
        """Run ``main.py --headless <url>`` with options and capture its output."""
        return self._run_main("--headless", url, *options)

    def _run_main(self, *arguments: str) -> subprocess.CompletedProcess[str]:
        """Run ``main.py`` with arguments in a fresh interpreter and capture its output."""
        return subprocess.run(  # noqa: S603 - fixed command; the address comes from the test site
            [sys.executable, str(MAIN_SCRIPT), *arguments],
            cwd=PROJECT_FOLDER,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=RUN_TIMEOUT_SECONDS,
            check=False,
        )

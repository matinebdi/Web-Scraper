import subprocess
import sys
from pathlib import Path
from typing import Final

from scrapelab.core.crawl.console_app import EXIT_BLOCKED, EXIT_COMPLETED
from tests.support.sample_site import SampleSite

PROJECT_FOLDER: Final[Path] = Path(__file__).resolve().parent.parent
MAIN_SCRIPT: Final[Path] = PROJECT_FOLDER / "main.py"
RUN_TIMEOUT_SECONDS: Final[float] = 120.0


class TestMain:
    """Behaviour of ``main.py`` run as a program with ``--headless URL``."""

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

    def _run_headless(self, url: str) -> subprocess.CompletedProcess[str]:
        """Run ``main.py --headless <url>`` in a fresh interpreter and capture its output."""
        return subprocess.run(  # noqa: S603 - fixed command; the address comes from the test site
            [sys.executable, str(MAIN_SCRIPT), "--headless", url],
            cwd=PROJECT_FOLDER,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=RUN_TIMEOUT_SECONDS,
            check=False,
        )

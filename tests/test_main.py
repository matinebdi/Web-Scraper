import os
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
WORK_VARIABLE: Final[str] = "SCRAPELAB_WORK"


class TestMain:
    """Behaviour of ``main.py`` run as a program with ``--headless URL`` and its options."""

    def test_headless_run_prints_verdict_and_datasets(
        self, sample_site: SampleSite, tmp_path: Path
    ) -> None:
        """The home page completes with code 0, printing the verdict and dataset summaries."""
        url = sample_site.url("/index.html")
        completed = self._run_headless(tmp_path, url)
        assert completed.returncode == EXIT_COMPLETED, completed.stderr
        assert f"robots.txt allows {url}" in completed.stdout
        assert f"Page 1 scraped: {url}" in completed.stdout
        assert "  Links [links]: " in completed.stdout
        assert "  Metadata [metadata]: " in completed.stdout
        assert "Result: COMPLETED - " in completed.stdout
        assert "Traceback" not in completed.stderr

    def test_headless_blocked_run_shows_the_rule(
        self, sample_site: SampleSite, tmp_path: Path
    ) -> None:
        """A page robots.txt forbids gives a non-zero code and prints the deciding rule."""
        url = sample_site.url("/private/staff.html")
        completed = self._run_headless(tmp_path, url)
        assert completed.returncode == EXIT_BLOCKED
        assert f"robots.txt BLOCKS {url}" in completed.stdout
        assert "Disallow: /private/" in completed.stdout
        assert "Result: BLOCKED - " in completed.stdout
        assert sample_site.hits == ("/robots.txt",)

    def test_headless_run_follows_the_next_link(
        self, sample_site: SampleSite, tmp_path: Path
    ) -> None:
        """``--max-pages 2 --next a.next`` scrapes two listing pages and stops at the limit."""
        url = sample_site.url("/listing/page-1.html")
        completed = self._run_headless(tmp_path, url, "--max-pages", "2", "--next", "a.next")
        assert completed.returncode == EXIT_PAGE_LIMIT, completed.stderr
        assert "Page 2 scraped: " in completed.stdout
        assert sample_site.hits == ("/robots.txt", "/listing/page-1.html", "/listing/page-2.html")

    def test_headless_run_follows_a_page_pattern(
        self, sample_site: SampleSite, tmp_path: Path
    ) -> None:
        """A ``--next`` value with ``{page}`` numbers the pages instead of following a link."""
        pattern = sample_site.url("/listing/page-{page}.html")
        url = sample_site.url("/listing/page-1.html")
        completed = self._run_headless(tmp_path, url, "--max-pages", "2", "--next", pattern)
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
        self, sample_site: SampleSite, options: tuple[str, str], tmp_path: Path
    ) -> None:
        """An unusable page count or next-page value exits with ``EXIT_BAD_INPUT``, unrequested."""
        completed = self._run_headless(tmp_path, sample_site.url("/listing/page-1.html"), *options)
        assert completed.returncode == EXIT_BAD_INPUT
        assert "Traceback" not in completed.stderr
        assert sample_site.hits == ()

    @pytest.mark.parametrize("options", [("--max-pages", "2"), ("--next", "a.next")])
    def test_options_without_headless_are_bad_input(
        self, options: tuple[str, str], tmp_path: Path
    ) -> None:
        """``--max-pages`` and ``--next`` shape a console run, so they need ``--headless``."""
        completed = self._run_main(tmp_path, *options)
        assert completed.returncode == EXIT_BAD_INPUT
        assert "--headless" in completed.stderr

    def test_work_dir_is_made_at_start(self, sample_site: SampleSite, tmp_path: Path) -> None:
        """``--work-dir`` names the work folder, which is made before the run."""
        work = tmp_path / "chosen" / "work"
        url = sample_site.url("/index.html")
        completed = self._run_main(tmp_path / "unused", "--work-dir", str(work), "--headless", url)
        assert completed.returncode == EXIT_COMPLETED, completed.stderr
        assert work.is_dir()
        assert not (tmp_path / "unused").exists()

    def test_environment_names_the_work_folder(
        self, sample_site: SampleSite, tmp_path: Path
    ) -> None:
        """Without ``--work-dir``, ``SCRAPELAB_WORK`` names the work folder."""
        work = tmp_path / "from-environment"
        completed = self._run_headless(work, sample_site.url("/index.html"))
        assert completed.returncode == EXIT_COMPLETED, completed.stderr
        assert work.is_dir()

    def test_a_file_as_work_folder_is_bad_input(
        self, sample_site: SampleSite, tmp_path: Path
    ) -> None:
        """A work folder that is an existing file is refused in plain words, unrequested."""
        blocker = tmp_path / "work.txt"
        blocker.write_text("not a folder", encoding="utf-8")
        url = sample_site.url("/index.html")
        completed = self._run_main(tmp_path, "--work-dir", str(blocker), "--headless", url)
        assert completed.returncode == EXIT_BAD_INPUT
        assert "is a file" in completed.stderr
        assert "Traceback" not in completed.stderr
        assert sample_site.hits == ()

    def _run_headless(
        self, work: Path, url: str, *options: str
    ) -> subprocess.CompletedProcess[str]:
        """Run ``main.py --headless <url>`` with options and capture its output."""
        return self._run_main(work, "--headless", url, *options)

    def _run_main(self, work: Path, *arguments: str) -> subprocess.CompletedProcess[str]:
        """Run ``main.py`` with arguments in a fresh interpreter and capture its output.

        The work folder is named by the environment variable, so no run writes into the
        user's own home folder.
        """
        environment = {**os.environ, WORK_VARIABLE: str(work)}
        return subprocess.run(  # noqa: S603 - fixed command; the address comes from the test site
            [sys.executable, str(MAIN_SCRIPT), *arguments],
            cwd=PROJECT_FOLDER,
            env=environment,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=RUN_TIMEOUT_SECONDS,
            check=False,
        )

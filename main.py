import argparse
import io
import os
import sys
from pathlib import Path
from typing import Final

import requests

from scrapelab.core.crawl.console_app import (
    CONSOLE_PAGES,
    EXIT_BAD_INPUT,
    NO_NEXT_PAGE,
    ConsoleApp,
)
from scrapelab.core.crawl.console_observer import ConsoleObserver
from scrapelab.core.crawl.job_planner import JobPlanner
from scrapelab.core.crawl.scrape_service import ScrapeService
from scrapelab.core.downloads.download_service import DownloadService
from scrapelab.core.exporters.csv_exporter import CsvExporter
from scrapelab.core.exporters.export_service import ExportService
from scrapelab.core.exporters.json_exporter import JsonExporter
from scrapelab.core.exporters.sqlite_exporter import SqliteExporter
from scrapelab.core.exporters.xlsx_exporter import XlsxExporter
from scrapelab.core.models import ExportFormat
from scrapelab.core.pick.pick_service import PickService
from scrapelab.core.sources.chrome_driver_factory import ChromeDriverFactory
from scrapelab.core.storage.history_store import HistoryStore
from scrapelab.core.storage.job_codec import JobCodec
from scrapelab.core.storage.recipe_store import RecipeStore
from scrapelab.ui.app.desktop_app import DesktopApp
from scrapelab.ui.app.work_folder import WORK_FOLDER_VARIABLE, WorkFolder

DEFAULT_WORK_FOLDER: Final[Path] = Path.home() / "scrapelab"
WORK_DIR_HELP: Final[str] = (
    "folder for recipes, history, exports and downloads "
    f"(default: ${WORK_FOLDER_VARIABLE}, else {DEFAULT_WORK_FOLDER})"
)
NEXT_HELP: Final[str] = (
    "with --headless: CSS selector of the next-page link, or an address with {page}"
)


def main() -> int:
    """Build the shared objects, then run the console front end or the desktop window.

    One HTTP session serves every run, every file download and every pick, and is closed
    on exit. Recipes, run history, exports and downloaded files live in the work folder
    (``WorkFolder``): the one ``--work-dir PATH`` names, else the one the environment
    variable ``SCRAPELAB_WORK`` names, else ``DEFAULT_WORK_FOLDER`` in the user's home
    folder. The work folder itself is made at start; nothing is written inside it until
    a recipe, a run record, an export or a downloaded file is saved.

    ``--max-pages N`` and ``--next SELECTOR_OR_PATTERN`` shape a console run: how many
    pages it may scrape, and how the next page is found (a value containing ``{page}`` is
    an address pattern, anything else a CSS selector of the next-page link). Both need
    ``--headless``.

    Returns:
        Process exit status: with ``--headless URL`` the code of ``ConsoleApp.run`` (0 only
        when the run completed); ``EXIT_BAD_INPUT`` (2) when ``--max-pages`` is not a
        whole number, ``--max-pages`` or ``--next`` is given without ``--headless``, or the
        work folder is a file or cannot be made, as for any other command line argparse
        cannot read; otherwise the exit code of the
        desktop window's event loop, 0 after the window was closed normally.
    """
    parser = argparse.ArgumentParser(
        prog="scrapelab", description="Scrape a web page politely, with a window or headless."
    )
    parser.add_argument(
        "--headless", metavar="URL", help="scrape in the console instead of the window"
    )
    parser.add_argument(
        "--max-pages",
        metavar="N",
        help=f"with --headless: most pages to scrape (default {CONSOLE_PAGES})",
    )
    parser.add_argument("--next", metavar="SELECTOR_OR_PATTERN", help=NEXT_HELP)
    parser.add_argument("--work-dir", metavar="PATH", help=WORK_DIR_HELP)
    arguments = parser.parse_args()
    try:
        work = WorkFolder.choose(arguments.work_dir, os.environ, DEFAULT_WORK_FOLDER)
        work.create()
    except ValueError as error:
        print(f"error: {error}", file=sys.stderr)
        return EXIT_BAD_INPUT
    shaping = arguments.max_pages is not None or arguments.next is not None
    if arguments.headless is None and shaping:
        print("error: --max-pages and --next need --headless URL", file=sys.stderr)
        return EXIT_BAD_INPUT
    max_pages = CONSOLE_PAGES
    if arguments.max_pages is not None:
        try:
            max_pages = int(arguments.max_pages)
        except ValueError:
            message = f"error: --max-pages needs a whole number, got {arguments.max_pages!r}"
            print(message, file=sys.stderr)
            return EXIT_BAD_INPUT
    next_page = NO_NEXT_PAGE if arguments.next is None else arguments.next
    if isinstance(sys.stdout, io.TextIOWrapper):
        # Page text can hold characters the console's code page cannot show.
        sys.stdout.reconfigure(errors="replace")
    with requests.Session() as session:
        planner = JobPlanner(session, ChromeDriverFactory(), ChromeDriverFactory(show_window=True))
        service = ScrapeService(planner)
        exports = ExportService(
            work.exports,
            {
                ExportFormat.CSV: CsvExporter(),
                ExportFormat.JSON: JsonExporter(),
                ExportFormat.XLSX: XlsxExporter(),
                ExportFormat.SQLITE: SqliteExporter(),
            },
        )
        recipes = RecipeStore(work.recipes, JobCodec())
        history = HistoryStore(work.history_file)
        downloads = DownloadService(session, work.downloads)
        if arguments.headless is not None:
            console = ConsoleApp(service, ConsoleObserver())
            return console.run(arguments.headless, max_pages, next_page)
        picks = PickService(session, ChromeDriverFactory(show_window=True))
        return DesktopApp(service, exports, recipes, history, downloads, picks, work.root).run()


if __name__ == "__main__":
    sys.exit(main())

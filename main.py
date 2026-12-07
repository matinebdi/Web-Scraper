import argparse
import io
import sys
from pathlib import Path
from typing import Final

import requests

from scrapelab.core.crawl.console_app import ConsoleApp
from scrapelab.core.crawl.console_observer import ConsoleObserver
from scrapelab.core.crawl.job_planner import JobPlanner
from scrapelab.core.crawl.scrape_service import ScrapeService
from scrapelab.core.exporters.csv_exporter import CsvExporter
from scrapelab.core.exporters.export_service import ExportService
from scrapelab.core.exporters.json_exporter import JsonExporter
from scrapelab.core.exporters.sqlite_exporter import SqliteExporter
from scrapelab.core.exporters.xlsx_exporter import XlsxExporter
from scrapelab.core.models import ExportFormat
from scrapelab.core.sources.chrome_driver_factory import ChromeDriverFactory
from scrapelab.core.storage.history_store import HistoryStore
from scrapelab.core.storage.job_codec import JobCodec
from scrapelab.core.storage.recipe_store import RecipeStore

DATA_FOLDER: Final[Path] = Path.home() / "scrapelab"
RECIPES_FOLDER: Final[Path] = DATA_FOLDER / "recipes"
HISTORY_FILE: Final[Path] = DATA_FOLDER / "history.json"
EXPORTS_FOLDER: Final[Path] = DATA_FOLDER / "exports"
EXIT_WINDOW_MISSING: Final[int] = 1
WINDOW_MISSING_MESSAGE: Final[str] = (
    "The desktop window is not built yet; run with --headless URL to scrape one page."
)


def main() -> int:
    """Build the shared objects, then run the console front end or the desktop window.

    One HTTP session serves every run and is closed on exit. Recipes, run history and
    exports live under ``DATA_FOLDER`` in the user's home folder; nothing is written there
    until a recipe, a run record or an export is saved.

    Returns:
        Process exit status: with ``--headless URL`` the code of ``ConsoleApp.run`` (0 only
        when the run completed); otherwise the desktop window's code, or
        ``EXIT_WINDOW_MISSING`` while the window is not built.
    """
    parser = argparse.ArgumentParser(
        prog="scrapelab", description="Scrape a web page politely, with a window or headless."
    )
    parser.add_argument(
        "--headless", metavar="URL", help="scrape one page in the console instead of the window"
    )
    arguments = parser.parse_args()
    if isinstance(sys.stdout, io.TextIOWrapper):
        # Page text can hold characters the console's code page cannot show.
        sys.stdout.reconfigure(errors="replace")
    with requests.Session() as session:
        service = ScrapeService(JobPlanner(session, ChromeDriverFactory()))
        exports = ExportService(
            EXPORTS_FOLDER,
            {
                ExportFormat.CSV: CsvExporter(),
                ExportFormat.JSON: JsonExporter(),
                ExportFormat.XLSX: XlsxExporter(),
                ExportFormat.SQLITE: SqliteExporter(),
            },
        )
        recipes = RecipeStore(RECIPES_FOLDER, JobCodec())
        history = HistoryStore(HISTORY_FILE)
        if arguments.headless is not None:
            return ConsoleApp(service, ConsoleObserver()).run(arguments.headless)
        # The desktop branch replaces the next two lines:
        # return DesktopApp(service, exports, recipes, history).run()
        print(WINDOW_MISSING_MESSAGE, file=sys.stderr)
        return EXIT_WINDOW_MISSING


if __name__ == "__main__":
    sys.exit(main())

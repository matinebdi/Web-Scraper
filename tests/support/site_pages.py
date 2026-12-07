from pathlib import Path
from typing import Final

from scrapelab.core.models import FetchedPage

SITE_FOLDER: Final[Path] = Path(__file__).resolve().parent.parent / "data" / "site"
SITE_ADDRESS: Final[str] = "http://127.0.0.1:8000"
INLINE_PATH: Final[str] = "inline.html"
OK_STATUS: Final[int] = 200


class SitePages:
    """Builds ``FetchedPage`` objects from the test site's files or from inline HTML.

    Pages get an address on ``SITE_ADDRESS`` as if they had been downloaded from the
    sample site, but nothing is requested: extractors and paginators only read the page.
    """

    def url(self, path: str) -> str:
        """Address a file of the test site would have.

        Args:
            path: Path below ``tests/data/site``, written with forward slashes and no
                leading slash, such as ``listing/page-1.html``.

        Returns:
            The absolute ``http://127.0.0.1:8000/<path>`` address.

        Raises:
            ValueError: If ``path`` starts with a slash.
        """
        if path.startswith("/"):
            raise ValueError(f"path must be relative to the site folder, got {path!r}")
        return f"{SITE_ADDRESS}/{path}"

    def page(self, path: str, page_number: int = 1) -> FetchedPage:
        """Load one file of the test site as a downloaded page.

        Args:
            path: Path below ``tests/data/site``, such as ``listing/page-1.html``.
            page_number: Position of the page in the run, starting at 1.

        Returns:
            The page, with status 200 and the address from ``url``.

        Raises:
            ValueError: If ``path`` starts with a slash or leaves the site folder.
            FileNotFoundError: If the file does not exist.
        """
        file = (SITE_FOLDER / path).resolve()
        if not file.is_relative_to(SITE_FOLDER):
            raise ValueError(f"path leaves the site folder: {path!r}")
        html = file.read_text(encoding="utf-8")
        return FetchedPage(self.url(path), OK_STATUS, html, page_number)

    def inline(self, html: str, path: str = INLINE_PATH, page_number: int = 1) -> FetchedPage:
        """Wrap a piece of HTML written in a test as a downloaded page.

        Args:
            html: The page's HTML, complete or a fragment.
            path: Path the page pretends to have below the site address.
            page_number: Position of the page in the run, starting at 1.

        Returns:
            The page, with status 200 and the address from ``url``.

        Raises:
            ValueError: If ``path`` starts with a slash.
        """
        return FetchedPage(self.url(path), OK_STATUS, html, page_number)

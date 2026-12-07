from typing import Final

from scrapelab.core.extractors.metadata_extractor import MetadataExtractor
from scrapelab.core.models import PAGE_URL_COLUMN, DatasetKind

from tests.support.site_pages import SitePages

PAGES: Final[SitePages] = SitePages()


class TestMetadataExtractor:
    """Behaviour of MetadataExtractor on the home page and on edge cases."""

    def test_home_page_metadata(self) -> None:
        """Title, canonical address, language, then every named ``meta`` in order."""
        page = PAGES.page("index.html")
        (metadata,) = MetadataExtractor().extract(page)
        assert metadata.name == "Metadata"
        assert metadata.kind is DatasetKind.METADATA
        assert metadata.columns == (PAGE_URL_COLUMN, "name", "value")
        assert [row[1:] for row in metadata.rows] == [
            ("title", "Sample Shop - Home"),
            ("canonical", PAGES.url("index.html")),
            ("lang", "en"),
            ("description", "A small offline shop used to test the scrapelab scraper."),
            ("keywords", "lamps, tables, cushions"),
            ("og:title", "Sample Shop"),
            ("og:type", "website"),
            ("og:url", "https://shop.example.com/"),
            ("og:image", "/images/logo.svg"),
        ]

    def test_meta_without_content_or_name_is_skipped(self) -> None:
        """``charset``, ``http-equiv`` and nameless ``meta`` elements are left out."""
        html = (
            "<head><meta charset='utf-8'><meta http-equiv='refresh' content='5'>"
            "<meta name='robots'><meta name=' ' property='og:site_name' content='Shop'>"
            "<meta name='author' content=''></head>"
        )
        (metadata,) = MetadataExtractor().extract(PAGES.inline(html))
        assert [row[1:] for row in metadata.rows] == [("og:site_name", "Shop"), ("author", "")]

    def test_page_with_only_title_and_language(self) -> None:
        """The empty page still has a title and a language."""
        (metadata,) = MetadataExtractor().extract(PAGES.page("empty.html"))
        assert [row[1:] for row in metadata.rows] == [("title", "Nothing here"), ("lang", "en")]

    def test_page_without_metadata_gives_nothing(self) -> None:
        """A fragment with no title, language or ``meta`` gives an empty tuple."""
        assert MetadataExtractor().extract(PAGES.inline("<p>plain</p><title> </title>")) == ()

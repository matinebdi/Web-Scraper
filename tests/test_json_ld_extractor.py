import json
import logging
import time
from typing import Final

import pytest
from scrapelab.core.extractors.json_ld_extractor import JsonLdExtractor
from scrapelab.core.limits import MAX_JSON_LD_BLOCKS, MAX_JSON_LD_NODES
from scrapelab.core.models import PAGE_URL_COLUMN, DatasetKind

from tests.support.site_pages import SitePages

PAGES: Final[SitePages] = SitePages()
NESTED_DEPTH: Final[int] = 300
PARSER_BREAKING_DEPTH: Final[int] = 100_000
VALID_BLOCK: Final[str] = '<script type="application/ld+json">{"name": "ok"}</script>'
INVALID_BLOCK: Final[str] = '<script type="application/ld+json">x</script>'
EXTRACTOR_LOGGER: Final[str] = "scrapelab.core.extractors.json_ld_extractor"
QUICK_SECONDS: Final[float] = 5.0


class TestJsonLdExtractor:
    """Behaviour of JsonLdExtractor on valid, broken, deep and oversized blocks."""

    def _script(self, data: str) -> str:
        """Wrap JSON text in a JSON-LD script element."""
        return f'<script type="application/ld+json">{data}</script>'

    def test_home_page_block_is_flattened(self) -> None:
        """Nested objects and lists become dotted and indexed paths in source order."""
        page = PAGES.page("index.html")
        (json_ld,) = JsonLdExtractor().extract(page)
        assert json_ld.name == "JSON-LD"
        assert json_ld.kind is DatasetKind.JSON_LD
        assert json_ld.columns == (PAGE_URL_COLUMN, "block", "path", "value")
        values = {row[2]: row[3] for row in json_ld.rows}
        assert values["@type"] == "Product"
        assert values["offers.price"] == "49.90"
        assert values["image[0]"] == "/images/lamp.svg"
        assert values["image[1]"] == "/images/banner.svg"
        assert values["brand.name"] == "Lumen & Co"
        assert values["review[1].author.name"] == "Ben"
        assert values["review[0].reviewRating.ratingValue"] == "5"
        assert {row[1] for row in json_ld.rows} == {"1"}
        assert [row[2] for row in json_ld.rows][:4] == ["@context", "@type", "name", "sku"]

    def test_leaf_values_are_written_as_text(self) -> None:
        """Numbers, booleans and null become text; empty containers give no row."""
        data = '[{"n": 4.5, "yes": true, "no": false, "none": null, "empty": [], "obj": {}}]'
        (json_ld,) = JsonLdExtractor().extract(PAGES.inline(self._script(data)))
        assert [row[2:] for row in json_ld.rows] == [
            ("[0].n", "4.5"),
            ("[0].yes", "true"),
            ("[0].no", "false"),
            ("[0].none", ""),
        ]

    def test_bare_value_block_has_the_empty_path(self) -> None:
        """A block that is a single string is one row with an empty path."""
        (json_ld,) = JsonLdExtractor().extract(PAGES.inline(self._script('"hello"')))
        assert [row[1:] for row in json_ld.rows] == [("1", "", "hello")]

    def test_broken_page_gives_nothing(self) -> None:
        """A page whose only block is not valid JSON gives an empty tuple."""
        assert JsonLdExtractor().extract(PAGES.page("broken-jsonld.html")) == ()

    def test_broken_block_is_skipped_and_logged(self, caplog: pytest.LogCaptureFixture) -> None:
        """The other blocks still count, and keep their number on the page."""
        html = self._script("{broken") + VALID_BLOCK
        with caplog.at_level(logging.WARNING):
            (json_ld,) = JsonLdExtractor().extract(PAGES.inline(html))
        assert [row[1:] for row in json_ld.rows] == [("2", "name", "ok")]
        assert "skipped JSON-LD block 1" in caplog.text

    def test_media_type_is_matched_loosely(self) -> None:
        """Case, spaces and a charset parameter do not hide a block; other types do."""
        html = (
            '<script type=" Application/LD+JSON; charset=utf-8 ">{"a": 1}</script>'
            '<script type="application/json">{"b": 2}</script><script>{"c": 3}</script>'
        )
        (json_ld,) = JsonLdExtractor().extract(PAGES.inline(html))
        assert [row[1:] for row in json_ld.rows] == [("1", "a", "1")]

    def test_deep_nesting_is_walked_without_recursion(self) -> None:
        """A block nested hundreds of levels deep gives its one leaf with the full path."""
        data = '{"a": ' * NESTED_DEPTH + '"leaf"' + "}" * NESTED_DEPTH
        (json_ld,) = JsonLdExtractor().extract(PAGES.inline(self._script(data)))
        assert json_ld.rows[0][2] == ".".join(["a"] * NESTED_DEPTH)
        assert json_ld.rows[0][3] == "leaf"

    def test_nesting_too_deep_for_the_parser_is_skipped(self) -> None:
        """A block the JSON parser cannot nest that deep is skipped, not a crash."""
        data = "[" * PARSER_BREAKING_DEPTH + "]" * PARSER_BREAKING_DEPTH
        html = self._script(data) + VALID_BLOCK
        (json_ld,) = JsonLdExtractor().extract(PAGES.inline(html))
        assert [row[1:] for row in json_ld.rows] == [("2", "name", "ok")]

    def test_walk_stops_at_the_node_limit(self, caplog: pytest.LogCaptureFixture) -> None:
        """At most ``MAX_JSON_LD_NODES`` values are visited per page, with a warning."""
        data = json.dumps(list(range(MAX_JSON_LD_NODES + 100)))
        html = self._script(data) + VALID_BLOCK
        with caplog.at_level(logging.WARNING):
            (json_ld,) = JsonLdExtractor().extract(PAGES.inline(html))
        assert len(json_ld.rows) == MAX_JSON_LD_NODES - 1
        assert json_ld.rows[-1][2:] == (f"[{MAX_JSON_LD_NODES - 2}]", str(MAX_JSON_LD_NODES - 2))
        assert {row[1] for row in json_ld.rows} == {"1"}
        assert "the rest is skipped" in caplog.text

    def test_node_limit_counts_across_blocks(self) -> None:
        """The limit is shared by all blocks of a page, not reset for each block."""
        half = MAX_JSON_LD_NODES // 2
        block = self._script(json.dumps(list(range(half))))
        (json_ld,) = JsonLdExtractor().extract(PAGES.inline(block * 3))
        assert len(json_ld.rows) == MAX_JSON_LD_NODES - 2
        assert {row[1] for row in json_ld.rows} == {"1", "2"}

    def test_page_without_blocks_gives_nothing(self) -> None:
        """The empty page gives an empty tuple."""
        assert JsonLdExtractor().extract(PAGES.page("empty.html")) == ()

    def test_blocks_past_the_block_limit_are_skipped(
        self, caplog: pytest.LogCaptureFixture
    ) -> None:
        """Only the first ``MAX_JSON_LD_BLOCKS`` blocks are read; one warning names the rest."""
        html = VALID_BLOCK * (MAX_JSON_LD_BLOCKS + 5)
        with caplog.at_level(logging.WARNING, logger=EXTRACTOR_LOGGER):
            (dataset,) = JsonLdExtractor().extract(PAGES.inline(html))
        assert len(dataset.rows) == MAX_JSON_LD_BLOCKS
        assert dataset.rows[-1][1] == str(MAX_JSON_LD_BLOCKS)
        assert [record.levelno for record in caplog.records] == [logging.WARNING]
        assert str(MAX_JSON_LD_BLOCKS) in caplog.records[0].getMessage()


class TestJsonLdExtractorWorkIsBounded:
    """Hostile pages finish quickly."""

    @pytest.mark.parametrize(
        "html",
        [
            pytest.param(INVALID_BLOCK * 100_000, id="100000-invalid-blocks"),
            pytest.param("<script type=x>1</script>" * 190_000, id="190000-other-scripts"),
            pytest.param(
                "<span>" * 200_000 + INVALID_BLOCK * 1_000, id="deep-blocks"
            ),
        ],
    )
    def test_hostile_page_is_read_quickly(self, html: str) -> None:
        """Numerous, foreign and deep blocks are read in time."""
        began = time.perf_counter()
        JsonLdExtractor().extract(PAGES.inline(html))
        assert time.perf_counter() - began < QUICK_SECONDS

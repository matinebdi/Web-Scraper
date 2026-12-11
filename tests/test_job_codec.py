import json
from collections.abc import Mapping
from types import MappingProxyType
from typing import Final

import pytest
from scrapelab.core.errors import StorageError
from scrapelab.core.limits import MAX_FIELDS
from scrapelab.core.models import (
    DatasetKind,
    ExtractMode,
    FetchMode,
    FieldSpec,
    ScrapeJob,
)
from scrapelab.core.storage.job_codec import (
    JOB_FORMAT_VERSION,
    JOB_KEYS,
    OPTIONAL_JOB_KEYS,
    SIGN_IN_KEY,
    JobCodec,
)

SELECTOR_JOB: Final[ScrapeJob] = ScrapeJob(
    start_url="https://books.example.com/catalogue/page-1.html",
    fetch_mode=FetchMode.BROWSER,
    extract_mode=ExtractMode.SELECTORS,
    auto_kinds=frozenset({DatasetKind.TABLE, DatasetKind.LINKS}),
    item_selector="article.product_pod",
    fields=(
        FieldSpec("title", "h3 a", "title"),
        FieldSpec("price", "p.price_color", ""),
        FieldSpec("Prix (€)", "p.prix", "data-prix"),
    ),
    next_page="https://books.example.com/catalogue/page-{page}.html",
    max_pages=12,
    delay_seconds=2.5,
)
AUTO_JOB: Final[ScrapeJob] = ScrapeJob(
    start_url="http://127.0.0.1:8765/index.html",
    fetch_mode=FetchMode.HTTP,
    extract_mode=ExtractMode.AUTO,
    auto_kinds=frozenset(DatasetKind),
    item_selector="",
    fields=(),
    next_page="",
    max_pages=1,
    delay_seconds=1.0,
)
WINDOW_JOB: Final[ScrapeJob] = ScrapeJob(
    start_url="https://books.example.com/",
    fetch_mode=FetchMode.BROWSER_WINDOW,
    extract_mode=ExtractMode.AUTO,
    auto_kinds=frozenset({DatasetKind.HEADINGS}),
    item_selector="",
    fields=(),
    next_page="li.next a",
    max_pages=3,
    delay_seconds=1.0,
)
SIGN_IN_JOB: Final[ScrapeJob] = ScrapeJob(
    start_url="https://books.example.com/account/orders",
    fetch_mode=FetchMode.BROWSER_WINDOW,
    extract_mode=ExtractMode.AUTO,
    auto_kinds=frozenset({DatasetKind.TABLE}),
    item_selector="",
    fields=(),
    next_page="",
    max_pages=1,
    delay_seconds=1.0,
    sign_in_first=True,
)
VALID_FIELD: Final[Mapping[str, object]] = MappingProxyType(
    {"name": "a", "selector": "b", "attribute": ""}
)


class TestJobCodecEncode:
    """Checks the plain values a job is turned into."""

    def test_encoded_values_are_plain_json_types(self) -> None:
        """Enums become their values, kinds a sorted list and fields a list of objects."""
        encoded = JobCodec().encode(SELECTOR_JOB)
        assert encoded["version"] == JOB_FORMAT_VERSION
        assert encoded["fetch_mode"] == "browser"
        assert encoded["extract_mode"] == "selectors"
        assert encoded["auto_kinds"] == ["links", "table"]
        assert encoded["fields"] == [
            {"name": "title", "selector": "h3 a", "attribute": "title"},
            {"name": "price", "selector": "p.price_color", "attribute": ""},
            {"name": "Prix (€)", "selector": "p.prix", "attribute": "data-prix"},
        ]
        assert encoded["max_pages"] == 12
        assert encoded["delay_seconds"] == 2.5

    def test_encoded_keys_are_the_declared_keys(self) -> None:
        """Every encoded job carries the keys ``decode`` expects and the optional ones."""
        assert set(JobCodec().encode(AUTO_JOB)) == JOB_KEYS | OPTIONAL_JOB_KEYS

    def test_encoded_job_is_accepted_by_json(self) -> None:
        """``json.dumps`` writes the encoded job without help."""
        text = json.dumps(JobCodec().encode(SELECTOR_JOB), allow_nan=False)
        assert "article.product_pod" in text


class TestJobCodecRoundTrip:
    """Checks that decoding what was encoded gives the same job back."""

    @pytest.mark.parametrize(
        "job", [SELECTOR_JOB, AUTO_JOB, WINDOW_JOB], ids=["selectors", "auto", "window"]
    )
    def test_round_trip_returns_an_equal_job(self, job: ScrapeJob) -> None:
        """Selector-mode, auto-mode and browser-window jobs survive encoding and decoding."""
        codec = JobCodec()
        assert codec.decode(codec.encode(job)) == job

    def test_sign_in_first_survives_a_round_trip(self) -> None:
        """A job that signs in first is written with the tick and read back with it."""
        codec = JobCodec()
        encoded = codec.encode(SIGN_IN_JOB)
        assert encoded[SIGN_IN_KEY] is True
        assert codec.decode(json.loads(json.dumps(encoded))) == SIGN_IN_JOB

    def test_saved_job_without_sign_in_reads_as_not_signing_in(self) -> None:
        """A job saved by an earlier version, without the key, does not sign in first."""
        codec = JobCodec()
        encoded = codec.encode(WINDOW_JOB)
        del encoded[SIGN_IN_KEY]
        decoded = codec.decode(encoded)
        assert decoded.sign_in_first is False
        assert decoded == WINDOW_JOB

    @pytest.mark.parametrize("value", [1, "true", None], ids=["number", "text", "null"])
    def test_sign_in_first_that_is_not_a_boolean_is_refused(self, value: object) -> None:
        """Only ``true`` or ``false`` is read as the tick."""
        encoded = JobCodec().encode(WINDOW_JOB)
        encoded[SIGN_IN_KEY] = value
        with pytest.raises(StorageError, match=SIGN_IN_KEY):
            JobCodec().decode(encoded)

    def test_sign_in_first_without_its_window_is_refused(self) -> None:
        """A saved job that signs in first without Chrome's window breaks the job's rule."""
        encoded = JobCodec().encode(AUTO_JOB)
        encoded[SIGN_IN_KEY] = True
        with pytest.raises(StorageError, match="sign_in_first"):
            JobCodec().decode(encoded)

    def test_browser_window_mode_is_written_as_its_value(self) -> None:
        """``BROWSER_WINDOW`` is stored as ``"browser_window"`` and read back as that member."""
        codec = JobCodec()
        encoded = codec.encode(WINDOW_JOB)
        assert encoded["fetch_mode"] == "browser_window"
        assert codec.decode(encoded).fetch_mode is FetchMode.BROWSER_WINDOW

    @pytest.mark.parametrize(
        "job", [SELECTOR_JOB, AUTO_JOB, WINDOW_JOB], ids=["selectors", "auto", "window"]
    )
    def test_round_trip_through_json_text(self, job: ScrapeJob) -> None:
        """The job survives being written as JSON text and read back."""
        codec = JobCodec()
        text = json.dumps(codec.encode(job), ensure_ascii=False)
        assert codec.decode(json.loads(text)) == job

    def test_whole_number_delay_is_accepted(self) -> None:
        """A delay written as ``2`` instead of ``2.0`` is read as a number of seconds."""
        codec = JobCodec()
        encoded = codec.encode(AUTO_JOB)
        encoded["delay_seconds"] = 2
        assert codec.decode(encoded).delay_seconds == 2.0


class TestJobCodecDecodeRefusals:
    """Checks that ``decode`` refuses every value it cannot trust."""

    def _encoded(self) -> dict[str, object]:
        """Return a fresh, valid encoded selector-mode job."""
        return JobCodec().encode(SELECTOR_JOB)

    @pytest.mark.parametrize("key", sorted(JOB_KEYS))
    def test_missing_key_is_refused(self, key: str) -> None:
        """Every key is required, the format version included."""
        encoded = self._encoded()
        del encoded[key]
        with pytest.raises(StorageError):
            JobCodec().decode(encoded)

    def test_unexpected_key_is_refused(self) -> None:
        """A key this program does not write is not silently ignored."""
        encoded = self._encoded()
        encoded["script"] = "alert(1)"
        with pytest.raises(StorageError, match="unexpected"):
            JobCodec().decode(encoded)

    @pytest.mark.parametrize("version", [0, 2, "1", 1.0, True, None])
    def test_unknown_or_mistyped_version_is_refused(self, version: object) -> None:
        """Only the one known format version is read."""
        encoded = self._encoded()
        encoded["version"] = version
        with pytest.raises(StorageError):
            JobCodec().decode(encoded)

    @pytest.mark.parametrize(
        ("key", "value"),
        [
            ("start_url", 5),
            ("start_url", None),
            ("fetch_mode", "ftp"),
            ("fetch_mode", 1),
            ("extract_mode", "manual"),
            ("extract_mode", "AUTO"),
            ("auto_kinds", "table"),
            ("auto_kinds", ["table", "table"]),
            ("auto_kinds", ["tables"]),
            ("auto_kinds", [1]),
            ("auto_kinds", {"table": True}),
            ("item_selector", None),
            ("next_page", 3),
            ("max_pages", True),
            ("max_pages", 2.0),
            ("max_pages", "5"),
            ("max_pages", None),
            ("delay_seconds", True),
            ("delay_seconds", "2"),
            ("delay_seconds", None),
            ("delay_seconds", float("nan")),
            ("delay_seconds", float("inf")),
            ("delay_seconds", 10**400),
            ("fields", {}),
            ("fields", "title"),
            ("fields", ["title"]),
            ("fields", [{"name": "a", "selector": "b"}]),
            ("fields", [{**VALID_FIELD, "extra": "x"}]),
            ("fields", [{**VALID_FIELD, "name": 1}]),
            ("fields", [{**VALID_FIELD, "attribute": None}]),
            ("fields", [VALID_FIELD] * (MAX_FIELDS + 1)),
        ],
    )
    def test_wrong_value_is_refused(self, key: str, value: object) -> None:
        """A value of the wrong type, an unknown enum value or an oversized list is refused."""
        encoded = self._encoded()
        encoded[key] = value
        with pytest.raises(StorageError):
            JobCodec().decode(encoded)

    @pytest.mark.parametrize(
        ("key", "value"),
        [
            ("max_pages", 0),
            ("max_pages", 51),
            ("delay_seconds", 0.5),
            ("delay_seconds", 61),
            ("fields", [VALID_FIELD, VALID_FIELD]),
            ("fields", [{**VALID_FIELD, "name": "  "}]),
            ("fields", [{**VALID_FIELD, "selector": ""}]),
        ],
    )
    def test_broken_invariant_is_refused_with_its_cause(self, key: str, value: object) -> None:
        """A well-typed value the job itself rejects becomes a chained ``StorageError``."""
        encoded = self._encoded()
        encoded[key] = value
        with pytest.raises(StorageError) as caught:
            JobCodec().decode(encoded)
        assert isinstance(caught.value.__cause__, ValueError)

    def test_empty_object_is_refused(self) -> None:
        """An empty object is not a job."""
        with pytest.raises(StorageError):
            JobCodec().decode({})

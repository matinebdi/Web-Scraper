import math
from collections.abc import Mapping
from enum import Enum
from typing import Final, TypeVar

from scrapelab.core.errors import StorageError
from scrapelab.core.limits import MAX_FIELDS
from scrapelab.core.models import DatasetKind, ExtractMode, FetchMode, FieldSpec, ScrapeJob

JOB_FORMAT_VERSION: Final[int] = 1
VERSION_KEY: Final[str] = "version"
JOB_KEYS: Final[frozenset[str]] = frozenset(
    {
        VERSION_KEY,
        "start_url",
        "fetch_mode",
        "extract_mode",
        "auto_kinds",
        "item_selector",
        "fields",
        "next_page",
        "max_pages",
        "delay_seconds",
    }
)
SIGN_IN_KEY: Final[str] = "sign_in_first"
OPTIONAL_JOB_KEYS: Final[frozenset[str]] = frozenset({SIGN_IN_KEY})
NO_KEYS: Final[frozenset[str]] = frozenset()
FIELD_KEYS: Final[frozenset[str]] = frozenset({"name", "selector", "attribute"})

EnumT = TypeVar("EnumT", bound=Enum)


class JobCodec:
    """Converts a job to and from plain values that ``json`` can write and read.

    The encoded form is a flat object: enums are written as their values, ``auto_kinds`` as a
    sorted list of values, ``fields`` as a list of objects with ``name``, ``selector`` and
    ``attribute``, and ``version`` holds ``JOB_FORMAT_VERSION``. Decoding trusts nothing: every
    key and every type is checked, ``true`` and ``false`` are never read as numbers, and the
    job's own invariants run last. ``sign_in_first`` is always written; a saved job without
    it, from an earlier version, reads as ``False``.
    """

    def encode(self, job: ScrapeJob) -> dict[str, object]:
        """Turn a job into values that ``json.dumps`` can write.

        Args:
            job: The job to convert.

        Returns:
            A new dictionary of strings, numbers, lists and dictionaries, including the
            format version.
        """
        return {
            VERSION_KEY: JOB_FORMAT_VERSION,
            "start_url": job.start_url,
            "fetch_mode": job.fetch_mode.value,
            "extract_mode": job.extract_mode.value,
            "auto_kinds": sorted(kind.value for kind in job.auto_kinds),
            "item_selector": job.item_selector,
            "fields": [
                {"name": field.name, "selector": field.selector, "attribute": field.attribute}
                for field in job.fields
            ],
            "next_page": job.next_page,
            "max_pages": job.max_pages,
            "delay_seconds": job.delay_seconds,
            SIGN_IN_KEY: job.sign_in_first,
        }

    def decode(self, data: Mapping[str, object]) -> ScrapeJob:
        """Rebuild a job from values read from a file.

        Args:
            data: An object as written by ``encode``, usually just parsed from JSON.

        Returns:
            The job the values describe.

        Raises:
            StorageError: If the format version is missing or unknown, a key is missing or
                unexpected, a value has the wrong type or an unknown enum value, or the job
                breaks its own invariants.
        """
        if VERSION_KEY not in data:
            raise StorageError(f"job has no {VERSION_KEY}; it was not written by this program")
        version = self._whole_number(data[VERSION_KEY], VERSION_KEY)
        if version != JOB_FORMAT_VERSION:
            message = f"unknown job format version {version}; expected {JOB_FORMAT_VERSION}"
            raise StorageError(message)
        self._check_keys(data, JOB_KEYS, "job", OPTIONAL_JOB_KEYS)
        try:
            return ScrapeJob(
                start_url=self._text(data["start_url"], "start_url"),
                fetch_mode=self._member(FetchMode, data["fetch_mode"], "fetch_mode"),
                extract_mode=self._member(ExtractMode, data["extract_mode"], "extract_mode"),
                auto_kinds=self._kinds(data["auto_kinds"]),
                item_selector=self._text(data["item_selector"], "item_selector"),
                fields=self._fields(data["fields"]),
                next_page=self._text(data["next_page"], "next_page"),
                max_pages=self._whole_number(data["max_pages"], "max_pages"),
                delay_seconds=self._number(data["delay_seconds"], "delay_seconds"),
                sign_in_first=self._flag(data.get(SIGN_IN_KEY, False), SIGN_IN_KEY),
            )
        except ValueError as error:
            raise StorageError(f"the saved job is not valid: {error}") from error

    def _check_keys(
        self,
        data: Mapping[str, object],
        expected: frozenset[str],
        where: str,
        optional: frozenset[str] = NO_KEYS,
    ) -> None:
        """Require the expected keys and allow only those and the optional ones.

        Raises:
            StorageError: If a key is missing or an unexpected key is present.
        """
        missing = sorted(expected.difference(data.keys()))
        if missing:
            raise StorageError(f"{where} is missing {', '.join(missing)}")
        allowed = expected | optional
        unexpected = sorted(repr(key) for key in data if key not in allowed)
        if unexpected:
            raise StorageError(f"{where} has unexpected keys {', '.join(unexpected)}")

    def _text(self, value: object, where: str) -> str:
        """Return a value that must be a string.

        Raises:
            StorageError: If the value is not a string.
        """
        if not isinstance(value, str):
            raise StorageError(f"{where} must be text, got {type(value).__name__}")
        return value

    def _flag(self, value: object, where: str) -> bool:
        """Return a value that must be ``true`` or ``false``.

        Raises:
            StorageError: If the value is not a boolean.
        """
        if not isinstance(value, bool):
            raise StorageError(f"{where} must be true or false, got {type(value).__name__}")
        return value

    def _whole_number(self, value: object, where: str) -> int:
        """Return a value that must be an integer; ``true`` and ``false`` are refused.

        Raises:
            StorageError: If the value is a boolean or not an integer.
        """
        if isinstance(value, bool) or not isinstance(value, int):
            raise StorageError(f"{where} must be a whole number, got {type(value).__name__}")
        return value

    def _number(self, value: object, where: str) -> float:
        """Return a value that must be a finite number; ``true`` and ``false`` are refused.

        Raises:
            StorageError: If the value is a boolean, not a number, or not finite.
        """
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            raise StorageError(f"{where} must be a number, got {type(value).__name__}")
        try:
            number = float(value)
        except OverflowError as error:
            raise StorageError(f"{where} is too large") from error
        if not math.isfinite(number):
            raise StorageError(f"{where} must be a finite number, got {number}")
        return number

    def _member(self, enum_type: type[EnumT], value: object, where: str) -> EnumT:
        """Return the enum member whose value is the given string.

        Raises:
            StorageError: If the value is not a string or names no member.
        """
        text = self._text(value, where)
        try:
            return enum_type(text)
        except ValueError as error:
            raise StorageError(f"{where} has an unknown value {text!r}") from error

    def _kinds(self, value: object) -> frozenset[DatasetKind]:
        """Return the dataset kinds of a list of their values, each at most once.

        Raises:
            StorageError: If the value is not a list, is too long, repeats a kind, or holds
                an unknown kind.
        """
        if not isinstance(value, (list, tuple)):
            raise StorageError(f"auto_kinds must be a list, got {type(value).__name__}")
        if len(value) > len(DatasetKind):
            raise StorageError(f"auto_kinds lists more than {len(DatasetKind)} kinds")
        kinds = [self._member(DatasetKind, item, "auto_kinds") for item in value]
        if len(set(kinds)) != len(kinds):
            raise StorageError("auto_kinds lists a kind more than once")
        return frozenset(kinds)

    def _fields(self, value: object) -> tuple[FieldSpec, ...]:
        """Return the record fields of a list of field objects.

        Raises:
            StorageError: If the value is not a list, holds more than ``MAX_FIELDS`` entries,
                or an entry is not a valid field object.
            ValueError: If a field breaks its own invariants.
        """
        if not isinstance(value, (list, tuple)):
            raise StorageError(f"fields must be a list, got {type(value).__name__}")
        if len(value) > MAX_FIELDS:
            raise StorageError(f"fields holds more than {MAX_FIELDS} entries")
        return tuple(self._field(item, f"fields[{index}]") for index, item in enumerate(value))

    def _field(self, value: object, where: str) -> FieldSpec:
        """Return one record field of a field object.

        Raises:
            StorageError: If the value is not an object with exactly the field keys, each
                holding text.
            ValueError: If the field breaks its own invariants.
        """
        if not isinstance(value, Mapping):
            raise StorageError(f"{where} must be an object, got {type(value).__name__}")
        self._check_keys(value, FIELD_KEYS, where)
        return FieldSpec(
            name=self._text(value["name"], f"{where}.name"),
            selector=self._text(value["selector"], f"{where}.selector"),
            attribute=self._text(value["attribute"], f"{where}.attribute"),
        )

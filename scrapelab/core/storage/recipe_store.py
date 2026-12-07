import json
import logging
import os
import tempfile
from collections.abc import Mapping
from itertools import islice
from pathlib import Path
from typing import Final

from scrapelab.core.errors import StorageError
from scrapelab.core.limits import MAX_RECIPES
from scrapelab.core.models import RECIPE_NAME_PATTERN, RESERVED_FILE_NAMES, Recipe
from scrapelab.core.storage.job_codec import JobCodec

RECIPE_SUFFIX: Final[str] = ".json"
TEMPORARY_SUFFIX: Final[str] = ".tmp"
RECIPE_KEYS: Final[frozenset[str]] = frozenset({"name", "job"})
MAX_RECIPE_FILE_BYTES: Final[int] = 1_000_000
MAX_FOLDER_ENTRIES: Final[int] = 2_000
JSON_INDENT: Final[int] = 2
LOGGER: Final[logging.Logger] = logging.getLogger(__name__)


class RecipeStore:
    """Saves and loads recipes as JSON files in one folder.

    Each recipe is one UTF-8 file ``<name>.json`` holding ``{"name": ..., "job": ...}``, the
    job in the form ``JobCodec`` writes. Files are replaced atomically, so a crash never leaves
    half a recipe. A name is used as a file name only after it passed the same check as
    ``Recipe.name`` and its resolved path was confirmed to lie directly inside the folder.
    """

    def __init__(self, folder: Path, codec: JobCodec, max_recipes: int = MAX_RECIPES) -> None:
        """Create a store; the folder is created on the first save.

        Args:
            folder: Folder that holds the recipe files and nothing else of importance.
            codec: Converts each job to and from JSON-ready values.
            max_recipes: Most recipes the folder may hold, at least 1.

        Raises:
            ValueError: If ``max_recipes`` is below 1.
        """
        if max_recipes < 1:
            raise ValueError(f"max_recipes must be at least 1, got {max_recipes}")
        self._folder: Final[Path] = folder
        self._codec: Final[JobCodec] = codec
        self._max_recipes: Final[int] = max_recipes

    def save(self, recipe: Recipe) -> Path:
        """Write a recipe, replacing a saved recipe of the same name.

        Args:
            recipe: The recipe to write.

        Returns:
            The file the recipe was written to.

        Raises:
            StorageError: If the folder already holds ``max_recipes`` other recipes, the
                recipe is too large, or the file cannot be written.
        """
        path = self._path_for(recipe.name)
        if not self._exists(path) and len(self._saved_names()) >= self._max_recipes:
            message = f"the recipe folder already holds {self._max_recipes} recipes"
            raise StorageError(f"{message}; delete one before saving another")
        document = {"name": recipe.name, "job": self._codec.encode(recipe.job)}
        try:
            text = json.dumps(document, indent=JSON_INDENT, ensure_ascii=False, allow_nan=False)
            data = (text + "\n").encode("utf-8")
        except ValueError as error:
            raise StorageError(f"recipe {recipe.name!r} cannot be written as JSON") from error
        if len(data) > MAX_RECIPE_FILE_BYTES:
            message = f"recipe {recipe.name!r} is larger than {MAX_RECIPE_FILE_BYTES} bytes"
            raise StorageError(message)
        self._write_atomically(path, data)
        return path

    def load(self, name: str) -> Recipe:
        """Read one saved recipe.

        Args:
            name: Name of the recipe, as listed by ``names``.

        Returns:
            The recipe, with the name as it was saved.

        Raises:
            StorageError: If the name is not file-safe, the file is missing, too large, not
                valid JSON, holds another recipe, or its job does not decode.
        """
        path = self._path_for(name)
        document = self._read_document(path, name)
        missing_or_extra = RECIPE_KEYS.symmetric_difference(document.keys())
        if missing_or_extra:
            raise StorageError(f"recipe {name!r} must hold exactly the keys name and job")
        stored_name = document["name"]
        if not isinstance(stored_name, str) or stored_name.casefold() != name.casefold():
            raise StorageError(f"the file of recipe {name!r} holds another recipe")
        job_data = document["job"]
        if not isinstance(job_data, Mapping):
            raise StorageError(f"recipe {name!r} has no job object")
        job = self._codec.decode(job_data)
        try:
            return Recipe(stored_name, job)
        except ValueError as error:
            raise StorageError(f"recipe {name!r} has an unusable name") from error

    def names(self) -> tuple[str, ...]:
        """List the saved recipes.

        Returns:
            Recipe names sorted without regard to case, at most ``max_recipes`` of them. Files
            that are not ``<name>.json`` with a file-safe name are left out.

        Raises:
            StorageError: If the folder cannot be read or holds more than
                ``MAX_FOLDER_ENTRIES`` entries.
        """
        return tuple(self._saved_names()[: self._max_recipes])

    def delete(self, name: str) -> None:
        """Remove one saved recipe.

        Args:
            name: Name of the recipe, as listed by ``names``.

        Raises:
            StorageError: If the name is not file-safe, no such recipe exists, or its file
                cannot be removed.
        """
        path = self._path_for(name)
        try:
            path.unlink()
        except FileNotFoundError as error:
            raise StorageError(f"there is no recipe named {name!r}") from error
        except OSError as error:
            raise StorageError(f"recipe {name!r} could not be deleted") from error

    def _is_valid_name(self, name: str) -> bool:
        """Tell whether a name passes the same check as ``Recipe.name``."""
        if RECIPE_NAME_PATTERN.fullmatch(name) is None:
            return False
        return name.upper() not in RESERVED_FILE_NAMES

    def _path_for(self, name: str) -> Path:
        """Return the resolved file of a recipe name, proven to lie directly in the folder.

        Raises:
            StorageError: If the name is not file-safe or its file would lie elsewhere.
        """
        if not self._is_valid_name(name):
            raise StorageError(f"not a file-safe recipe name: {name!r}")
        try:
            folder = self._folder.resolve()
            path = (folder / f"{name}{RECIPE_SUFFIX}").resolve()
        except (OSError, RuntimeError) as error:
            raise StorageError(f"the file of recipe {name!r} cannot be located") from error
        if path.parent != folder:
            raise StorageError(f"the file of recipe {name!r} would lie outside {folder}")
        return path

    def _exists(self, path: Path) -> bool:
        """Tell whether a recipe file is already there.

        Raises:
            StorageError: If the file system cannot answer.
        """
        try:
            return path.is_file()
        except OSError as error:
            raise StorageError(f"cannot check {path}") from error

    def _saved_names(self) -> list[str]:
        """Return every saved recipe name, sorted, without the ``max_recipes`` cut.

        Raises:
            StorageError: If the folder cannot be read or holds too many entries.
        """
        try:
            if not self._folder.is_dir():
                return []
            entries = list(islice(self._folder.iterdir(), MAX_FOLDER_ENTRIES + 1))
        except OSError as error:
            raise StorageError(f"the recipe folder {self._folder} cannot be read") from error
        if len(entries) > MAX_FOLDER_ENTRIES:
            message = f"the recipe folder {self._folder} holds more than {MAX_FOLDER_ENTRIES}"
            raise StorageError(f"{message} entries")
        names = [
            entry.stem
            for entry in entries
            if entry.suffix == RECIPE_SUFFIX
            and self._is_valid_name(entry.stem)
            and entry.is_file()
        ]
        return sorted(names, key=lambda name: (name.casefold(), name))

    def _read_document(self, path: Path, name: str) -> Mapping[str, object]:
        """Read and parse a recipe file, at most ``MAX_RECIPE_FILE_BYTES`` of it.

        Raises:
            StorageError: If the file is missing, unreadable, too large, not UTF-8, not valid
                JSON, or not a JSON object.
        """
        try:
            with path.open("rb") as handle:
                raw = handle.read(MAX_RECIPE_FILE_BYTES + 1)
        except FileNotFoundError as error:
            raise StorageError(f"there is no recipe named {name!r}") from error
        except OSError as error:
            raise StorageError(f"recipe {name!r} could not be read") from error
        if len(raw) > MAX_RECIPE_FILE_BYTES:
            raise StorageError(f"recipe {name!r} is larger than {MAX_RECIPE_FILE_BYTES} bytes")
        try:
            document: object = json.loads(raw.decode("utf-8-sig"))
        except (ValueError, RecursionError) as error:
            raise StorageError(f"recipe {name!r} is not valid JSON") from error
        if not isinstance(document, dict):
            raise StorageError(f"recipe {name!r} is not a JSON object")
        return document

    def _write_atomically(self, path: Path, data: bytes) -> None:
        """Write a file in full under a temporary name, then move it over the target.

        Raises:
            StorageError: If the folder cannot be created or the file cannot be written.
        """
        try:
            self._folder.mkdir(parents=True, exist_ok=True)
            descriptor, temporary = tempfile.mkstemp(
                dir=path.parent, prefix=f".{path.stem}.", suffix=TEMPORARY_SUFFIX
            )
        except OSError as error:
            raise StorageError(f"the recipe folder {self._folder} cannot be written") from error
        temporary_path = Path(temporary)
        try:
            with os.fdopen(descriptor, "wb") as handle:
                handle.write(data)
                handle.flush()
                os.fsync(handle.fileno())
            os.replace(temporary_path, path)
        except OSError as error:
            self._discard(temporary_path)
            raise StorageError(f"recipe file {path} could not be written") from error

    def _discard(self, temporary_path: Path) -> None:
        """Remove a temporary file left by a failed write, logging when that fails too."""
        try:
            temporary_path.unlink(missing_ok=True)
        except OSError as error:
            LOGGER.warning("could not remove temporary file %s: %s", temporary_path, error)

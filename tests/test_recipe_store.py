import json
import os
from pathlib import Path
from typing import Final

import pytest
from scrapelab.core.errors import StorageError
from scrapelab.core.models import (
    DatasetKind,
    ExtractMode,
    FetchMode,
    FieldSpec,
    Recipe,
    ScrapeJob,
)
from scrapelab.core.storage.job_codec import JobCodec
from scrapelab.core.storage.recipe_store import MAX_RECIPE_FILE_BYTES, RecipeStore

SELECTOR_JOB: Final[ScrapeJob] = ScrapeJob(
    start_url="https://books.example.com/catalogue/café.html",
    fetch_mode=FetchMode.HTTP,
    extract_mode=ExtractMode.SELECTORS,
    auto_kinds=frozenset(),
    item_selector="article.product_pod",
    fields=(FieldSpec("title", "h3 a", "title"), FieldSpec("prix", "p.prix", "")),
    next_page="li.next a",
    max_pages=5,
    delay_seconds=2.0,
)
AUTO_JOB: Final[ScrapeJob] = ScrapeJob(
    start_url="https://example.com/",
    fetch_mode=FetchMode.BROWSER,
    extract_mode=ExtractMode.AUTO,
    auto_kinds=frozenset({DatasetKind.TABLE, DatasetKind.JSON_LD}),
    item_selector="",
    fields=(),
    next_page="",
    max_pages=1,
    delay_seconds=1.0,
)
HOSTILE_NAMES: Final[tuple[str, ...]] = (
    "",
    ".",
    "..",
    "../outside",
    "..\\outside",
    "a/b",
    "a\\b",
    "/etc/passwd",
    "C:outside",
    "C:\\Windows\\win",
    "\\\\server\\share",
    " leading",
    "trailing.",
    "name.json",
    "CON",
    "nul",
    "Com1",
    "a" * 65,
    "line\nbreak",
)


class TestRecipeStoreSaveAndLoad:
    """Checks that recipes are written to files and read back unchanged."""

    @pytest.mark.parametrize("job", [SELECTOR_JOB, AUTO_JOB], ids=["selectors", "auto"])
    def test_saved_recipe_loads_unchanged(self, tmp_path: Path, job: ScrapeJob) -> None:
        """Both kinds of job survive a save and a load."""
        store = RecipeStore(tmp_path, JobCodec())
        store.save(Recipe("Books", job))
        assert store.load("Books") == Recipe("Books", job)

    def test_save_creates_the_folder_and_one_named_file(self, tmp_path: Path) -> None:
        """The folder appears on the first save and holds ``<name>.json`` and nothing else."""
        folder = tmp_path / "data" / "recipes"
        path = RecipeStore(folder, JobCodec()).save(Recipe("Book list", SELECTOR_JOB))
        assert path == (folder / "Book list.json").resolve()
        assert [entry.name for entry in folder.iterdir()] == ["Book list.json"]

    def test_file_is_readable_utf8_json(self, tmp_path: Path) -> None:
        """The file is indented UTF-8 JSON with non-ASCII text written as itself."""
        path = RecipeStore(tmp_path, JobCodec()).save(Recipe("Livres été", SELECTOR_JOB))
        text = path.read_bytes().decode("utf-8")
        assert "Livres été" in text
        assert "café.html" in text
        assert '\n  "job": {\n' in text
        document = json.loads(text)
        assert document["name"] == "Livres été"
        assert document["job"]["max_pages"] == 5

    def test_save_overwrites_a_recipe_of_the_same_name(self, tmp_path: Path) -> None:
        """Saving under an existing name replaces that recipe."""
        store = RecipeStore(tmp_path, JobCodec())
        store.save(Recipe("Books", SELECTOR_JOB))
        store.save(Recipe("Books", AUTO_JOB))
        assert store.load("Books").job == AUTO_JOB
        assert store.names() == ("Books",)

    def test_no_temporary_file_is_left_behind(self, tmp_path: Path) -> None:
        """An atomic save leaves only the recipe file in the folder."""
        store = RecipeStore(tmp_path, JobCodec())
        store.save(Recipe("Books", SELECTOR_JOB))
        store.save(Recipe("Books", AUTO_JOB))
        assert sorted(entry.name for entry in tmp_path.iterdir()) == ["Books.json"]

    def test_missing_recipe_is_refused(self, tmp_path: Path) -> None:
        """Loading a name that was never saved raises ``StorageError``."""
        with pytest.raises(StorageError, match="no recipe"):
            RecipeStore(tmp_path / "missing", JobCodec()).load("Books")


class TestRecipeStoreNamesAndDelete:
    """Checks listing and removing saved recipes."""

    def test_names_are_sorted_without_regard_to_case(self, tmp_path: Path) -> None:
        """Names come back in alphabetical order."""
        store = RecipeStore(tmp_path, JobCodec())
        for name in ("quotes", "Books", "authors"):
            store.save(Recipe(name, AUTO_JOB))
        assert store.names() == ("authors", "Books", "quotes")

    def test_names_of_a_missing_folder_are_empty(self, tmp_path: Path) -> None:
        """No folder yet means no recipes."""
        assert RecipeStore(tmp_path / "not-yet", JobCodec()).names() == ()

    def test_names_skip_files_that_are_not_recipes(self, tmp_path: Path) -> None:
        """Other files, temporary files and unsafe names are not listed."""
        store = RecipeStore(tmp_path, JobCodec())
        store.save(Recipe("Books", AUTO_JOB))
        (tmp_path / "notes.txt").write_text("hello", encoding="utf-8")
        (tmp_path / ".Books.abc.tmp").write_text("{}", encoding="utf-8")
        (tmp_path / "bad name!.json").write_text("{}", encoding="utf-8")
        (tmp_path / "CON.json.json").write_text("{}", encoding="utf-8")
        (tmp_path / "folder.json").mkdir()
        assert store.names() == ("Books",)

    def test_delete_removes_one_recipe(self, tmp_path: Path) -> None:
        """A deleted recipe is no longer listed or loadable; others stay."""
        store = RecipeStore(tmp_path, JobCodec())
        store.save(Recipe("Books", AUTO_JOB))
        store.save(Recipe("Quotes", AUTO_JOB))
        store.delete("Books")
        assert store.names() == ("Quotes",)
        with pytest.raises(StorageError):
            store.load("Books")

    def test_deleting_a_missing_recipe_is_refused(self, tmp_path: Path) -> None:
        """Deleting a name that does not exist raises ``StorageError``."""
        with pytest.raises(StorageError, match="no recipe"):
            RecipeStore(tmp_path, JobCodec()).delete("Books")


class TestRecipeStoreHostileNames:
    """Checks that no name can reach a file outside the recipe folder."""

    @pytest.mark.parametrize("name", HOSTILE_NAMES)
    def test_load_refuses_hostile_name(self, tmp_path: Path, name: str) -> None:
        """Traversal, separators, drive letters and device names are refused on load."""
        (tmp_path / "outside.json").write_text("{}", encoding="utf-8")
        store = RecipeStore(tmp_path / "recipes", JobCodec())
        with pytest.raises(StorageError, match="file-safe"):
            store.load(name)

    @pytest.mark.parametrize("name", HOSTILE_NAMES)
    def test_delete_refuses_hostile_name(self, tmp_path: Path, name: str) -> None:
        """The same names are refused on delete, and nothing outside is removed."""
        outside = tmp_path / "outside.json"
        outside.write_text("{}", encoding="utf-8")
        store = RecipeStore(tmp_path / "recipes", JobCodec())
        with pytest.raises(StorageError, match="file-safe"):
            store.delete(name)
        assert outside.exists()

    def test_link_pointing_outside_the_folder_is_refused(self, tmp_path: Path) -> None:
        """A recipe file that is a link to another folder is not followed."""
        outside = tmp_path / "outside.json"
        RecipeStore(tmp_path, JobCodec()).save(Recipe("outside", AUTO_JOB))
        folder = tmp_path / "recipes"
        folder.mkdir()
        try:
            os.symlink(outside, folder / "Books.json")
        except OSError as error:
            pytest.skip(f"this system cannot create symbolic links: {error}")
        with pytest.raises(StorageError, match="outside"):
            RecipeStore(folder, JobCodec()).load("Books")


class TestRecipeStoreDamagedFiles:
    """Checks that a damaged recipe file is reported, never half-read."""

    @pytest.mark.parametrize(
        "content",
        [
            b"",
            b"{not json",
            b"\xff\xfe\x00garbage",
            b"[]",
            b'"Books"',
            b'{"name": "Books"}',
            b'{"name": "Books", "job": {}, "extra": 1}',
            b'{"name": "Books", "job": []}',
            b'{"name": 5, "job": {}}',
            b'{"name": "Books", "job": {"version": 1}}',
            b"[" * 100_000 + b"]" * 100_000,
        ],
        ids=[
            "empty",
            "not-json",
            "not-utf8",
            "list",
            "string",
            "no-job",
            "extra-key",
            "job-not-object",
            "name-not-text",
            "job-incomplete",
            "deeply-nested",
        ],
    )
    def test_damaged_file_is_refused(self, tmp_path: Path, content: bytes) -> None:
        """Invalid JSON, the wrong shape or a job that does not decode raises ``StorageError``."""
        (tmp_path / "Books.json").write_bytes(content)
        with pytest.raises(StorageError):
            RecipeStore(tmp_path, JobCodec()).load("Books")

    def test_file_holding_another_recipe_is_refused(self, tmp_path: Path) -> None:
        """A file copied under another name does not pass for that recipe."""
        store = RecipeStore(tmp_path, JobCodec())
        path = store.save(Recipe("Books", AUTO_JOB))
        (tmp_path / "Quotes.json").write_bytes(path.read_bytes())
        with pytest.raises(StorageError, match="another recipe"):
            store.load("Quotes")

    def test_oversized_file_is_refused(self, tmp_path: Path) -> None:
        """A file larger than ``MAX_RECIPE_FILE_BYTES`` is not parsed."""
        (tmp_path / "Books.json").write_bytes(b" " * (MAX_RECIPE_FILE_BYTES + 1))
        with pytest.raises(StorageError, match="larger"):
            RecipeStore(tmp_path, JobCodec()).load("Books")


class TestRecipeStoreLimit:
    """Checks the limit on how many recipes the folder may hold."""

    def test_new_recipe_past_the_limit_is_refused(self, tmp_path: Path) -> None:
        """Once the folder holds ``max_recipes`` recipes, a new name is refused."""
        store = RecipeStore(tmp_path, JobCodec(), max_recipes=2)
        store.save(Recipe("one", AUTO_JOB))
        store.save(Recipe("two", AUTO_JOB))
        with pytest.raises(StorageError, match="already holds 2"):
            store.save(Recipe("three", AUTO_JOB))
        assert store.names() == ("one", "two")

    def test_overwrite_at_the_limit_is_allowed(self, tmp_path: Path) -> None:
        """Replacing a saved recipe does not count as another recipe."""
        store = RecipeStore(tmp_path, JobCodec(), max_recipes=2)
        store.save(Recipe("one", AUTO_JOB))
        store.save(Recipe("two", AUTO_JOB))
        store.save(Recipe("two", SELECTOR_JOB))
        assert store.load("two").job == SELECTOR_JOB

    def test_delete_makes_room_again(self, tmp_path: Path) -> None:
        """After a delete, a new recipe fits again."""
        store = RecipeStore(tmp_path, JobCodec(), max_recipes=1)
        store.save(Recipe("one", AUTO_JOB))
        store.delete("one")
        store.save(Recipe("two", AUTO_JOB))
        assert store.names() == ("two",)

    def test_names_are_cut_at_the_limit(self, tmp_path: Path) -> None:
        """Recipes copied into the folder by hand are listed only up to the limit."""
        writer = RecipeStore(tmp_path, JobCodec())
        for name in ("c", "a", "b"):
            writer.save(Recipe(name, AUTO_JOB))
        assert RecipeStore(tmp_path, JobCodec(), max_recipes=2).names() == ("a", "b")

    @pytest.mark.parametrize("max_recipes", [0, -1])
    def test_limit_below_one_is_rejected(self, tmp_path: Path, max_recipes: int) -> None:
        """A store must be able to hold at least one recipe."""
        with pytest.raises(ValueError, match="max_recipes"):
            RecipeStore(tmp_path, JobCodec(), max_recipes=max_recipes)

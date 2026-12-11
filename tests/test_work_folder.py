from pathlib import Path
from typing import Final

import pytest

from scrapelab.ui.app.work_folder import WORK_FOLDER_VARIABLE, WorkFolder

NO_ENVIRONMENT: Final[dict[str, str]] = {}


class TestWorkFolder:
    """Checks how the work folder is chosen, where its parts are, and how it is made."""

    def test_command_line_comes_first(self, tmp_path: Path) -> None:
        """``--work-dir`` wins over the environment variable and the default."""
        environment = {WORK_FOLDER_VARIABLE: str(tmp_path / "environment")}
        chosen = WorkFolder.choose(str(tmp_path / "argument"), environment, tmp_path / "default")
        assert chosen.root == (tmp_path / "argument").resolve()

    def test_environment_comes_before_the_default(self, tmp_path: Path) -> None:
        """Without ``--work-dir``, the environment variable names the folder."""
        environment = {WORK_FOLDER_VARIABLE: str(tmp_path / "environment")}
        chosen = WorkFolder.choose(None, environment, tmp_path / "default")
        assert chosen.root == (tmp_path / "environment").resolve()

    @pytest.mark.parametrize("argument", [None, "", "   "])
    def test_default_when_nothing_names_one(self, tmp_path: Path, argument: str | None) -> None:
        """A missing or blank argument and a blank variable leave the default."""
        environment = {WORK_FOLDER_VARIABLE: "  "}
        chosen = WorkFolder.choose(argument, environment, tmp_path / "default")
        assert chosen.root == (tmp_path / "default").resolve()

    def test_parts_are_inside_the_folder(self, tmp_path: Path) -> None:
        """Recipes, history, exports and downloads all live in the work folder."""
        folder = WorkFolder(tmp_path)
        assert folder.recipes == tmp_path / "recipes"
        assert folder.history_file == tmp_path / "history.json"
        assert folder.exports == tmp_path / "exports"
        assert folder.downloads == tmp_path / "downloads"

    def test_relative_path_is_refused(self) -> None:
        """A relative root would depend on where the program started."""
        with pytest.raises(ValueError, match="absolute"):
            WorkFolder(Path("relative"))

    def test_create_makes_the_folder_and_its_parents(self, tmp_path: Path) -> None:
        """``create`` makes a missing folder, and changes nothing the second time."""
        folder = WorkFolder.choose(str(tmp_path / "a" / "b"), NO_ENVIRONMENT, tmp_path)
        folder.create()
        folder.create()
        assert folder.root.is_dir()

    def test_a_file_is_refused(self, tmp_path: Path) -> None:
        """An existing file cannot be the work folder; the sentence says so."""
        blocker = tmp_path / "work.txt"
        blocker.write_text("not a folder", encoding="utf-8")
        with pytest.raises(ValueError, match="is a file"):
            WorkFolder.choose(str(blocker), NO_ENVIRONMENT, tmp_path).create()

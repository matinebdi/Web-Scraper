from datetime import datetime
from pathlib import Path
from typing import Final

import pytest
from PySide6.QtWidgets import QApplication, QWidget
from pytestqt.qtbot import QtBot

from scrapelab.core.models import ExportFormat
from scrapelab.core.storage.history_store import HistoryStore
from scrapelab.core.storage.job_codec import JobCodec
from scrapelab.core.storage.recipe_store import RecipeStore
from scrapelab.ui.dialogs.user_dialogs import UserDialogs

FIXED_TIME: Final[datetime] = datetime(2026, 12, 7, 14, 2, 11)


class TestUserDialogs:
    """Checks what can be checked of the question asker without a person answering."""

    def test_construction_opens_nothing(self, qtbot: QtBot, tmp_path: Path) -> None:
        """Creating the asker shows no dialog and creates no folder or file."""
        parent = QWidget()
        qtbot.addWidget(parent)
        UserDialogs(
            parent,
            RecipeStore(tmp_path / "recipes", JobCodec()),
            HistoryStore(tmp_path / "history.json"),
        )
        assert QApplication.activeModalWidget() is None
        assert list(tmp_path.iterdir()) == []

    @pytest.mark.parametrize("export_format", list(ExportFormat))
    def test_suggested_file_name_has_time_and_extension(self, export_format: ExportFormat) -> None:
        """The suggested name carries the time and the format's own extension."""
        name = UserDialogs._suggested_file_name(export_format, FIXED_TIME)
        assert name == f"scrape-20261207-140211.{export_format.value}"
        assert Path(name).name == name

    @pytest.mark.parametrize("export_format", list(ExportFormat))
    def test_file_filter_shows_only_the_format(self, export_format: ExportFormat) -> None:
        """The dialog's filter matches exactly the format's extension."""
        file_filter = UserDialogs._file_filter(export_format)
        assert file_filter.endswith(f"(*.{export_format.value})")
        assert file_filter.count("*.") == 1

    def test_missing_extension_is_added(self, tmp_path: Path) -> None:
        """A name typed without the extension gets it; a different one is kept and added to."""
        plain = UserDialogs._with_extension(tmp_path / "books", ExportFormat.XLSX)
        dotted = UserDialogs._with_extension(tmp_path / "books.v2", ExportFormat.CSV)
        assert plain == tmp_path / "books.xlsx"
        assert dotted == tmp_path / "books.v2.csv"

    def test_present_extension_is_kept(self, tmp_path: Path) -> None:
        """A name that already ends with the extension, in any case, is left alone."""
        lower = UserDialogs._with_extension(tmp_path / "books.json", ExportFormat.JSON)
        upper = UserDialogs._with_extension(tmp_path / "BOOKS.SQLITE", ExportFormat.SQLITE)
        assert lower == tmp_path / "books.json"
        assert upper == tmp_path / "BOOKS.SQLITE"

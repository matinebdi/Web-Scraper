from collections.abc import Mapping
from datetime import datetime
from pathlib import Path
from types import MappingProxyType
from typing import Final

from PySide6.QtCore import QUrl
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import (
    QDialog,
    QFileDialog,
    QHBoxLayout,
    QInputDialog,
    QLabel,
    QLineEdit,
    QListWidget,
    QMessageBox,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from scrapelab.core.models import ExportFormat, Recipe
from scrapelab.core.storage.history_store import HistoryStore
from scrapelab.core.storage.recipe_store import RecipeStore
from scrapelab.ui.dialogs.history_dialog import HistoryDialog
from scrapelab.ui.dialogs.recipe_dialog import RecipeDialog

EXPORT_TITLE: Final[str] = "Export results as {kind}"
FILE_FILTERS: Final[Mapping[ExportFormat, str]] = MappingProxyType(
    {
        ExportFormat.CSV: "CSV files (*.csv)",
        ExportFormat.JSON: "JSON files (*.json)",
        ExportFormat.XLSX: "Excel workbooks (*.xlsx)",
        ExportFormat.SQLITE: "SQLite databases (*.sqlite)",
    }
)
FORMAT_NAMES: Final[Mapping[ExportFormat, str]] = MappingProxyType(
    {
        ExportFormat.CSV: "CSV",
        ExportFormat.JSON: "JSON",
        ExportFormat.XLSX: "Excel",
        ExportFormat.SQLITE: "SQLite",
    }
)
FILE_NAME_STEM: Final[str] = "scrape"
FILE_NAME_TIME_FORMAT: Final[str] = "%Y%m%d-%H%M%S"
FOLDER_FAILED_TITLE: Final[str] = "Export folder unavailable"
FOLDER_FAILED_TEXT: Final[str] = "The export folder {folder} could not be created: {error}."
RECIPE_NAME_TITLE: Final[str] = "Save recipe"
RECIPE_NAME_LABEL: Final[str] = (
    "Name of the recipe (letters, digits, spaces, hyphens or underscores, at most 64):"
)
DOWNLOAD_COLUMN_TITLE: Final[str] = "Save files"
DOWNLOAD_COLUMN_LABEL: Final[str] = (
    "This table has several columns of addresses. Which column's files should be saved?"
)
DOWNLOAD_COLUMN_ACCEPT: Final[str] = "Save files"
DOWNLOAD_COLUMN_CANCEL: Final[str] = "Cancel"
COLUMN_DIALOG_WIDTH: Final[int] = 420
COLUMN_LIST_VISIBLE_ROWS: Final[int] = 6
# A row is the theme's 28 px item with the list's 4 px spacing above and below it; the
# frame is the theme's 4 px padding on both sides, the border and one more spacing.
COLUMN_LIST_ROW_HEIGHT: Final[int] = 36
COLUMN_LIST_FRAME: Final[int] = 18
COLUMN_LIST_SPACING: Final[int] = 4
DIALOG_MARGIN: Final[int] = 16
DIALOG_SPACING: Final[int] = 10
BUTTON_SPACING: Final[int] = 8
FOLDER_NOT_OPENED_TITLE: Final[str] = "Folder not opened"
FOLDER_NOT_CREATED_TEXT: Final[str] = "The folder {folder} could not be created: {error}."
FOLDER_NOT_OPENED_TEXT: Final[str] = (
    "The folder {folder} could not be opened in the file manager. Open it yourself there."
)


class UserDialogs:
    """Asks the user the questions the controller needs answered.

    This is the only class of the application that opens a modal dialog: a file dialog
    for where to save an export, an input dialog for a recipe name, a list of columns to
    save the files of, the recipe and history dialogs, and a message box. It also opens a
    folder in the system's file manager (``open_folder``). The controller
    asks through it and never opens a dialog itself, so a test can hand the controller a
    subclass that answers at once.
    Every dialog belongs to the parent window and is deleted once it is closed.
    """

    def __init__(self, parent: QWidget, recipes: RecipeStore, history: HistoryStore) -> None:
        """Create the asker for one window.

        Args:
            parent: The window every dialog is centred on and modal to.
            recipes: The store the recipe dialog lists, loads and deletes with.
            history: The store the history dialog reads and clears.
        """
        self._parent: Final[QWidget] = parent
        self._recipes: Final[RecipeStore] = recipes
        self._history: Final[HistoryStore] = history

    def ask_export_path(self, export_format: ExportFormat, folder: Path) -> Path | None:
        """Ask where to save an export, starting in the export folder.

        The folder is created first when it does not exist yet. The dialog suggests a
        file name with the time and the format's extension and shows only files of that
        format; the extension is added when the name the user typed does not end with it.

        Args:
            export_format: The format the file will be written in.
            folder: The folder the dialog opens in, normally the export folder.

        Returns:
            The file the user chose, or ``None`` when the dialog was cancelled or the
            folder could not be created (the user has then been told why).
        """
        try:
            folder.mkdir(parents=True, exist_ok=True)
        except OSError as error:
            self.show_message(
                FOLDER_FAILED_TITLE, FOLDER_FAILED_TEXT.format(folder=folder, error=error)
            )
            return None
        suggested = folder / self._suggested_file_name(export_format, datetime.now())
        chosen, _ = QFileDialog.getSaveFileName(
            self._parent,
            EXPORT_TITLE.format(kind=FORMAT_NAMES[export_format]),
            str(suggested),
            self._file_filter(export_format),
        )
        if not chosen:
            return None
        return self._with_extension(Path(chosen), export_format)

    def choose_download_column(self, columns: tuple[str, ...]) -> str | None:
        """Ask which column's files to save when a dataset has several address columns.

        A small modal dialog titled "Save files" lists the columns, the first one
        selected; "Save files", Enter or a double-click on a column accepts it.

        Args:
            columns: The dataset's columns of addresses, in the dataset's order; at least
                one.

        Returns:
            The column the user chose, or ``None`` when the dialog was cancelled.

        Raises:
            ValueError: If no column is given.
        """
        dialog, choices = self._column_dialog(columns)
        accepted = dialog.exec() == QDialog.DialogCode.Accepted
        item = choices.currentItem()
        chosen = item.text() if item is not None else ""
        dialog.deleteLater()
        if not accepted or chosen not in columns:
            return None
        return chosen

    def ask_recipe_name(self, suggestion: str) -> str | None:
        """Ask for the name a recipe is saved under.

        Args:
            suggestion: The name already filled in, such as the open recipe's name.

        Returns:
            The name as typed, without surrounding whitespace (it may be empty or not
            file-safe; ``Recipe`` decides), or ``None`` when the dialog was cancelled.
        """
        text, accepted = QInputDialog.getText(
            self._parent,
            RECIPE_NAME_TITLE,
            RECIPE_NAME_LABEL,
            QLineEdit.EchoMode.Normal,
            suggestion,
        )
        if not accepted:
            return None
        return text.strip()

    def choose_recipe(self) -> Recipe | None:
        """Show the recipe dialog and give back the recipe the user opened.

        Returns:
            The loaded recipe, or ``None`` when the dialog was cancelled.
        """
        dialog = RecipeDialog(self._recipes, self._parent)
        dialog.exec()
        chosen = dialog.chosen()
        dialog.deleteLater()
        return chosen

    def show_history(self) -> None:
        """Show the history dialog until the user closes it."""
        dialog = HistoryDialog(self._history, self._parent)
        dialog.exec()
        dialog.deleteLater()

    def open_folder(self, folder: Path) -> None:
        """Open a folder in the system's file manager, such as Explorer.

        The folder is created first when it does not exist yet. When it cannot be created
        or the file manager does not open, the user is told in a message box.

        Args:
            folder: The folder to show.
        """
        try:
            folder.mkdir(parents=True, exist_ok=True)
        except OSError as error:
            text = FOLDER_NOT_CREATED_TEXT.format(folder=folder, error=error)
            self.show_message(FOLDER_NOT_OPENED_TITLE, text)
            return
        if not QDesktopServices.openUrl(QUrl.fromLocalFile(str(folder))):
            self.show_message(FOLDER_NOT_OPENED_TITLE, FOLDER_NOT_OPENED_TEXT.format(folder=folder))

    def show_message(self, title: str, text: str) -> None:
        """Tell the user something went wrong, in plain words, until they press OK.

        Args:
            title: The message box's title, a few words.
            text: One or two sentences saying what happened and what to do.
        """
        box = QMessageBox(
            QMessageBox.Icon.Warning,
            title,
            text,
            QMessageBox.StandardButton.Ok,
            self._parent,
        )
        box.exec()
        box.deleteLater()

    def _column_dialog(self, columns: tuple[str, ...]) -> tuple[QDialog, QListWidget]:
        """Build, without showing it, the list dialog ``choose_download_column`` shows.

        Its object names are ``downloadColumnDialog``, ``downloadColumnList``,
        ``downloadColumnCancel`` and ``downloadColumnAccept``.

        Returns:
            The dialog, and the list whose current item is the chosen column.

        Raises:
            ValueError: If no column is given.
        """
        if not columns:
            raise ValueError("there is no column of addresses to choose from")
        dialog = QDialog(self._parent)
        dialog.setObjectName("downloadColumnDialog")
        dialog.setWindowTitle(DOWNLOAD_COLUMN_TITLE)
        dialog.setModal(True)
        dialog.setFixedWidth(COLUMN_DIALOG_WIDTH)
        question = QLabel(DOWNLOAD_COLUMN_LABEL, dialog)
        question.setWordWrap(True)
        choices = QListWidget(dialog)
        choices.setObjectName("downloadColumnList")
        choices.setSpacing(COLUMN_LIST_SPACING)
        choices.addItems(list(columns))
        choices.setCurrentRow(0)
        rows = min(len(columns), COLUMN_LIST_VISIBLE_ROWS)
        choices.setFixedHeight(rows * COLUMN_LIST_ROW_HEIGHT + COLUMN_LIST_FRAME)
        choices.itemDoubleClicked.connect(dialog.accept)
        layout = QVBoxLayout(dialog)
        layout.setContentsMargins(DIALOG_MARGIN, DIALOG_MARGIN, DIALOG_MARGIN, DIALOG_MARGIN)
        layout.setSpacing(DIALOG_SPACING)
        layout.addWidget(question)
        layout.addWidget(choices)
        layout.addLayout(self._column_buttons(dialog))
        return dialog, choices

    @staticmethod
    def _column_buttons(dialog: QDialog) -> QHBoxLayout:
        """Build the Cancel and "Save files" buttons of the column dialog, on the right."""
        cancel = QPushButton(DOWNLOAD_COLUMN_CANCEL, dialog)
        cancel.setObjectName("downloadColumnCancel")
        cancel.setAutoDefault(False)
        cancel.clicked.connect(dialog.reject)
        accept = QPushButton(DOWNLOAD_COLUMN_ACCEPT, dialog)
        accept.setObjectName("downloadColumnAccept")
        accept.setProperty("role", "primary")
        accept.setDefault(True)
        accept.clicked.connect(dialog.accept)
        buttons = QHBoxLayout()
        buttons.setSpacing(BUTTON_SPACING)
        buttons.addStretch(1)
        buttons.addWidget(cancel)
        buttons.addWidget(accept)
        return buttons

    @staticmethod
    def _suggested_file_name(export_format: ExportFormat, now: datetime) -> str:
        """File name offered in the save dialog, such as ``scrape-20261207-140211.csv``."""
        return f"{FILE_NAME_STEM}-{now.strftime(FILE_NAME_TIME_FORMAT)}.{export_format.value}"

    @staticmethod
    def _file_filter(export_format: ExportFormat) -> str:
        """File dialog filter that shows only files of the format, such as ``CSV files (*.csv)``."""
        return FILE_FILTERS[export_format]

    @staticmethod
    def _with_extension(path: Path, export_format: ExportFormat) -> Path:
        """The path, with the format's extension added unless it already ends with it."""
        extension = f".{export_format.value}"
        if path.suffix.lower() == extension:
            return path
        return path.with_name(f"{path.name}{extension}")

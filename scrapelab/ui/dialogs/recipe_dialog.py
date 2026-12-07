from typing import Final

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QAbstractItemView,
    QDialog,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from scrapelab.core.errors import StorageError
from scrapelab.core.models import Recipe
from scrapelab.core.storage.recipe_store import RecipeStore

TITLE: Final[str] = "Open recipe"
SECTION_TEXT: Final[str] = "SAVED RECIPES"
FILTER_PLACEHOLDER: Final[str] = "Filter by name"
OPEN_TEXT: Final[str] = "Open"
DELETE_TEXT: Final[str] = "Delete"
CONFIRM_DELETE_TEXT: Final[str] = "Confirm delete"
CANCEL_TEXT: Final[str] = "Cancel"
EMPTY_TEXT: Final[str] = (
    "No saved recipes yet. Set up a scrape, then press Save recipe to keep its settings here."
)
NO_MATCH_TEXT: Final[str] = "No saved recipe matches “{needle}”."
LIST_FAILED_TEXT: Final[str] = "The saved recipes could not be listed: {error}."
OPEN_FAILED_TEXT: Final[str] = (
    "“{name}” could not be opened: {error}. The file may be damaged; you can delete it."
)
DELETE_FAILED_TEXT: Final[str] = "“{name}” could not be deleted: {error}."
CONFIRM_TEXT: Final[str] = "Press Confirm delete to remove “{name}” for good."
DELETED_TEXT: Final[str] = "“{name}” was deleted."
TONE_BAD: Final[str] = "bad"
TONE_WARN: Final[str] = "warn"
TONE_OK: Final[str] = "ok"
DIALOG_WIDTH: Final[int] = 440
DIALOG_HEIGHT: Final[int] = 420
MARGIN: Final[int] = 16
SPACING: Final[int] = 10
BUTTON_SPACING: Final[int] = 8
LIST_ITEM_SPACING: Final[int] = 4


class RecipeDialog(QDialog):
    """Lets the user pick a saved recipe to open or delete.

    The dialog is modal. It lists the names the store holds, with a filter field above
    the list. Open (or a double-click, or Enter on a name) loads the selected recipe and
    accepts the dialog; ``chosen`` then gives it. Delete asks for confirmation inside the
    dialog: the button turns into "Confirm delete" for that name, and a second press
    removes the recipe. Every ``StorageError`` is shown as a red message inside the
    dialog; nothing escapes as an exception.

    Child object names: ``recipeFilter``, ``recipeList``, ``recipeEmpty``,
    ``recipeMessage`` (role ``pill`` with a ``tone``), ``openButton``, ``deleteButton``
    and ``cancelButton``.
    """

    def __init__(self, store: RecipeStore, parent: QWidget | None = None) -> None:
        """Build the dialog and list the saved recipes.

        Args:
            store: The store the names are listed from and recipes are loaded and
                deleted with.
            parent: The window the dialog belongs to, or ``None``.
        """
        super().__init__(parent)
        self.setObjectName("recipeDialog")
        self.setWindowTitle(TITLE)
        self.setModal(True)
        self.resize(DIALOG_WIDTH, DIALOG_HEIGHT)
        self._store: Final[RecipeStore] = store
        self._chosen: Recipe | None = None
        self._pending_delete: str = ""
        self._filter: Final[QLineEdit] = QLineEdit(self)
        self._list: Final[QListWidget] = QListWidget(self)
        self._empty: Final[QLabel] = QLabel(self)
        self._message: Final[QLabel] = QLabel(self)
        self._open_button: Final[QPushButton] = QPushButton(OPEN_TEXT, self)
        self._delete_button: Final[QPushButton] = QPushButton(DELETE_TEXT, self)
        self._cancel_button: Final[QPushButton] = QPushButton(CANCEL_TEXT, self)
        self._build()
        self._filter.textChanged.connect(self._apply_filter)
        self._list.itemSelectionChanged.connect(self._selection_changed)
        self._list.itemActivated.connect(self._open_item)
        self._open_button.clicked.connect(self._open_selected)
        self._delete_button.clicked.connect(self._delete_selected)
        self._cancel_button.clicked.connect(self.reject)
        self._reload()

    def chosen(self) -> Recipe | None:
        """Give the recipe the user opened.

        Returns:
            The loaded recipe once the dialog was accepted with Open; ``None`` when it was
            cancelled or nothing was opened.
        """
        if self.result() != QDialog.DialogCode.Accepted:
            return None
        return self._chosen

    def _build(self) -> None:
        """Lay out the heading, filter, list, message and buttons."""
        section = QLabel(SECTION_TEXT, self)
        section.setProperty("role", "section")
        self._filter.setObjectName("recipeFilter")
        self._filter.setPlaceholderText(FILTER_PLACEHOLDER)
        self._filter.setClearButtonEnabled(True)
        self._list.setObjectName("recipeList")
        self._list.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self._list.setSpacing(LIST_ITEM_SPACING)
        self._empty.setObjectName("recipeEmpty")
        self._empty.setProperty("role", "hint")
        self._empty.setWordWrap(True)
        self._empty.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._message.setObjectName("recipeMessage")
        self._message.setProperty("role", "pill")
        self._message.setWordWrap(True)
        self._open_button.setObjectName("openButton")
        self._open_button.setProperty("role", "primary")
        self._open_button.setDefault(True)
        self._delete_button.setObjectName("deleteButton")
        self._delete_button.setAutoDefault(False)
        self._cancel_button.setObjectName("cancelButton")
        self._cancel_button.setAutoDefault(False)
        buttons = QHBoxLayout()
        buttons.setSpacing(BUTTON_SPACING)
        buttons.addWidget(self._delete_button)
        buttons.addStretch(1)
        buttons.addWidget(self._cancel_button)
        buttons.addWidget(self._open_button)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(MARGIN, MARGIN, MARGIN, MARGIN)
        layout.setSpacing(SPACING)
        layout.addWidget(section)
        layout.addWidget(self._filter)
        layout.addWidget(self._list, 1)
        layout.addWidget(self._empty, 1)
        layout.addWidget(self._message)
        layout.addLayout(buttons)

    def _reload(self) -> None:
        """List the saved names again, showing a message when the folder cannot be read."""
        self._list.clear()
        self._hide_message()
        try:
            names = self._store.names()
        except StorageError as error:
            names = ()
            self._show_message(LIST_FAILED_TEXT.format(error=error), TONE_BAD)
        for name in names:
            self._list.addItem(name)
        self._apply_filter(self._filter.text())

    def _apply_filter(self, text: str) -> None:
        """Hide the names that do not contain the filter text, ignoring case."""
        needle = text.strip().casefold()
        visible = 0
        for row in range(self._list.count()):
            item = self._list.item(row)
            hidden = needle not in item.text().casefold()
            item.setHidden(hidden)
            if hidden and item.isSelected():
                item.setSelected(False)
            visible += 0 if hidden else 1
        has_names = self._list.count() > 0
        self._filter.setVisible(has_names)
        self._list.setVisible(visible > 0)
        self._empty.setVisible(visible == 0 and self._message.isHidden())
        self._empty.setText(NO_MATCH_TEXT.format(needle=text.strip()) if has_names else EMPTY_TEXT)
        self._update_buttons()

    def _selected_name(self) -> str:
        """Name of the selected, visible recipe; empty when there is none."""
        items = self._list.selectedItems()
        if not items or items[0].isHidden():
            return ""
        return items[0].text()

    def _selection_changed(self) -> None:
        """Forget a pending delete and its prompt when another name is selected."""
        if self._pending_delete and self._pending_delete != self._selected_name():
            self._reset_delete()
            self._hide_message()
        self._update_buttons()

    def _open_item(self, item: QListWidgetItem) -> None:
        """Open the recipe the user double-clicked or pressed Enter on."""
        self._list.setCurrentItem(item)
        self._open_selected()

    def _open_selected(self) -> None:
        """Load the selected recipe and accept the dialog, or show why it failed."""
        name = self._selected_name()
        if not name:
            return
        try:
            recipe = self._store.load(name)
        except StorageError as error:
            self._show_message(OPEN_FAILED_TEXT.format(name=name, error=error), TONE_BAD)
            return
        self._chosen = recipe
        self.accept()

    def _delete_selected(self) -> None:
        """Ask for confirmation on the first press; delete the recipe on the second."""
        name = self._selected_name()
        if not name:
            return
        if self._pending_delete != name:
            self._pending_delete = name
            self._delete_button.setText(CONFIRM_DELETE_TEXT)
            self._show_message(CONFIRM_TEXT.format(name=name), TONE_WARN)
            return
        self._reset_delete()
        try:
            self._store.delete(name)
        except StorageError as error:
            self._show_message(DELETE_FAILED_TEXT.format(name=name, error=error), TONE_BAD)
            return
        self._reload()
        if self._message.isHidden():
            self._show_message(DELETED_TEXT.format(name=name), TONE_OK)

    def _reset_delete(self) -> None:
        """Turn Confirm delete back into Delete."""
        self._pending_delete = ""
        self._delete_button.setText(DELETE_TEXT)

    def _update_buttons(self) -> None:
        """Enable Open and Delete only while a recipe is selected."""
        selected = bool(self._selected_name())
        self._open_button.setEnabled(selected)
        self._delete_button.setEnabled(selected)

    def _show_message(self, text: str, tone: str) -> None:
        """Show a message in the given tone below the list."""
        self._message.setText(text)
        self._message.setProperty("tone", tone)
        self._message.style().unpolish(self._message)
        self._message.style().polish(self._message)
        self._message.setVisible(True)
        if tone == TONE_BAD and self._list.count() == 0:
            self._empty.setVisible(False)

    def _hide_message(self) -> None:
        """Hide the message below the list."""
        self._message.clear()
        self._message.setVisible(False)

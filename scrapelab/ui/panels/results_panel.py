from typing import Final

from PySide6.QtCore import Qt, QUrl, Signal
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import (
    QAbstractItemView,
    QButtonGroup,
    QFrame,
    QHBoxLayout,
    QLabel,
    QPlainTextEdit,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QStackedWidget,
    QTabBar,
    QTableView,
    QVBoxLayout,
    QWidget,
)

from scrapelab.core.limits import MAX_DATASETS
from scrapelab.core.models import Dataset, ExportFormat, RobotsVerdict
from scrapelab.ui.panels.dataset_table_model import DatasetTableModel
from scrapelab.ui.panels.preview_panel import PreviewPanel
from scrapelab.ui.panels.thumbnail_cache import (
    THUMBNAIL_HEIGHT,
    THUMBNAIL_MAX_WIDTH,
    ThumbnailCache,
)

PREVIEW_TAB: Final[int] = 0
FIRST_RESULT_TAB: Final[int] = 1
PREVIEW_TAB_TEXT: Final[str] = "Live preview"
EMPTY_TAB_TEXT: Final[str] = "Results"
REFUSED_TAB_TEXT: Final[str] = "Refused by robots.txt"
EXPORT_LABEL: Final[str] = "Export"
EXPORT_CHOICES: Final[tuple[tuple[ExportFormat, str, str], ...]] = (
    (ExportFormat.CSV, "CSV", "exportCsvButton"),
    (ExportFormat.JSON, "JSON", "exportJsonButton"),
    (ExportFormat.XLSX, "Excel", "exportExcelButton"),
    (ExportFormat.SQLITE, "SQLite", "exportSqliteButton"),
)
SAVE_FILES_TEXT: Final[str] = "Save files"
SAVE_FILES_TOOLTIP: Final[str] = (
    "Download the files behind this table's addresses into a folder, and add their paths "
    "as a column."
)
SAVE_FILES_GAP: Final[int] = 8
EMPTY_TITLE: Final[str] = "No results yet"
EMPTY_HINT: Final[str] = (
    "Type a page address above, choose what to extract on the left, then press Analyse "
    "or Run. Each kind of content found gets its own tab here, ready to export."
)
REFUSAL_CHIP: Final[str] = "✕  Not downloaded"
REFUSAL_TITLE: Final[str] = "This site asks scrapers to stay out of that address"
REFUSAL_EXPLANATION: Final[str] = (
    "Before fetching a page, Web Scraper reads the site's robots.txt. The rule below covers "
    "the address you entered, so no request was sent to the page and nothing was downloaded."
)
REFUSAL_ADDRESS_LABEL: Final[str] = "Address you entered"
REFUSAL_RULE_LABEL: Final[str] = "Rule that matched, from {robots_url}"
REFUSAL_ADVICE: Final[str] = "Try a different page on this site, or one the rule does not cover."
VIEW_ROBOTS_TEXT: Final[str] = "View robots.txt"
VIEW_ROBOTS_TOOLTIP: Final[str] = "Open {robots_url} in your web browser"
ANOTHER_ADDRESS_TEXT: Final[str] = "Enter another address"
WEB_SCHEMES: Final[frozenset[str]] = frozenset({"http", "https"})
NO_RULE_TEXT: Final[str] = "(robots.txt named no single rule; it refuses this address.)"
MAX_RULE_LINES: Final[int] = 8
RULE_EXTRA_HEIGHT: Final[int] = 6
MIN_COLUMN_WIDTH: Final[int] = 60
MAX_COLUMN_WIDTH: Final[int] = 320
PICTURE_ROW_PADDING: Final[int] = 8
PICTURE_ROW_HEIGHT: Final[int] = THUMBNAIL_HEIGHT + 2 * PICTURE_ROW_PADDING
PICTURE_NAME_WIDTH: Final[int] = 150
PICTURE_COLUMN_WIDTH: Final[int] = THUMBNAIL_MAX_WIDTH + PICTURE_NAME_WIDTH
CARD_MAX_WIDTH: Final[int] = 620
HINT_MAX_WIDTH: Final[int] = 460
CENTRED_STRETCH: Final[int] = 1_000
CARD_PADDING: Final[int] = 28
CARD_SPACING: Final[int] = 14
PAGE_MARGIN_X: Final[int] = 16
PAGE_MARGIN_TOP: Final[int] = 32
TAB_MARGIN_X: Final[int] = 12
TAB_MARGIN_TOP: Final[int] = 6
ROW_MARGIN_Y: Final[int] = 10
ROW_SPACING: Final[int] = 8
LABEL_SPACING: Final[int] = 4


class ResultsPanel(QWidget):
    """Holds the right side of the workspace: the tabs, the export row and the refusal.

    The first tab is always "Live preview", holding the given preview panel. The tabs
    after it are either one tab per dataset ("name (rows)", a read-only table each), or
    one tab holding the empty state before any result, or one tab holding the refusal
    when robots.txt blocked the address. Above the tables sits the export row: a short
    summary of the selected dataset and the CSV, JSON, Excel and SQLite buttons, which
    are enabled only while datasets are shown and no run is going (``set_running``).
    After them, set apart by a gap and a thin line, comes "Save files", which asks for
    the files behind the addresses of the dataset in view. It is enabled only when that
    dataset has rows, someone has said through ``set_download_columns`` that it has a
    column of addresses, and nothing is running. Whenever the dataset in view may have
    changed (another tab, new datasets, a replaced dataset, the empty state or the
    refusal), the panel forgets those columns and emits ``current_dataset_changed``, so
    the owner can say again which columns of the new one hold addresses.

    The refusal card ends with two buttons: "View robots.txt" opens the robots.txt that
    refused the address in the user's web browser (it is hidden when the verdict names
    no http or https robots.txt address), and "Enter another address" asks, through
    ``new_address_requested``, for the address field to take the focus.

    Rebuilding the tabs reuses the table views already made, so calling ``show_datasets``
    once per page keeps at most ``MAX_DATASETS`` tables alive; tables no longer needed
    are deleted.

    Child object names: ``resultTabs`` (the tab bar), ``resultPages``, ``exportRow``,
    ``datasetSummary``, ``exportCsvButton``, ``exportJsonButton``, ``exportExcelButton``,
    ``exportSqliteButton``, ``saveFilesSeparator``, ``saveFilesButton``, ``resultsEmpty``
    (with ``emptyTitle`` and ``emptyHint``),
    ``datasetPage`` and ``datasetTable`` (one per dataset), and ``refusalView`` (a scroll
    area, so the card is never squeezed in a short window, holding ``refusalContent``
    with ``refusalChip``, ``refusalTitle``, ``refusalAddress``, ``refusalRuleLabel``,
    ``refusalRule``, ``refusalAdvice``, ``viewRobotsButton`` and ``anotherAddressButton``).
    Dataset tables show no row numbers.

    A table whose model has picture columns (``DatasetTableModel.picture_columns``)
    shows the saved pictures: the first picture column is moved to the front (on screen
    only; the dataset keeps its order), it is ``PICTURE_COLUMN_WIDTH`` wide, and every
    row is ``PICTURE_ROW_HEIGHT`` high so the small picture fits. Other tables look as
    before, also when a table view is reused for another dataset. Every table shares
    the one ``ThumbnailCache``, which ``clear()`` empties.

    Attributes:
        export_requested: Emitted with the ``ExportFormat`` of the button the user pressed.
        new_address_requested: Emitted when the user presses "Enter another address".
        download_requested: Emitted when the user presses "Save files" for the dataset in
            view.
        current_dataset_changed: Emitted, with no value, each time the dataset in view
            may have changed; ``current_dataset()`` then gives the new one, or ``None``.
    """

    export_requested = Signal(object)
    new_address_requested = Signal()
    download_requested = Signal()
    current_dataset_changed = Signal()

    def __init__(
        self, preview: PreviewPanel, thumbnails: ThumbnailCache, parent: QWidget | None = None
    ) -> None:
        """Build the panel showing the empty state.

        Args:
            preview: The live preview shown in the first tab; the panel takes it over as
                a child.
            thumbnails: Makes and keeps the small pictures of saved picture files, for
                every table of the panel.
            parent: Qt parent widget, or ``None``.
        """
        super().__init__(parent)
        self.setObjectName("resultsPanel")
        self._preview: Final[PreviewPanel] = preview
        self._thumbnails: Final[ThumbnailCache] = thumbnails
        self._datasets: tuple[Dataset, ...] = ()
        self._tabs: Final[QTabBar] = QTabBar(self)
        self._pages: Final[QStackedWidget] = QStackedWidget(self)
        self._export_row: Final[QWidget] = QWidget(self)
        self._summary: Final[QLabel] = QLabel(self._export_row)
        self._exports: Final[QButtonGroup] = QButtonGroup(self)
        self._save_button: Final[QPushButton] = QPushButton(SAVE_FILES_TEXT, self._export_row)
        self._download_columns: tuple[str, ...] = ()
        self._empty_page: Final[QWidget] = QWidget(self._pages)
        self._refusal_view: Final[QScrollArea] = QScrollArea(self._pages)
        self._refusal_page: Final[QWidget] = QWidget(self._refusal_view)
        self._refusal_address: Final[QLabel] = QLabel(self._refusal_page)
        self._refusal_rule_label: Final[QLabel] = QLabel(self._refusal_page)
        self._refusal_rule: Final[QPlainTextEdit] = QPlainTextEdit(self._refusal_page)
        self._robots_button: Final[QPushButton] = QPushButton(VIEW_ROBOTS_TEXT, self._refusal_page)
        self._another_button: Final[QPushButton] = QPushButton(
            ANOTHER_ADDRESS_TEXT, self._refusal_page
        )
        self._robots_url: str = ""
        self._running: bool = False
        self._table_pages: Final[list[tuple[QWidget, QTableView, DatasetTableModel]]] = []
        self._other_page: QWidget = self._empty_page
        self._build()
        self._tabs.currentChanged.connect(self._show_tab)
        self._exports.idClicked.connect(self._request_export)
        self._save_button.clicked.connect(self._request_download)
        self._robots_button.clicked.connect(self.open_robots_txt)
        self._another_button.clicked.connect(self._request_new_address)
        self._show_other_page(self._empty_page, EMPTY_TAB_TEXT, select=True)

    def show_datasets(self, datasets: tuple[Dataset, ...]) -> None:
        """Rebuild the dataset tabs, one per dataset, and hide the empty state or refusal.

        The tab the user had selected stays selected: the Live preview tab, or the
        dataset with the same name if there still is one; otherwise the first dataset.

        Args:
            datasets: What to show, in tab order, at most ``MAX_DATASETS``; an empty tuple
                returns to the empty state.

        Raises:
            ValueError: If there are more than ``MAX_DATASETS`` datasets.
        """
        if len(datasets) > MAX_DATASETS:
            raise ValueError(f"at most {MAX_DATASETS} datasets can be shown, got {len(datasets)}")
        if not datasets:
            self.clear()
            return
        on_preview = self._tabs.currentIndex() == PREVIEW_TAB
        selected_name = self._selected_dataset_name()
        previous = self._datasets
        self._fit_table_pages(len(datasets))
        for index, dataset in enumerate(datasets):
            old_columns = previous[index].columns if index < len(previous) else ()
            self._fill_table_page(index, dataset, refit=dataset.columns != old_columns)
        self._datasets = tuple(datasets)
        names = [dataset.name for dataset in datasets]
        texts = [f"{dataset.name} ({len(dataset.rows):,})" for dataset in datasets]
        target = FIRST_RESULT_TAB
        if on_preview:
            target = PREVIEW_TAB
        elif selected_name in names:
            target = FIRST_RESULT_TAB + names.index(selected_name)
        self._set_result_tabs(texts, target)
        self._update_exports()

    def show_refusal(self, verdict: RobotsVerdict) -> None:
        """Explain that robots.txt blocks the address, in place of the dataset tabs.

        The refusal tab is selected. The view names the address, the robots.txt it came
        from and the rule that decided, and says that nothing was downloaded. "View
        robots.txt" is shown only when the robots.txt address is an http or https one.

        Args:
            verdict: The refusal; it must not allow the address.

        Raises:
            ValueError: If the verdict allows the address.
        """
        if verdict.allowed:
            raise ValueError(f"robots.txt allows {verdict.url}; there is no refusal to show")
        self._refusal_address.setText(verdict.url)
        self._refusal_address.setToolTip(verdict.url)
        self._refusal_rule_label.setText(REFUSAL_RULE_LABEL.format(robots_url=verdict.robots_url))
        rule = verdict.rule.strip() or NO_RULE_TEXT
        self._refusal_rule.setPlainText(rule)
        self._fit_rule_height(rule)
        robots_url = verdict.robots_url.strip()
        self._robots_url = robots_url if self._is_web_address(robots_url) else ""
        self._robots_button.setVisible(bool(self._robots_url))
        self._robots_button.setToolTip(VIEW_ROBOTS_TOOLTIP.format(robots_url=self._robots_url))
        self._show_other_page(self._refusal_view, REFUSED_TAB_TEXT, select=True)

    def datasets(self) -> tuple[Dataset, ...]:
        """Give what the dataset tabs show, for export.

        Returns:
            The datasets in tab order; empty before any result and after a refusal.
        """
        return self._datasets

    def clear(self) -> None:
        """Return to the empty state and forget the small pictures.

        The Live preview tab and its content are kept.
        """
        self._show_other_page(self._empty_page, EMPTY_TAB_TEXT, select=False)
        self._thumbnails.clear()

    def show_preview(self) -> None:
        """Bring the Live preview tab into view."""
        self._tabs.setCurrentIndex(PREVIEW_TAB)

    def select_dataset(self, name: str) -> None:
        """Bring the tab of a shown dataset into view.

        Args:
            name: The name of the dataset.

        Raises:
            ValueError: If no dataset of that name is shown.
        """
        names = [dataset.name for dataset in self._datasets]
        if name not in names:
            raise ValueError(f"no dataset named {name!r} is shown")
        self._tabs.setCurrentIndex(FIRST_RESULT_TAB + names.index(name))

    def set_running(self, running: bool) -> None:
        """Disable export and "Save files" while a run or a download is going.

        Afterwards the export buttons are enabled again for data, and "Save files" for a
        dataset in view with rows and a column of addresses.

        Args:
            running: Whether a run or a download is going on.
        """
        self._running = running
        self._update_exports()

    def current_dataset(self) -> Dataset | None:
        """Give the dataset of the tab in view.

        Returns:
            The dataset, or ``None`` when the Live preview, the empty state or the refusal
            is in view.
        """
        dataset_index = self._tabs.currentIndex() - FIRST_RESULT_TAB
        if 0 <= dataset_index < len(self._datasets):
            return self._datasets[dataset_index]
        return None

    def set_download_columns(self, columns: tuple[str, ...]) -> None:
        """Say which columns of the dataset in view hold addresses of files to save.

        "Save files" works only when there is at least one. The columns are forgotten as
        soon as the dataset in view changes.

        Args:
            columns: Columns of the dataset in view; empty when it has none or no dataset
                is in view.

        Raises:
            ValueError: If a column is not one of the dataset in view.
        """
        dataset = self.current_dataset()
        known = dataset.columns if dataset is not None else ()
        unknown = [column for column in columns if column not in known]
        if unknown:
            raise ValueError(f"the dataset in view has no column {unknown[0]!r}")
        self._download_columns = tuple(columns)
        self._update_exports()

    def replace_dataset(self, dataset: Dataset) -> None:
        """Show a dataset in place of the shown one with the same name.

        This is how a dataset comes back with its ``file`` column after its files were
        saved. The tab in view stays in view, and ``datasets()`` gives the new dataset
        from now on, so an export includes the new column.

        Args:
            dataset: The new version of a dataset that is shown.

        Raises:
            ValueError: If no dataset of that name is shown.
        """
        names = [shown.name for shown in self._datasets]
        if dataset.name not in names:
            raise ValueError(f"no dataset named {dataset.name!r} is shown")
        index = names.index(dataset.name)
        refit = dataset.columns != self._datasets[index].columns
        self._fill_table_page(index, dataset, refit=refit)
        self._datasets = self._datasets[:index] + (dataset,) + self._datasets[index + 1 :]
        tab = FIRST_RESULT_TAB + index
        self._tabs.setTabText(tab, f"{dataset.name} ({len(dataset.rows):,})")
        self._show_tab(self._tabs.currentIndex())

    def open_robots_txt(self) -> None:
        """Open the robots.txt of the refusal shown in the user's web browser.

        Nothing happens when no refusal with an http or https robots.txt address is shown.
        """
        if self._robots_url:
            self.open_in_browser(self._robots_url)

    def open_in_browser(self, address: str) -> bool:
        """Open an http or https address in the user's default web browser.

        This is the only place the panel leaves the application; a test overrides it in a
        subclass to record the address instead.

        Args:
            address: The address to open.

        Returns:
            Whether the system accepted the request; ``False`` also for any address that
            is not an http or https one, which is never opened.
        """
        if not self._is_web_address(address):
            return False
        return QDesktopServices.openUrl(QUrl(address.strip()))

    def _build(self) -> None:
        """Lay out the tab strip, the export row and the stacked pages."""
        strip = QWidget(self)
        strip.setProperty("role", "bar")
        strip.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self._tabs.setObjectName("resultTabs")
        self._tabs.setDrawBase(False)
        self._tabs.setExpanding(False)
        self._tabs.setUsesScrollButtons(True)
        self._tabs.addTab(PREVIEW_TAB_TEXT)
        strip_layout = QHBoxLayout(strip)
        strip_layout.setContentsMargins(TAB_MARGIN_X, TAB_MARGIN_TOP, TAB_MARGIN_X, 0)
        strip_layout.addWidget(self._tabs, 1)
        self._pages.setObjectName("resultPages")
        self._preview.setParent(self._pages)
        self._pages.addWidget(self._preview)
        self._pages.addWidget(self._build_empty_page())
        self._pages.addWidget(self._build_refusal_page())
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        layout.addWidget(strip)
        layout.addWidget(self._build_export_row())
        layout.addWidget(self._pages, 1)

    def _build_export_row(self) -> QWidget:
        """Build the summary on the left, the Export buttons and "Save files" on the right."""
        self._export_row.setObjectName("exportRow")
        self._summary.setObjectName("datasetSummary")
        self._summary.setProperty("role", "strong")
        label = QLabel(EXPORT_LABEL, self._export_row)
        label.setProperty("role", "field-label")
        row = QHBoxLayout(self._export_row)
        row.setContentsMargins(PAGE_MARGIN_X, ROW_MARGIN_Y, PAGE_MARGIN_X, ROW_MARGIN_Y)
        row.setSpacing(ROW_SPACING)
        row.addWidget(self._summary)
        row.addStretch(1)
        row.addWidget(label)
        for button_id, (_, text, name) in enumerate(EXPORT_CHOICES):
            button = QPushButton(text, self._export_row)
            button.setObjectName(name)
            self._exports.addButton(button, button_id)
            row.addWidget(button)
        separator = QFrame(self._export_row)
        separator.setObjectName("saveFilesSeparator")
        separator.setFrameShape(QFrame.Shape.VLine)
        separator.setFrameShadow(QFrame.Shadow.Sunken)
        row.addSpacing(SAVE_FILES_GAP)
        row.addWidget(separator)
        row.addSpacing(SAVE_FILES_GAP)
        self._save_button.setObjectName("saveFilesButton")
        self._save_button.setToolTip(SAVE_FILES_TOOLTIP)
        row.addWidget(self._save_button)
        return self._export_row

    def _build_empty_page(self) -> QWidget:
        """Build the centred title and hint shown before any result."""
        self._empty_page.setObjectName("resultsEmpty")
        title = QLabel(EMPTY_TITLE, self._empty_page)
        title.setObjectName("emptyTitle")
        title.setProperty("role", "strong")
        title.setAlignment(Qt.AlignmentFlag.AlignCenter)
        hint = QLabel(EMPTY_HINT, self._empty_page)
        hint.setObjectName("emptyHint")
        hint.setProperty("role", "hint")
        hint.setAlignment(Qt.AlignmentFlag.AlignCenter)
        hint.setWordWrap(True)
        hint.setMaximumWidth(HINT_MAX_WIDTH)
        column = QVBoxLayout(self._empty_page)
        column.setContentsMargins(PAGE_MARGIN_X, PAGE_MARGIN_TOP, PAGE_MARGIN_X, PAGE_MARGIN_TOP)
        column.setSpacing(ROW_SPACING)
        column.addStretch(1)
        column.addWidget(title)
        column.addLayout(self._centred(hint))
        column.addStretch(2)
        return self._empty_page

    def _build_refusal_page(self) -> QWidget:
        """Build the scroll area holding the card that explains a robots.txt refusal."""
        self._refusal_page.setObjectName("refusalContent")
        card = QFrame(self._refusal_page)
        card.setProperty("role", "card")
        card.setMaximumWidth(CARD_MAX_WIDTH)
        chip = self._refusal_label(card, REFUSAL_CHIP, "refusalChip", "chip")
        chip.setProperty("tone", "bad")
        column = QVBoxLayout(card)
        column.setContentsMargins(CARD_PADDING, CARD_PADDING, CARD_PADDING, CARD_PADDING)
        column.setSpacing(CARD_SPACING)
        column.addWidget(chip, 0, Qt.AlignmentFlag.AlignLeft)
        column.addWidget(self._refusal_label(card, REFUSAL_TITLE, "refusalTitle", "heading"))
        column.addWidget(self._refusal_label(card, REFUSAL_EXPLANATION, "refusalExplanation", "hint"))
        column.addLayout(self._build_refusal_address(card))
        column.addLayout(self._build_refusal_rule(card))
        column.addWidget(self._refusal_label(card, REFUSAL_ADVICE, "refusalAdvice", "hint"))
        column.addLayout(self._build_refusal_buttons(card))
        page = QVBoxLayout(self._refusal_page)
        page.setContentsMargins(PAGE_MARGIN_X, PAGE_MARGIN_TOP, PAGE_MARGIN_X, PAGE_MARGIN_X)
        page.addLayout(self._centred(card))
        page.addStretch(1)
        self._refusal_view.setObjectName("refusalView")
        self._refusal_view.setFrameShape(QFrame.Shape.NoFrame)
        self._refusal_view.setWidgetResizable(True)
        self._refusal_view.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self._refusal_view.setWidget(self._refusal_page)
        # The page's own background must show through, as in the other pages.
        self._refusal_page.setAutoFillBackground(False)
        self._refusal_view.viewport().setAutoFillBackground(False)
        return self._refusal_view

    @staticmethod
    def _centred(widget: QWidget) -> QHBoxLayout:
        """Centre a widget up to its maximum width, keeping wrapped text at full height.

        Centring with an alignment flag would give the widget only its preferred width
        and lose the extra height its wrapped labels need, so stretches do it instead.
        """
        row = QHBoxLayout()
        row.addStretch(1)
        row.addWidget(widget, CENTRED_STRETCH)
        row.addStretch(1)
        return row

    def _build_refusal_address(self, card: QFrame) -> QVBoxLayout:
        """Build the label and the monospace text of the refused address."""
        label = QLabel(REFUSAL_ADDRESS_LABEL, card)
        label.setProperty("role", "field-label")
        self._refusal_address.setParent(card)
        self._refusal_address.setObjectName("refusalAddress")
        self._refusal_address.setProperty("role", "mono")
        self._refusal_address.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        self._refusal_address.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        column = QVBoxLayout()
        column.setSpacing(LABEL_SPACING)
        column.addWidget(label)
        column.addWidget(self._refusal_address)
        return column

    def _build_refusal_rule(self, card: QFrame) -> QVBoxLayout:
        """Build the label naming the robots.txt and the monospace box with the rule."""
        self._refusal_rule_label.setParent(card)
        self._refusal_rule_label.setObjectName("refusalRuleLabel")
        self._refusal_rule_label.setProperty("role", "field-label")
        self._refusal_rule_label.setWordWrap(True)
        self._refusal_rule.setParent(card)
        self._refusal_rule.setObjectName("refusalRule")
        self._refusal_rule.setProperty("role", "mono")
        self._refusal_rule.setReadOnly(True)
        self._refusal_rule.setUndoRedoEnabled(False)
        self._refusal_rule.setLineWrapMode(QPlainTextEdit.LineWrapMode.WidgetWidth)
        column = QVBoxLayout()
        column.setSpacing(LABEL_SPACING)
        column.addWidget(self._refusal_rule_label)
        column.addWidget(self._refusal_rule)
        return column

    def _build_refusal_buttons(self, card: QFrame) -> QHBoxLayout:
        """Build the row with "View robots.txt" and "Enter another address" on the left."""
        self._robots_button.setParent(card)
        self._robots_button.setObjectName("viewRobotsButton")
        self._another_button.setParent(card)
        self._another_button.setObjectName("anotherAddressButton")
        row = QHBoxLayout()
        row.setSpacing(ROW_SPACING)
        row.addWidget(self._robots_button)
        row.addWidget(self._another_button)
        row.addStretch(1)
        return row

    @staticmethod
    def _refusal_label(card: QFrame, text: str, name: str, role: str) -> QLabel:
        """Make one wrapped label of the refusal card with its object name and role."""
        label = QLabel(text, card)
        label.setObjectName(name)
        label.setProperty("role", role)
        label.setWordWrap(role != "chip")
        return label

    def _new_table_page(self) -> tuple[QWidget, QTableView, DatasetTableModel]:
        """Make one dataset page: a read-only, selectable table with its own model."""
        page = QWidget(self._pages)
        page.setObjectName("datasetPage")
        view = QTableView(page)
        view.setObjectName("datasetTable")
        model = DatasetTableModel(self._thumbnails, view)
        view.setModel(model)
        view.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        view.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectItems)
        view.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection)
        view.setAlternatingRowColors(True)
        view.setWordWrap(False)
        view.setTextElideMode(Qt.TextElideMode.ElideRight)
        view.horizontalHeader().setStretchLastSection(True)
        view.horizontalHeader().setMinimumSectionSize(MIN_COLUMN_WIDTH)
        view.verticalHeader().setVisible(False)
        layout = QVBoxLayout(page)
        layout.setContentsMargins(PAGE_MARGIN_X, 0, PAGE_MARGIN_X, PAGE_MARGIN_X)
        layout.addWidget(view)
        self._pages.addWidget(page)
        return page, view, model

    def _fit_table_pages(self, count: int) -> None:
        """Make or delete dataset pages until exactly ``count`` exist."""
        assert 0 <= count <= MAX_DATASETS, "callers check the dataset limit"
        for _ in range(count - len(self._table_pages)):
            self._table_pages.append(self._new_table_page())
        for _ in range(len(self._table_pages) - count):
            page, _, _ = self._table_pages.pop()
            self._pages.removeWidget(page)
            page.deleteLater()

    def _fill_table_page(self, index: int, dataset: Dataset, refit: bool) -> None:
        """Show a dataset on one page, fitting the column widths when its columns changed.

        Picture columns are not measured: measuring would decode a picture for every
        row. They get ``PICTURE_COLUMN_WIDTH`` instead.
        """
        _, view, model = self._table_pages[index]
        model.set_dataset(dataset)
        pictures = model.picture_columns()
        self._arrange_pictures(view, pictures)
        if not refit:
            return
        header = view.horizontalHeader()
        for column in range(len(dataset.columns)):
            if column in pictures:
                header.resizeSection(column, PICTURE_COLUMN_WIDTH)
                continue
            view.resizeColumnToContents(column)
            if header.sectionSize(column) > MAX_COLUMN_WIDTH:
                header.resizeSection(column, MAX_COLUMN_WIDTH)

    @staticmethod
    def _arrange_pictures(view: QTableView, pictures: tuple[int, ...]) -> None:
        """Put the first picture column in front with tall rows, or restore the plain look."""
        header = view.horizontalHeader()
        for logical in range(header.count()):
            visual = header.visualIndex(logical)
            if visual != logical:
                header.moveSection(visual, logical)
        rows = view.verticalHeader()
        if not pictures:
            rows.resetDefaultSectionSize()
            return
        header.moveSection(header.visualIndex(pictures[0]), 0)
        rows.setDefaultSectionSize(PICTURE_ROW_HEIGHT)
        if header.sectionSize(pictures[0]) < PICTURE_COLUMN_WIDTH:
            header.resizeSection(pictures[0], PICTURE_COLUMN_WIDTH)

    def _show_other_page(self, page: QWidget, text: str, select: bool) -> None:
        """Replace the dataset tabs with one tab for the empty state or the refusal.

        Args:
            page: The page the tab shows.
            text: The tab's text.
            select: Select the tab even when the Live preview tab is selected.
        """
        on_preview = self._tabs.currentIndex() == PREVIEW_TAB
        self._fit_table_pages(0)
        self._datasets = ()
        self._other_page = page
        target = PREVIEW_TAB if on_preview and not select else FIRST_RESULT_TAB
        self._set_result_tabs([text], target)
        self._update_exports()

    def _set_result_tabs(self, texts: list[str], target: int) -> None:
        """Give the tabs after Live preview these texts, select one, and show its page."""
        self._tabs.blockSignals(True)
        for offset, text in enumerate(texts):
            index = FIRST_RESULT_TAB + offset
            if index < self._tabs.count():
                self._tabs.setTabText(index, text)
            else:
                self._tabs.addTab(text)
        for _ in range(self._tabs.count() - FIRST_RESULT_TAB - len(texts)):
            self._tabs.removeTab(self._tabs.count() - 1)
        self._tabs.setCurrentIndex(target)
        self._tabs.blockSignals(False)
        self._show_tab(target)

    def _show_tab(self, index: int) -> None:
        """Show the page of a tab, with the export row above dataset tables only.

        The address columns of the dataset that was in view are forgotten, and
        ``current_dataset_changed`` asks for those of the one in view now.
        """
        dataset_index = index - FIRST_RESULT_TAB
        on_dataset = 0 <= dataset_index < len(self._datasets)
        if index == PREVIEW_TAB:
            self._pages.setCurrentWidget(self._preview)
        elif on_dataset:
            self._pages.setCurrentWidget(self._table_pages[dataset_index][0])
        else:
            self._pages.setCurrentWidget(self._other_page)
        self._export_row.setVisible(on_dataset)
        if on_dataset:
            self._summary.setText(self._summary_text(self._datasets[dataset_index]))
        self._download_columns = ()
        self._update_exports()
        self.current_dataset_changed.emit()

    def _selected_dataset_name(self) -> str:
        """Name of the dataset whose tab is selected; empty when another tab is."""
        dataset_index = self._tabs.currentIndex() - FIRST_RESULT_TAB
        if 0 <= dataset_index < len(self._datasets):
            return self._datasets[dataset_index].name
        return ""

    def _update_exports(self) -> None:
        """Enable the export buttons and "Save files" when they can work and nothing runs."""
        enabled = bool(self._datasets) and not self._running
        for button in self._exports.buttons():
            button.setEnabled(enabled)
        dataset = self.current_dataset()
        has_rows = dataset is not None and bool(dataset.rows)
        can_save = has_rows and bool(self._download_columns)
        self._save_button.setEnabled(can_save and not self._running)

    def _fit_rule_height(self, rule: str) -> None:
        """Make the rule box tall enough for the rule, up to ``MAX_RULE_LINES`` lines."""
        self._refusal_rule.ensurePolished()
        lines = min(rule.count("\n") + 1, MAX_RULE_LINES)
        margins = 2 * (self._refusal_rule.document().documentMargin() + self._refusal_rule.frameWidth())
        line_height = self._refusal_rule.fontMetrics().lineSpacing()
        self._refusal_rule.setFixedHeight(int(lines * line_height + margins) + RULE_EXTRA_HEIGHT)

    def _request_new_address(self) -> None:
        """Announce that the user pressed "Enter another address"."""
        self.new_address_requested.emit()

    @staticmethod
    def _is_web_address(address: str) -> bool:
        """Whether an address is a valid http or https address with a host."""
        url = QUrl(address.strip(), QUrl.ParsingMode.StrictMode)
        return url.isValid() and url.scheme().lower() in WEB_SCHEMES and bool(url.host())

    def _request_download(self) -> None:
        """Announce that the user pressed "Save files"."""
        self.download_requested.emit()

    def _request_export(self, button_id: int) -> None:
        """Announce the format of the export button the user pressed."""
        export_format = EXPORT_CHOICES[button_id][0]
        self.export_requested.emit(export_format)

    @staticmethod
    def _summary_text(dataset: Dataset) -> str:
        """Say how many rows and columns a dataset has."""
        rows = len(dataset.rows)
        columns = len(dataset.columns)
        row_text = "1 row" if rows == 1 else f"{rows:,} rows"
        column_text = "1 column" if columns == 1 else f"{columns} columns"
        return f"{dataset.name}: {row_text}, {column_text}"

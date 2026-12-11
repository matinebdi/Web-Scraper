from collections.abc import Mapping
from types import MappingProxyType
from typing import Final

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QButtonGroup,
    QCheckBox,
    QComboBox,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from scrapelab.core.limits import (
    DEFAULT_DELAY_SECONDS,
    MAX_DELAY_SECONDS,
    MAX_PAGES,
    MAX_URL_LENGTH,
    MIN_DELAY_SECONDS,
)
from scrapelab.core.models import (
    DatasetKind,
    ExtractMode,
    FetchMode,
    FieldSpec,
    PickedPart,
    ScrapeJob,
)
from scrapelab.ui.panels.bounded_double_spin_box import BoundedDoubleSpinBox
from scrapelab.ui.panels.bounded_spin_box import BoundedSpinBox
from scrapelab.ui.panels.elided_label import ElidedLabel
from scrapelab.ui.panels.selector_fields_editor import SelectorFieldsEditor

EXTRACT_SECTION: Final[str] = "WHAT TO EXTRACT"
CRAWL_SECTION: Final[str] = "CRAWL"
LOAD_SECTION: Final[str] = "HOW TO LOAD PAGES"
AUTO_TEXT: Final[str] = "Auto-detect"
SELECTORS_TEXT: Final[str] = "My selectors"
MODE_IDS: Final[Mapping[ExtractMode, int]] = MappingProxyType(
    {ExtractMode.AUTO: 0, ExtractMode.SELECTORS: 1}
)
KIND_CHOICES: Final[tuple[tuple[DatasetKind, str, str, str], ...]] = (
    (DatasetKind.TABLE, "Tables", "The cells of every table on the page", "kindTables"),
    (DatasetKind.LINKS, "Links", "Text and address of every link", "kindLinks"),
    (DatasetKind.IMAGES, "Images", "Address and description of every image", "kindImages"),
    (DatasetKind.HEADINGS, "Headings", "The page outline, h1 to h6", "kindHeadings"),
    (DatasetKind.METADATA, "Metadata", "Title, description and meta values", "kindMetadata"),
    (DatasetKind.JSON_LD, "JSON-LD", "Structured data written for search engines", "kindJsonLd"),
)
DEFAULT_KINDS: Final[frozenset[DatasetKind]] = frozenset(kind for kind, *_ in KIND_CHOICES)
ITEM_LABEL: Final[str] = "Each item on the page"
ITEM_PLACEHOLDER: Final[str] = "article.product_pod"
PICK_TEXT: Final[str] = "Pick on the page"
PICK_HINT: Final[str] = (
    "Chrome opens: click the part you want, and the selectors are filled in for you."
)
FIELDS_LABEL: Final[str] = "Fields (name and CSS selector)"
NEXT_LABEL: Final[str] = "Next-page link"
NEXT_PLACEHOLDER: Final[str] = "li.next a"
NEXT_HINT: Final[str] = "A CSS selector, or an address with {page}."
NEXT_TOOLTIP: Final[str] = (
    "The CSS selector of the link to the next page, such as li.next a, or an address with "
    "{page} where the page number goes, such as https://example.com/list?page={page}. "
    "Leave it empty to scrape one page."
)
PAGES_LABEL: Final[str] = f"Max pages (limit {MAX_PAGES})"
DELAY_LABEL: Final[str] = "Delay, seconds"
FETCH_CHOICES: Final[tuple[tuple[FetchMode, str, str], ...]] = (
    (FetchMode.BROWSER, "Chrome, shown here", "Watch the page load in the Live preview."),
    (
        FetchMode.BROWSER_WINDOW,
        "Chrome, in its own window",
        "A Chrome window opens and you watch it work.",
    ),
    (FetchMode.HTTP, "Fast, no browser", "Quicker, but misses content built by JavaScript."),
)
DEFAULT_FETCH_MODE: Final[FetchMode] = FetchMode.BROWSER
SIGN_IN_MODE: Final[FetchMode] = FetchMode.BROWSER_WINDOW
SIGN_IN_TEXT: Final[str] = "Sign in first"
SIGN_IN_HINT: Final[str] = "Chrome opens the page and waits while you sign in yourself."
PICTURES_TEXT: Final[str] = "Show the pictures"
PICTURES_HINT: Final[str] = "Fetches the images a run finds and shows them in the Images table."
RUN_TEXT: Final[str] = "Run"
STOP_TEXT: Final[str] = "Stop"
DEFAULT_MAX_PAGES: Final[int] = 5
DELAY_DECIMALS: Final[int] = 1
DELAY_STEP_SECONDS: Final[float] = 0.5
NO_ADDRESS_MESSAGE: Final[str] = "Type the address of a page first."
NO_KIND_MESSAGE: Final[str] = (
    "Tick at least one kind of content to detect, or switch to My selectors."
)
NO_ITEM_MESSAGE: Final[str] = (
    "Type a CSS selector that finds each item on the page, such as article.product_pod."
)
NO_FIELD_MESSAGE: Final[str] = (
    "Add at least one field with both a name and a CSS selector."
)
DUPLICATE_FIELD_MESSAGE: Final[str] = (
    "Two fields are named “{name}”. Give every field its own name."
)
INVALID_SETTINGS_MESSAGE: Final[str] = "These settings cannot be used: {reason}."
MIN_WIDTH: Final[int] = 320
MARGIN: Final[int] = 16
BUTTON_MARGIN_TOP: Final[int] = 8
TOP_MARGIN: Final[int] = 12
BUTTON_MARGIN_BOTTOM: Final[int] = 12
SPACING: Final[int] = 10
SECTION_GAP: Final[int] = 4
LABEL_SPACING: Final[int] = 4
KIND_ROW_SPACING: Final[int] = 3
KIND_COLUMN_SPACING: Final[int] = 10
GRID_SPACING: Final[int] = 12
BUTTON_SPACING: Final[int] = 8
SEGMENT_MARGIN: Final[int] = 3
SEGMENT_SPACING: Final[int] = 4
PICTURES_GAP: Final[int] = 4
PICK_GAP: Final[int] = 4
LOAD_SPACING: Final[int] = 2


class SetupPanel(QWidget):
    """Holds the left side of the workspace: what to extract, crawl options, loading, Run, Stop.

    A segmented toggle chooses between auto-detect (one checkbox per kind of content, all
    ticked at first, each with a muted one-line description beside it, shortened with
    "…" when the panel is too narrow and whole in its tooltip) and the user's own
    selectors (the item selector and the fields editor); only the chosen mode's controls
    are visible. At the window's default size everything in auto-detect mode fits
    without scrolling. Below them sit the crawl
    options, then "How to load pages", then the Run and Stop buttons. The next-page
    field has a one-line hint below it; the full explanation is the tooltip of both.
    "How to load pages" is one choice of three in a drop-down list, "Chrome, shown here"
    (the default), "Chrome, in its own window" and "Fast, no browser", with one muted
    line under it saying what the current choice means. Below it the tick "Sign in
    first", off at first, with its own muted line: ticking it chooses "Chrome, in its own
    window", the only way it works, and choosing another way unticks it. Below that the
    tick "Show the
    pictures", on at first, with its own muted line, says whether the pictures a run
    finds are fetched and shown; it belongs to the window, not to the job. A number typed into a spin box
    beyond its limits becomes the nearest allowed number. The panel never shows a
    dialog: ``job`` raises ``ValueError`` with a sentence for the user and the caller
    decides how to show it.

    Child object names: ``setupSettings`` (everything disabled while running),
    ``autoModeButton``, ``selectorModeButton``, ``autoOptions``, ``selectorOptions``,
    ``kindTables``, ``kindLinks``, ``kindImages``, ``kindHeadings``, ``kindMetadata``,
    ``kindJsonLd``, ``itemSelectorField``, ``pickButton``, ``pickHint``, ``nextPageField``, ``nextPageHint``,
    ``maxPagesSpin``, ``delaySpin``, ``fetchModeCombo``, ``fetchModeHint``,
    ``signInCheck``, ``signInHint``, ``picturesCheck``, ``picturesHint``, ``runButton`` and ``stopButton``.

    In "My selectors", "Pick on the page" under the item selector asks for a pick
    (``pick_requested``): the user clicks the part they want in Chrome's window, and
    ``set_picked`` then fills in the item selector and the fields. Like every setting it
    is disabled while something runs.

    Attributes:
        run_requested: Emitted when the user presses Run.
        stop_requested: Emitted when the user presses Stop.
        pick_requested: Emitted when the user presses "Pick on the page".
    """

    run_requested = Signal()
    stop_requested = Signal()
    pick_requested = Signal()

    def __init__(self, fields_editor: SelectorFieldsEditor, parent: QWidget | None = None) -> None:
        """Build the panel in auto-detect mode, idle, with the default crawl options.

        Args:
            fields_editor: The editor of field names and selectors shown in selector
                mode; the panel takes it over as a child.
            parent: Qt parent widget, or ``None``.
        """
        super().__init__(parent)
        self.setObjectName("setupPanel")
        self.setProperty("role", "side")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self.setMinimumWidth(MIN_WIDTH)
        self._fields_editor: Final[SelectorFieldsEditor] = fields_editor
        self._settings: Final[QWidget] = QWidget(self)
        self._modes: Final[QButtonGroup] = QButtonGroup(self)
        self._auto_options: Final[QWidget] = QWidget(self._settings)
        self._selector_options: Final[QWidget] = QWidget(self._settings)
        self._kind_boxes: Final[dict[DatasetKind, QCheckBox]] = {}
        self._item_field: Final[QLineEdit] = QLineEdit(self._settings)
        self._pick_button: Final[QPushButton] = QPushButton(PICK_TEXT, self._settings)
        self._next_field: Final[QLineEdit] = QLineEdit(self._settings)
        self._pages_spin: Final[BoundedSpinBox] = BoundedSpinBox(self._settings)
        self._delay_spin: Final[BoundedDoubleSpinBox] = BoundedDoubleSpinBox(self._settings)
        self._fetch_combo: Final[QComboBox] = QComboBox(self._settings)
        self._fetch_hint: Final[QLabel] = QLabel(self._settings)
        self._sign_in_check: Final[QCheckBox] = QCheckBox(SIGN_IN_TEXT, self._settings)
        self._pictures_check: Final[QCheckBox] = QCheckBox(PICTURES_TEXT, self._settings)
        self._run_button: Final[QPushButton] = QPushButton(RUN_TEXT, self)
        self._stop_button: Final[QPushButton] = QPushButton(STOP_TEXT, self)
        self._build()
        self._modes.idClicked.connect(self._choose_mode)
        self._fetch_combo.currentIndexChanged.connect(self._fetch_mode_changed)
        self._sign_in_check.toggled.connect(self._sign_in_toggled)
        self._run_button.clicked.connect(self._request_run)
        self._stop_button.clicked.connect(self._request_stop)
        self._pick_button.clicked.connect(self._request_pick)
        self._apply_mode(ExtractMode.AUTO)
        self._apply_fetch_mode(DEFAULT_FETCH_MODE)
        self.set_running(False)

    def job(self, start_url: str) -> ScrapeJob:
        """Build the job the controls describe.

        In auto mode the job carries the ticked kinds and no item selector or fields; in
        selector mode it carries the item selector and the complete fields and no kinds.

        Args:
            start_url: Address of the first page; surrounding whitespace is removed.

        Returns:
            The job, ready to run.

        Raises:
            ValueError: With one sentence for the user when the address is blank, no kind
                is ticked in auto mode, the item selector or every field is missing in
                selector mode, two fields share a name, or the job refuses the settings.
        """
        address = start_url.strip()
        if not address:
            raise ValueError(NO_ADDRESS_MESSAGE)
        mode = self._current_mode()
        selecting = mode is ExtractMode.SELECTORS
        kinds: frozenset[DatasetKind] = frozenset() if selecting else self._ticked_kinds()
        item_selector = self._item_field.text().strip() if selecting else ""
        fields: tuple[FieldSpec, ...] = self._fields_editor.fields() if selecting else ()
        self._check_choices(mode, kinds, item_selector, fields)
        try:
            return ScrapeJob(
                start_url=address,
                fetch_mode=self.fetch_mode(),
                extract_mode=mode,
                auto_kinds=kinds,
                item_selector=item_selector,
                fields=fields,
                next_page=self._next_field.text().strip(),
                max_pages=self._pages_spin.value(),
                delay_seconds=self._delay_spin.value(),
                sign_in_first=self.signs_in_first(),
            )
        except ValueError as error:
            raise ValueError(INVALID_SETTINGS_MESSAGE.format(reason=error)) from error

    def set_job(self, job: ScrapeJob) -> None:
        """Set every control from a job, so that ``job(job.start_url)`` gives it back.

        The kinds are taken from an auto job; for a selector job every kind is ticked
        again, ready for a switch to auto-detect. The delay is shown to a tenth of a
        second.

        Args:
            job: The job to show; its address is not part of this panel.

        Raises:
            ValueError: If the next-page setting is longer than ``MAX_URL_LENGTH``.
        """
        if len(job.next_page) > MAX_URL_LENGTH:
            raise ValueError(f"the next-page setting is longer than {MAX_URL_LENGTH} characters")
        self._apply_mode(job.extract_mode)
        kinds = job.auto_kinds if job.extract_mode is ExtractMode.AUTO else DEFAULT_KINDS
        for kind, box in self._kind_boxes.items():
            box.setChecked(kind in kinds)
        self._item_field.setText(job.item_selector)
        self._fields_editor.set_fields(job.fields)
        self._next_field.setText(job.next_page)
        self._pages_spin.setValue(job.max_pages)
        self._delay_spin.setValue(job.delay_seconds)
        self._apply_fetch_mode(job.fetch_mode)
        self._sign_in_check.setChecked(job.sign_in_first)

    def set_picked(self, part: PickedPart) -> None:
        """Fill "My selectors" with a part the user picked on the page, and show it.

        The mode switches to "My selectors", the item selector becomes the part's, and
        the fields table is replaced by the part's fields. The crawl and loading options
        are left as they are.

        Args:
            part: The part the user clicked.

        Raises:
            ValueError: If the part has more fields than the editor holds.
        """
        self._fields_editor.set_fields(part.fields)
        self._item_field.setText(part.item_selector)
        self._apply_mode(ExtractMode.SELECTORS)

    def fetch_mode(self) -> FetchMode:
        """Give how the user chose to load pages; Analyse uses it too.

        Returns:
            The mode of the choice shown under "How to load pages".
        """
        index = self._fetch_combo.currentIndex()
        if 0 <= index < len(FETCH_CHOICES):
            return FETCH_CHOICES[index][0]
        return DEFAULT_FETCH_MODE

    def signs_in_first(self) -> bool:
        """Tell whether the run waits for the user to sign in before it reads anything.

        Returns:
            Whether "Sign in first" is ticked; Analyse uses it too.
        """
        return self._sign_in_check.isChecked()

    def shows_pictures(self) -> bool:
        """Tell whether the pictures a run finds are to be fetched and shown.

        Returns:
            Whether "Show the pictures" is ticked.
        """
        return self._pictures_check.isChecked()

    def set_running(self, running: bool) -> None:
        """Switch between the idle and the running state.

        Idle: Run and the settings, "Pick on the page", "How to load pages", "Sign in
        first" and "Show the pictures" included, are enabled, Stop is disabled. Running:
        the reverse.

        Args:
            running: Whether a run, a download or a pick is going on.
        """
        self._run_button.setEnabled(not running)
        self._stop_button.setEnabled(running)
        self._pick_button.setEnabled(not running)
        self._settings.setEnabled(not running)

    def _build(self) -> None:
        """Lay out the scrolling settings above the Run and Stop row."""
        self._settings.setObjectName("setupSettings")
        column = QVBoxLayout(self._settings)
        column.setContentsMargins(MARGIN, TOP_MARGIN, MARGIN, 0)
        column.setSpacing(SPACING)
        column.addWidget(self._section(EXTRACT_SECTION))
        column.addWidget(self._build_mode_toggle())
        column.addWidget(self._build_auto_options())
        column.addWidget(self._build_selector_options())
        column.addSpacing(SECTION_GAP)
        column.addWidget(self._section(CRAWL_SECTION))
        self._build_crawl_options(column)
        column.addSpacing(SECTION_GAP)
        column.addWidget(self._section(LOAD_SECTION))
        column.addWidget(self._build_load_options())
        column.addStretch(1)
        area = QScrollArea(self)
        area.setFrameShape(QFrame.Shape.NoFrame)
        area.setWidgetResizable(True)
        area.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        area.setWidget(self._settings)
        # QScrollArea fills its widget with the window colour; the panel's own surface
        # colour must show through instead.
        self._settings.setAutoFillBackground(False)
        area.viewport().setAutoFillBackground(False)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        layout.addWidget(area, 1)
        layout.addLayout(self._build_buttons())

    def _build_mode_toggle(self) -> QFrame:
        """Build the Auto-detect / My selectors segmented toggle."""
        segmented = QFrame(self._settings)
        segmented.setProperty("role", "segmented")
        row = QHBoxLayout(segmented)
        row.setContentsMargins(SEGMENT_MARGIN, SEGMENT_MARGIN, SEGMENT_MARGIN, SEGMENT_MARGIN)
        row.setSpacing(SEGMENT_SPACING)
        named = (
            (ExtractMode.AUTO, AUTO_TEXT, "autoModeButton"),
            (ExtractMode.SELECTORS, SELECTORS_TEXT, "selectorModeButton"),
        )
        for mode, text, name in named:
            button = QPushButton(text, segmented)
            button.setObjectName(name)
            button.setProperty("role", "segment")
            button.setCheckable(True)
            self._modes.addButton(button, MODE_IDS[mode])
            row.addWidget(button, 1)
        return segmented

    def _build_auto_options(self) -> QWidget:
        """Build one ticked checkbox per kind, each with a muted description beside it."""
        self._auto_options.setObjectName("autoOptions")
        grid = QGridLayout(self._auto_options)
        grid.setContentsMargins(0, 0, 0, 0)
        grid.setHorizontalSpacing(KIND_COLUMN_SPACING)
        grid.setVerticalSpacing(KIND_ROW_SPACING)
        for row, (kind, title, description, name) in enumerate(KIND_CHOICES):
            box = QCheckBox(title, self._auto_options)
            box.setObjectName(name)
            box.setChecked(True)
            box.setToolTip(description)
            note = ElidedLabel(self._auto_options)
            note.setProperty("role", "muted")
            note.set_full_text(description)
            grid.addWidget(box, row, 0)
            grid.addWidget(note, row, 1)
            self._kind_boxes[kind] = box
        grid.setColumnStretch(1, 1)
        return self._auto_options

    def _build_selector_options(self) -> QWidget:
        """Build the item selector with the pick button and its hint, above the fields editor."""
        self._selector_options.setObjectName("selectorOptions")
        self._item_field.setObjectName("itemSelectorField")
        self._item_field.setProperty("role", "mono")
        self._item_field.setPlaceholderText(ITEM_PLACEHOLDER)
        item = self._labelled(ITEM_LABEL, self._item_field)
        item_layout = item.layout()
        assert isinstance(item_layout, QVBoxLayout), "_labelled always sets a column"
        self._pick_button.setParent(item)
        self._pick_button.setObjectName("pickButton")
        self._pick_button.setToolTip(PICK_HINT)
        pick_hint = QLabel(PICK_HINT, item)
        pick_hint.setObjectName("pickHint")
        pick_hint.setProperty("role", "muted")
        pick_hint.setWordWrap(True)
        item_layout.addSpacing(PICK_GAP)
        item_layout.addWidget(self._pick_button, 0, Qt.AlignmentFlag.AlignLeft)
        item_layout.addWidget(pick_hint)
        fields_label = QLabel(FIELDS_LABEL, self._selector_options)
        fields_label.setProperty("role", "field-label")
        self._fields_editor.setParent(self._selector_options)
        column = QVBoxLayout(self._selector_options)
        column.setContentsMargins(0, 0, 0, 0)
        column.setSpacing(SPACING)
        column.addWidget(item)
        fields = QVBoxLayout()
        fields.setSpacing(LABEL_SPACING)
        fields.addWidget(fields_label)
        fields.addWidget(self._fields_editor)
        column.addLayout(fields)
        return self._selector_options

    def _build_crawl_options(self, column: QVBoxLayout) -> None:
        """Add the next-page field with its hint and the two spin boxes."""
        self._next_field.setObjectName("nextPageField")
        self._next_field.setProperty("role", "mono")
        self._next_field.setPlaceholderText(NEXT_PLACEHOLDER)
        self._next_field.setMaxLength(MAX_URL_LENGTH)
        self._next_field.setToolTip(NEXT_TOOLTIP)
        hint = QLabel(NEXT_HINT, self._settings)
        hint.setObjectName("nextPageHint")
        hint.setProperty("role", "muted")
        hint.setToolTip(NEXT_TOOLTIP)
        next_page = self._labelled(NEXT_LABEL, self._next_field)
        next_layout = next_page.layout()
        assert next_layout is not None, "_labelled always sets a layout"
        next_layout.addWidget(hint)
        self._pages_spin.setObjectName("maxPagesSpin")
        self._pages_spin.setRange(1, MAX_PAGES)
        self._pages_spin.setValue(DEFAULT_MAX_PAGES)
        self._delay_spin.setObjectName("delaySpin")
        self._delay_spin.setDecimals(DELAY_DECIMALS)
        self._delay_spin.setRange(MIN_DELAY_SECONDS, MAX_DELAY_SECONDS)
        self._delay_spin.setSingleStep(DELAY_STEP_SECONDS)
        self._delay_spin.setValue(DEFAULT_DELAY_SECONDS)
        grid = QGridLayout()
        grid.setHorizontalSpacing(GRID_SPACING)
        grid.addWidget(self._labelled(PAGES_LABEL, self._pages_spin), 0, 0)
        grid.addWidget(self._labelled(DELAY_LABEL, self._delay_spin), 0, 1)
        column.addWidget(next_page)
        column.addLayout(grid)

    def _build_load_options(self) -> QWidget:
        """Build the choice of how pages load with its line, and the pictures tick with its line."""
        box = QWidget(self._settings)
        self._fetch_combo.setParent(box)
        self._fetch_combo.setObjectName("fetchModeCombo")
        for _, title, hint in FETCH_CHOICES:
            self._fetch_combo.addItem(title)
            self._fetch_combo.setItemData(
                self._fetch_combo.count() - 1, hint, Qt.ItemDataRole.ToolTipRole
            )
        self._fetch_hint.setParent(box)
        self._fetch_hint.setObjectName("fetchModeHint")
        self._fetch_hint.setProperty("role", "muted")
        self._fetch_hint.setWordWrap(True)
        self._sign_in_check.setParent(box)
        self._sign_in_check.setObjectName("signInCheck")
        self._sign_in_check.setChecked(False)
        self._sign_in_check.setToolTip(SIGN_IN_HINT)
        sign_in_hint = QLabel(SIGN_IN_HINT, box)
        sign_in_hint.setObjectName("signInHint")
        sign_in_hint.setProperty("role", "muted")
        sign_in_hint.setWordWrap(True)
        self._pictures_check.setParent(box)
        self._pictures_check.setObjectName("picturesCheck")
        self._pictures_check.setChecked(True)
        self._pictures_check.setToolTip(PICTURES_HINT)
        pictures_hint = QLabel(PICTURES_HINT, box)
        pictures_hint.setObjectName("picturesHint")
        pictures_hint.setProperty("role", "muted")
        pictures_hint.setWordWrap(True)
        column = QVBoxLayout(box)
        column.setContentsMargins(0, 0, 0, 0)
        column.setSpacing(LOAD_SPACING)
        column.addWidget(self._fetch_combo)
        column.addWidget(self._fetch_hint)
        column.addSpacing(PICTURES_GAP)
        column.addWidget(self._sign_in_check)
        column.addWidget(sign_in_hint)
        column.addSpacing(PICTURES_GAP)
        column.addWidget(self._pictures_check)
        column.addWidget(pictures_hint)
        return box

    def _build_buttons(self) -> QHBoxLayout:
        """Build the row with Run and Stop sharing the width."""
        self._run_button.setObjectName("runButton")
        self._run_button.setProperty("role", "primary")
        self._stop_button.setObjectName("stopButton")
        row = QHBoxLayout()
        row.setContentsMargins(MARGIN, BUTTON_MARGIN_TOP, MARGIN, BUTTON_MARGIN_BOTTOM)
        row.setSpacing(BUTTON_SPACING)
        row.addWidget(self._run_button, 1)
        row.addWidget(self._stop_button, 1)
        return row

    def _section(self, text: str) -> QLabel:
        """Make a small muted section heading."""
        label = QLabel(text, self._settings)
        label.setProperty("role", "section")
        return label

    def _labelled(self, text: str, field: QWidget) -> QWidget:
        """Put a field label above an input, in a widget of their own."""
        box = QWidget(self._settings)
        label = QLabel(text, box)
        label.setProperty("role", "field-label")
        label.setBuddy(field)
        column = QVBoxLayout(box)
        column.setContentsMargins(0, 0, 0, 0)
        column.setSpacing(LABEL_SPACING)
        column.addWidget(label)
        column.addWidget(field)
        return box

    def _choose_mode(self, mode_id: int) -> None:
        """Show the controls of the mode whose toggle button was clicked."""
        for mode, known_id in MODE_IDS.items():
            if known_id == mode_id:
                self._apply_mode(mode)

    def _apply_mode(self, mode: ExtractMode) -> None:
        """Check the mode's toggle button and show only that mode's controls."""
        button = self._modes.button(MODE_IDS[mode])
        assert button is not None, "both mode buttons are added in _build_mode_toggle"
        button.setChecked(True)
        self._auto_options.setVisible(mode is ExtractMode.AUTO)
        self._selector_options.setVisible(mode is ExtractMode.SELECTORS)

    def _apply_fetch_mode(self, mode: FetchMode) -> None:
        """Choose a way of loading pages in the drop-down list; its line follows."""
        for index, (known, _, _) in enumerate(FETCH_CHOICES):
            if known is mode:
                self._fetch_combo.setCurrentIndex(index)
        self._show_fetch_hint(self._fetch_combo.currentIndex())

    def _fetch_mode_changed(self, index: int) -> None:
        """Show the new way's line; untick "Sign in first" unless it is Chrome's window."""
        self._show_fetch_hint(index)
        if self.fetch_mode() is not SIGN_IN_MODE:
            self._sign_in_check.setChecked(False)

    def _sign_in_toggled(self, checked: bool) -> None:
        """Choose Chrome in its own window when "Sign in first" is ticked."""
        if checked:
            self._apply_fetch_mode(SIGN_IN_MODE)

    def _show_fetch_hint(self, index: int) -> None:
        """Say under the drop-down list what the chosen way of loading pages means."""
        hint = FETCH_CHOICES[index][2] if 0 <= index < len(FETCH_CHOICES) else ""
        self._fetch_hint.setText(hint)
        self._fetch_combo.setToolTip(hint)

    def _current_mode(self) -> ExtractMode:
        """The mode whose toggle button is checked."""
        if self._modes.checkedId() == MODE_IDS[ExtractMode.SELECTORS]:
            return ExtractMode.SELECTORS
        return ExtractMode.AUTO

    def _ticked_kinds(self) -> frozenset[DatasetKind]:
        """The kinds whose checkbox is ticked."""
        return frozenset(kind for kind, box in self._kind_boxes.items() if box.isChecked())

    @staticmethod
    def _check_choices(
        mode: ExtractMode,
        kinds: frozenset[DatasetKind],
        item_selector: str,
        fields: tuple[FieldSpec, ...],
    ) -> None:
        """Refuse a choice of content that cannot produce any data.

        Raises:
            ValueError: With a sentence for the user naming what is missing.
        """
        if mode is ExtractMode.AUTO:
            if not kinds:
                raise ValueError(NO_KIND_MESSAGE)
            return
        if not item_selector:
            raise ValueError(NO_ITEM_MESSAGE)
        if not fields:
            raise ValueError(NO_FIELD_MESSAGE)
        seen: set[str] = set()
        for field in fields:
            if field.name in seen:
                raise ValueError(DUPLICATE_FIELD_MESSAGE.format(name=field.name))
            seen.add(field.name)

    def _request_run(self) -> None:
        """Announce that the user pressed Run."""
        self.run_requested.emit()

    def _request_stop(self) -> None:
        """Announce that the user pressed Stop."""
        self.stop_requested.emit()

    def _request_pick(self) -> None:
        """Announce that the user pressed "Pick on the page"."""
        self.pick_requested.emit()

from collections.abc import Mapping
from types import MappingProxyType
from typing import Final

from PySide6.QtCore import QEvent, QObject, QSize, Qt, Signal
from PySide6.QtGui import QPixmap
from PySide6.QtWidgets import (
    QButtonGroup,
    QFrame,
    QHBoxLayout,
    QLabel,
    QPlainTextEdit,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from scrapelab.core.limits import MAX_HTML_PREVIEW_CHARS, MAX_PREVIEW_PAGES
from scrapelab.core.models import FetchedPage, FrameStage, PreviewFrame

PICTURE_VIEW: Final[int] = 0
HTML_VIEW: Final[int] = 1
PICTURE_TEXT: Final[str] = "Picture"
HTML_TEXT: Final[str] = "HTML"
LIVE_TEXT: Final[str] = "●  Live"
HINT_TEXT: Final[str] = (
    "Pictures appear here when pages are loaded with Chrome.\n"
    "Under “How to load pages” on the left, choose “Chrome, shown here” or "
    "“Chrome, in its own window”, then press Analyse or Run."
)
STRIP_TITLE: Final[str] = "Pages so far"
STRIP_NOTE: Final[str] = (
    "Live picture of Chrome, about 3 a second. Shown here only, never saved."
)
SIGN_IN_TITLE: Final[str] = "Sign in in the Chrome window, then press Continue."
SIGN_IN_NOTE: Final[str] = (
    "The application does not see or keep what you type there, and nothing of the session "
    "is kept after the run. Reading pages behind a sign-in is subject to that site's terms: "
    "use it for your own account."
)
CONTINUE_TEXT: Final[str] = "Continue"
SIGN_IN_STAGE: Final[str] = "Waiting for you to sign in"
PICK_TITLE: Final[str] = "Click the part you want in the Chrome window."
PICK_NOTE: Final[str] = (
    "The element under the pointer is outlined; a click picks it. Nothing on the page is "
    "followed or pressed."
)
PICK_STAGE: Final[str] = "Waiting for your pick"
SIGN_IN_TEXT_WIDTH: Final[int] = 420
SIGN_IN_SPACING: Final[int] = 12
HTML_PLACEHOLDER: Final[str] = "The HTML of each downloaded page appears here, as plain text."
STAGE_WORDS: Final[Mapping[FrameStage, str]] = MappingProxyType(
    {
        FrameStage.LOADING: "Loading",
        FrameStage.SCROLLING: "Scrolling",
        FrameStage.MATCHED: "Matched",
    }
)
THUMB_SIZE: Final[QSize] = QSize(96, 60)
SEGMENTED_WIDTH: Final[int] = 200
URL_MIN_WIDTH: Final[int] = 120
PICTURE_MIN_HEIGHT: Final[int] = 240
STRIP_HEIGHT: Final[int] = 132
STRIP_NOTE_WIDTH: Final[int] = 260
MARGIN_X: Final[int] = 16
MARGIN_Y: Final[int] = 10
SPACING: Final[int] = 10
SEGMENT_MARGIN: Final[int] = 3
SEGMENT_SPACING: Final[int] = 4
THUMB_MARGIN: Final[int] = 5
THUMB_SPACING: Final[int] = 4


class PreviewPanel(QWidget):
    """Shows the live preview of a run: pictures of the hidden browser and the page's HTML.

    A Picture/HTML toggle switches between two views. The Picture view shows the newest
    picture scaled to fit while keeping its proportions, the page address and the stage
    the picture was taken at, a "Live" badge while pictures arrive during a run (taken
    away by ``end_run()`` and ``clear()``), and a strip with the last picture of
    each of the last ``MAX_PREVIEW_PAGES`` pages. Before the first picture it shows a hint
    that pictures need Chrome. The HTML view shows the newest page's HTML as plain text,
    never rendered, cut at ``MAX_HTML_PREVIEW_CHARS`` characters with a note.

    While a run waits for the user to sign in (``show_sign_in()``), the picture card shows,
    in place of the picture, a message saying to sign in in the Chrome window and a
    primary Continue button; ``clear()``, ``end_run()`` and the next picture take it away.
    While the user picks a part of a page in Chrome's window (``show_picking()``), the
    picture card shows in the same way a message saying to click the part wanted there,
    without a button; ``end_run()`` and ``clear()`` take it away.

    Memory stays bounded: one full picture, at most ``MAX_PREVIEW_PAGES`` thumbnails
    (only the latest per page number) and at most ``MAX_HTML_PREVIEW_CHARS`` characters.
    Child object names: ``pictureButton``, ``htmlButton``, ``previewPage``,
    ``previewUrl``, ``previewLive``, ``previewStage``, ``previewPicture``,
    ``previewThumb`` (with ``previewThumbPicture`` and ``previewThumbCaption``),
    ``previewHtml``, ``previewHtmlNote``, ``signInMessage`` (with ``signInTitle``,
    ``signInNote`` and ``continueButton``), ``pickMessage`` (with ``pickTitle`` and
    ``pickNote``).

    Attributes:
        continue_requested: Emitted when the user presses Continue on the sign-in message.
    """

    continue_requested = Signal()

    def __init__(self, parent: QWidget | None = None) -> None:
        """Build an empty preview showing the Picture view.

        Args:
            parent: Qt parent widget, or ``None``.
        """
        super().__init__(parent)
        self.setObjectName("previewPanel")
        self._picture: QPixmap = QPixmap()
        self._thumbs: Final[dict[int, tuple[str, QPixmap]]] = {}
        self._stack: Final[QStackedWidget] = QStackedWidget(self)
        self._views: Final[QButtonGroup] = QButtonGroup(self)
        self._page_label: Final[QLabel] = QLabel(self)
        self._url_label: Final[QLabel] = QLabel(self)
        self._live_label: Final[QLabel] = QLabel(LIVE_TEXT, self)
        self._stage_label: Final[QLabel] = QLabel(self)
        self._picture_label: Final[QLabel] = QLabel(HINT_TEXT, self)
        self._slots: Final[tuple[QFrame, ...]] = tuple(
            QFrame(self) for _ in range(MAX_PREVIEW_PAGES)
        )
        self._html_view: Final[QPlainTextEdit] = QPlainTextEdit(self)
        self._html_note: Final[QLabel] = QLabel(self)
        self._sign_in_box: Final[QWidget] = QWidget(self)
        self._pick_box: Final[QWidget] = QWidget(self)
        self._continue_button: Final[QPushButton] = QPushButton(CONTINUE_TEXT, self)
        self._build()
        self._picture_label.installEventFilter(self)
        self._views.idClicked.connect(self._stack.setCurrentIndex)
        self._continue_button.clicked.connect(self._request_continue)
        self.clear()

    def show_frame(self, frame: PreviewFrame) -> None:
        """Display a picture as soon as it arrives, with the "Live" badge.

        A picture whose bytes cannot be decoded is ignored.

        Args:
            frame: The picture and where and when it was taken.
        """
        picture = QPixmap()
        if not picture.loadFromData(frame.png):
            return
        self._hide_sign_in()
        self._picture = picture
        self._show_scaled_picture()
        self._remember_thumb(frame.page_number, frame.page_url, picture)
        self._refresh_strip(frame.page_number)
        self._page_label.setText(f"Page {frame.page_number}")
        self._url_label.setText(frame.page_url)
        self._url_label.setToolTip(frame.page_url)
        self._stage_label.setText(self._stage_text(frame))
        for label in (self._page_label, self._url_label, self._live_label, self._stage_label):
            label.setVisible(True)

    def show_page(self, page: FetchedPage) -> None:
        """Fill the HTML view with a page's HTML, cut at ``MAX_HTML_PREVIEW_CHARS``.

        Args:
            page: The downloaded page.
        """
        length = len(page.html)
        self._html_view.setPlainText(page.html[:MAX_HTML_PREVIEW_CHARS])
        if length > MAX_HTML_PREVIEW_CHARS:
            note = (
                f"Page {page.page_number}: {page.url}. Only the first "
                f"{MAX_HTML_PREVIEW_CHARS:,} of {length:,} characters are shown; "
                "the rest was cut."
            )
        else:
            characters = "1 character" if length == 1 else f"{length:,} characters"
            note = f"Page {page.page_number}: {page.url} ({characters})"
        self._html_note.setText(note)
        self._html_note.setVisible(True)

    def show_sign_in(self, url: str) -> None:
        """Show, in place of the picture, that the run waits for the user to sign in.

        The Picture view comes to the front, the address is shown in the toolbar, and the
        message offers a Continue button, which emits ``continue_requested``.

        Args:
            url: The address shown in Chrome's window for signing in.
        """
        self._show_message(self._sign_in_box, url, SIGN_IN_STAGE)
        self._continue_button.setEnabled(True)
        self._continue_button.setFocus()

    def show_picking(self, url: str) -> None:
        """Show, in place of the picture, that the user is picking a part of the page.

        The Picture view comes to the front, the address is shown in the toolbar, and the
        message says to click the part wanted in Chrome's window. ``end_run()`` takes it
        away when the pick ends.

        Args:
            url: The address of the page Chrome opens for picking.
        """
        self._show_message(self._pick_box, url, PICK_STAGE)

    def end_run(self) -> None:
        """Take the "Live" badge and any sign-in or picking message away: the run has ended.

        The last picture, its page, address and stage, the strip and the HTML stay on
        show until the next ``clear()``. A picture arriving afterwards shows the badge
        again.
        """
        self._live_label.setVisible(False)
        if not (self._sign_in_box.isHidden() and self._pick_box.isHidden()):
            self._hide_sign_in()
            self._stage_label.clear()

    def clear(self) -> None:
        """Empty the panel before a run: no picture, no thumbnails, no HTML, no message."""
        self._hide_sign_in()
        self._picture = QPixmap()
        self._picture_label.setText(HINT_TEXT)
        self._thumbs.clear()
        self._refresh_strip(0)
        for label in (self._page_label, self._url_label, self._stage_label):
            label.clear()
        for label in (self._page_label, self._url_label, self._live_label, self._stage_label):
            label.setVisible(False)
        self._url_label.setToolTip("")
        self._html_view.clear()
        self._html_note.clear()
        self._html_note.setVisible(False)

    def eventFilter(self, watched: QObject, event: QEvent) -> bool:  # noqa: N802 - Qt virtual override
        """Rescale the picture whenever its area changes size.

        Args:
            watched: The object the event is for.
            event: The event.

        Returns:
            Always ``False``, so the event is still delivered as usual.
        """
        if watched is self._picture_label and event.type() == QEvent.Type.Resize:
            self._show_scaled_picture()
        return super().eventFilter(watched, event)

    def _build(self) -> None:
        """Lay out the toolbar above the two stacked views."""
        self._stack.addWidget(self._build_picture_view())
        self._stack.addWidget(self._build_html_view())
        layout = QVBoxLayout(self)
        layout.setContentsMargins(MARGIN_X, MARGIN_Y, MARGIN_X, MARGIN_Y)
        layout.setSpacing(SPACING)
        layout.addLayout(self._build_toolbar())
        layout.addWidget(self._stack, 1)

    def _build_toolbar(self) -> QHBoxLayout:
        """Build the view toggle, page number, address, Live badge and stage."""
        segmented = QFrame(self)
        segmented.setProperty("role", "segmented")
        segmented.setFixedWidth(SEGMENTED_WIDTH)
        segments = QHBoxLayout(segmented)
        segments.setContentsMargins(SEGMENT_MARGIN, SEGMENT_MARGIN, SEGMENT_MARGIN, SEGMENT_MARGIN)
        segments.setSpacing(SEGMENT_SPACING)
        named = ((PICTURE_VIEW, PICTURE_TEXT, "pictureButton"), (HTML_VIEW, HTML_TEXT, "htmlButton"))
        for view, text, name in named:
            button = QPushButton(text, segmented)
            button.setObjectName(name)
            button.setProperty("role", "segment")
            button.setCheckable(True)
            button.setChecked(view == PICTURE_VIEW)
            self._views.addButton(button, view)
            segments.addWidget(button)
        self._page_label.setObjectName("previewPage")
        self._page_label.setProperty("role", "strong")
        self._url_label.setObjectName("previewUrl")
        self._url_label.setProperty("role", "mono")
        self._url_label.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        self._url_label.setMinimumWidth(URL_MIN_WIDTH)
        self._live_label.setObjectName("previewLive")
        self._live_label.setProperty("role", "pill")
        self._live_label.setProperty("tone", "ok")
        self._stage_label.setObjectName("previewStage")
        self._stage_label.setProperty("role", "muted")
        toolbar = QHBoxLayout()
        toolbar.setSpacing(SPACING)
        toolbar.addWidget(segmented)
        toolbar.addWidget(self._page_label)
        toolbar.addWidget(self._url_label, 1)
        toolbar.addWidget(self._live_label)
        toolbar.addWidget(self._stage_label)
        toolbar.addStretch(0)
        return toolbar

    def _build_picture_view(self) -> QWidget:
        """Build the picture card above the strip of thumbnails."""
        view = QWidget(self)
        card = QFrame(view)
        card.setProperty("role", "card")
        self._picture_label.setObjectName("previewPicture")
        self._picture_label.setProperty("role", "hint")
        self._picture_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._picture_label.setWordWrap(True)
        self._picture_label.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Ignored)
        self._picture_label.setMinimumHeight(PICTURE_MIN_HEIGHT)
        card_layout = QVBoxLayout(card)
        card_layout.setContentsMargins(1, 1, 1, 1)
        card_layout.addWidget(self._picture_label)
        card_layout.addWidget(self._build_sign_in(card))
        card_layout.addWidget(self._build_picking(card))
        layout = QVBoxLayout(view)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(SPACING)
        layout.addWidget(card, 1)
        layout.addLayout(self._build_strip(view))
        return view

    def _build_sign_in(self, card: QFrame) -> QWidget:
        """Build the sign-in message: a line, a smaller note and the Continue button."""
        self._sign_in_box.setParent(card)
        self._sign_in_box.setObjectName("signInMessage")
        title = QLabel(SIGN_IN_TITLE, self._sign_in_box)
        title.setObjectName("signInTitle")
        title.setProperty("role", "heading")
        note = QLabel(SIGN_IN_NOTE, self._sign_in_box)
        note.setObjectName("signInNote")
        note.setProperty("role", "muted")
        for label in (title, note):
            label.setWordWrap(True)
            label.setAlignment(Qt.AlignmentFlag.AlignCenter)
            label.setFixedWidth(SIGN_IN_TEXT_WIDTH)
        self._continue_button.setParent(self._sign_in_box)
        self._continue_button.setObjectName("continueButton")
        self._continue_button.setProperty("role", "primary")
        centre = Qt.AlignmentFlag.AlignHCenter
        column = QVBoxLayout(self._sign_in_box)
        column.setSpacing(SIGN_IN_SPACING)
        column.addStretch(1)
        column.addLayout(self._centred(title))
        column.addLayout(self._centred(note))
        column.addSpacing(SIGN_IN_SPACING)
        column.addWidget(self._continue_button, 0, centre)
        column.addStretch(1)
        self._sign_in_box.setVisible(False)
        return self._sign_in_box

    def _build_picking(self, card: QFrame) -> QWidget:
        """Build the picking message: a line and a smaller note, with no button."""
        self._pick_box.setParent(card)
        self._pick_box.setObjectName("pickMessage")
        title = QLabel(PICK_TITLE, self._pick_box)
        title.setObjectName("pickTitle")
        title.setProperty("role", "heading")
        note = QLabel(PICK_NOTE, self._pick_box)
        note.setObjectName("pickNote")
        note.setProperty("role", "muted")
        for label in (title, note):
            label.setWordWrap(True)
            label.setAlignment(Qt.AlignmentFlag.AlignCenter)
            label.setFixedWidth(SIGN_IN_TEXT_WIDTH)
        column = QVBoxLayout(self._pick_box)
        column.setSpacing(SIGN_IN_SPACING)
        column.addStretch(1)
        column.addLayout(self._centred(title))
        column.addLayout(self._centred(note))
        column.addStretch(1)
        self._pick_box.setVisible(False)
        return self._pick_box

    def _show_message(self, box: QWidget, url: str, stage: str) -> None:
        """Bring the Picture view to the front with one message box in place of the picture."""
        self._hide_sign_in()
        button = self._views.button(PICTURE_VIEW)
        assert button is not None, "both view buttons are added in _build_toolbar"
        button.setChecked(True)
        self._stack.setCurrentIndex(PICTURE_VIEW)
        self._picture_label.setVisible(False)
        box.setVisible(True)
        self._page_label.setVisible(False)
        self._url_label.setText(url)
        self._url_label.setToolTip(url)
        self._stage_label.setText(stage)
        for label in (self._url_label, self._stage_label):
            label.setVisible(True)

    def _centred(self, label: QLabel) -> QHBoxLayout:
        """Centre a wrapped label of fixed width in a row of its own.

        A label added to a column with an alignment is given the height of its unwrapped
        text and loses its last lines; between two stretches it gets the height its
        width needs.
        """
        row = QHBoxLayout()
        row.addStretch(1)
        row.addWidget(label)
        row.addStretch(1)
        return row

    def _hide_sign_in(self) -> None:
        """Put the picture back in place of the sign-in or the picking message."""
        self._sign_in_box.setVisible(False)
        self._pick_box.setVisible(False)
        self._picture_label.setVisible(True)

    def _request_continue(self) -> None:
        """Pass the press of Continue on, once: the button is disabled until shown again."""
        self._continue_button.setEnabled(False)
        self.continue_requested.emit()

    def _build_strip(self, view: QWidget) -> QHBoxLayout:
        """Build the "Pages so far" row: a title, the thumbnail slots and a note."""
        title = QLabel(STRIP_TITLE, view)
        title.setProperty("role", "field-label")
        content = QWidget(view)
        slots_layout = QHBoxLayout(content)
        slots_layout.setContentsMargins(0, 0, 0, 0)
        slots_layout.setSpacing(SPACING)
        for slot in self._slots:
            self._build_slot(slot)
            slots_layout.addWidget(slot, 0, Qt.AlignmentFlag.AlignTop)
        slots_layout.addStretch(1)
        area = QScrollArea(view)
        area.setFrameShape(QFrame.Shape.NoFrame)
        area.setWidgetResizable(True)
        area.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        area.setFixedHeight(STRIP_HEIGHT)
        area.setWidget(content)
        note = QLabel(STRIP_NOTE, view)
        note.setProperty("role", "muted")
        note.setWordWrap(True)
        note.setFixedWidth(STRIP_NOTE_WIDTH)
        strip = QHBoxLayout()
        strip.setSpacing(SPACING)
        strip.addWidget(title)
        strip.addWidget(area, 1)
        strip.addWidget(note)
        return strip

    @staticmethod
    def _build_slot(slot: QFrame) -> None:
        """Give one thumbnail slot its picture and caption, hidden until used."""
        slot.setObjectName("previewThumb")
        slot.setProperty("role", "thumb")
        slot.setProperty("current", False)
        picture = QLabel(slot)
        picture.setObjectName("previewThumbPicture")
        picture.setProperty("role", "thumb-picture")
        picture.setFixedSize(THUMB_SIZE)
        picture.setAlignment(Qt.AlignmentFlag.AlignCenter)
        caption = QLabel(slot)
        caption.setObjectName("previewThumbCaption")
        caption.setProperty("role", "muted")
        layout = QVBoxLayout(slot)
        layout.setContentsMargins(THUMB_MARGIN, THUMB_MARGIN, THUMB_MARGIN, THUMB_MARGIN)
        layout.setSpacing(THUMB_SPACING)
        layout.addWidget(picture)
        layout.addWidget(caption)
        slot.setVisible(False)

    def _build_html_view(self) -> QWidget:
        """Build the note above the read-only plain-text HTML view."""
        view = QWidget(self)
        self._html_note.setObjectName("previewHtmlNote")
        self._html_note.setProperty("role", "muted")
        self._html_note.setWordWrap(True)
        self._html_view.setObjectName("previewHtml")
        self._html_view.setProperty("role", "mono")
        self._html_view.setReadOnly(True)
        self._html_view.setUndoRedoEnabled(False)
        self._html_view.setPlaceholderText(HTML_PLACEHOLDER)
        layout = QVBoxLayout(view)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(SPACING)
        layout.addWidget(self._html_note)
        layout.addWidget(self._html_view, 1)
        return view

    def _show_scaled_picture(self) -> None:
        """Fit the newest picture into its area, keeping its proportions."""
        if self._picture.isNull():
            return
        area = self._picture_label.contentsRect().size()
        if area.isEmpty():
            return
        self._picture_label.setPixmap(
            self._picture.scaled(
                area,
                Qt.AspectRatioMode.KeepAspectRatio,
                Qt.TransformationMode.SmoothTransformation,
            )
        )

    def _remember_thumb(self, page_number: int, page_url: str, picture: QPixmap) -> None:
        """Keep a small copy of the picture as its page's latest, dropping the oldest page."""
        if page_number not in self._thumbs and len(self._thumbs) >= MAX_PREVIEW_PAGES:
            oldest = min(self._thumbs)
            if page_number < oldest:
                return
            del self._thumbs[oldest]
        thumb = picture.scaled(
            THUMB_SIZE, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation
        )
        self._thumbs[page_number] = (page_url, thumb)

    def _refresh_strip(self, current_page: int) -> None:
        """Show the kept thumbnails in page order and mark the current page."""
        pages = sorted(self._thumbs)
        for index, slot in enumerate(self._slots):
            used = index < len(pages)
            page_number = pages[index] if used else 0
            self._fill_slot(slot, page_number, page_number == current_page and used)
            slot.setVisible(used)

    def _fill_slot(self, slot: QFrame, page_number: int, current: bool) -> None:
        """Put one page's thumbnail and caption into a slot, or empty it for page 0."""
        picture = slot.findChild(QLabel, "previewThumbPicture")
        caption = slot.findChild(QLabel, "previewThumbCaption")
        assert picture is not None and caption is not None, "slots are built in _build_slot"
        page_url, thumb = self._thumbs.get(page_number, ("", QPixmap()))
        picture.setPixmap(thumb)
        caption.setText(f"Page {page_number}" if page_number else "")
        slot.setToolTip(page_url)
        if slot.property("current") != current:
            slot.setProperty("current", current)
            slot.style().unpolish(slot)
            slot.style().polish(slot)

    @staticmethod
    def _stage_text(frame: PreviewFrame) -> str:
        """Word for the stage, with the matched count once elements are outlined."""
        word = STAGE_WORDS[frame.stage]
        if frame.stage is not FrameStage.MATCHED:
            return word
        items = "1 item" if frame.matched_count == 1 else f"{frame.matched_count} items"
        return f"{word} {items}"

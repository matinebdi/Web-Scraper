from pathlib import Path
from typing import Final

import pytest
from PySide6.QtCore import QObject, Qt
from PySide6.QtGui import QColor, QImage
from PySide6.QtWidgets import (
    QApplication,
    QFrame,
    QLabel,
    QPlainTextEdit,
    QPushButton,
    QWidget,
)
from PySide6.QtTest import QTest
from pytestqt.qtbot import QtBot

from scrapelab.core.limits import MAX_HTML_PREVIEW_CHARS, MAX_PREVIEW_PAGES
from scrapelab.core.models import FetchedPage, FrameStage, PreviewFrame
from scrapelab.ui.panels.preview_panel import PICK_NOTE, PICK_TITLE, PreviewPanel

SIGN_IN_URL: Final[str] = "https://books.example.com/account/orders"
PICK_URL: Final[str] = "https://books.example.com/catalogue/page-1.html"
SETTLE_MS: Final[int] = 100
PAGE_URL: Final[str] = "https://books.example.com/page-{}.html"
PICTURE_WIDTH: Final[int] = 64
PICTURE_HEIGHT: Final[int] = 40
PICTURE_FILE_NAME: Final[str] = "frame.png"
RATIO_TOLERANCE: Final[float] = 0.05
WIDE_SIZE: Final[tuple[int, int]] = (900, 600)
TALL_SIZE: Final[tuple[int, int]] = (420, 760)


@pytest.fixture
def png(qapp: QApplication, tmp_path: Path) -> bytes:
    """Make a small real PNG picture, 64 by 40 pixels, so its proportions are 1.6.

    Args:
        qapp: The test session's application, so Qt's image support is ready.
        tmp_path: A fresh folder for this test; the file's suffix chooses PNG.

    Returns:
        The encoded picture.
    """
    image = QImage(PICTURE_WIDTH, PICTURE_HEIGHT, QImage.Format.Format_RGB32)
    image.fill(QColor(Qt.GlobalColor.darkCyan))
    path = tmp_path / PICTURE_FILE_NAME
    assert image.save(str(path))
    return path.read_bytes()


@pytest.fixture
def preview(qtbot: QtBot) -> PreviewPanel:
    """Hand a test an empty preview panel that is closed after the test.

    Args:
        qtbot: pytest-qt's helper, which owns the widget.

    Returns:
        A new, empty preview panel.
    """
    panel = PreviewPanel()
    qtbot.addWidget(panel)
    return panel


class TestPreviewPanelPictures:
    """Checks the newest picture, its labels and the strip of earlier pages."""

    def test_hint_is_shown_before_any_picture(self, preview: PreviewPanel) -> None:
        """Before the first frame the panel says pictures need Chrome, and where to choose it."""
        picture = self._label(preview, "previewPicture")
        assert "loaded with Chrome" in picture.text()
        assert "“How to load pages”" in picture.text()
        assert "“Chrome, shown here”" in picture.text()
        assert "Load pages with Chrome" not in picture.text()
        assert picture.pixmap().isNull()
        assert not self._label(preview, "previewLive").isVisibleTo(preview)
        assert self._visible_captions(preview) == []

    def test_frame_shows_live_badge_stage_and_address(
        self, preview: PreviewPanel, png: bytes
    ) -> None:
        """A frame shows its picture, the Live badge, its page, address and stage."""
        preview.show_frame(self._frame(2, png, FrameStage.LOADING))
        assert self._label(preview, "previewLive").isVisibleTo(preview)
        assert "Live" in self._label(preview, "previewLive").text()
        assert self._label(preview, "previewPage").text() == "Page 2"
        assert self._label(preview, "previewUrl").text() == PAGE_URL.format(2)
        assert self._label(preview, "previewStage").text() == "Loading"
        preview.show_frame(self._frame(2, png, FrameStage.SCROLLING))
        assert self._label(preview, "previewStage").text() == "Scrolling"

    @pytest.mark.parametrize(("count", "words"), [(1, "Matched 1 item"), (20, "Matched 20 items")])
    def test_matched_stage_names_the_count(
        self, preview: PreviewPanel, png: bytes, count: int, words: str
    ) -> None:
        """Once elements are outlined, the stage says how many."""
        preview.show_frame(self._frame(1, png, FrameStage.MATCHED, count))
        assert self._label(preview, "previewStage").text() == words

    def test_picture_fits_and_keeps_its_proportions_after_a_resize(
        self, preview: PreviewPanel, png: bytes, qtbot: QtBot
    ) -> None:
        """The picture fills its area without stretching, also when the panel changes size."""
        preview.resize(*WIDE_SIZE)
        preview.show()
        qtbot.waitExposed(preview)
        preview.show_frame(self._frame(1, png, FrameStage.LOADING))
        self._assert_fitted(preview)
        wide_width = self._label(preview, "previewPicture").pixmap().width()
        preview.resize(*TALL_SIZE)
        QApplication.processEvents()
        self._assert_fitted(preview)
        assert self._label(preview, "previewPicture").pixmap().width() < wide_width

    def test_undecodable_frame_is_ignored(self, preview: PreviewPanel, png: bytes) -> None:
        """Bytes that are not a picture change nothing and raise nothing."""
        preview.show_frame(self._frame(1, png, FrameStage.LOADING))
        preview.show_frame(self._frame(2, b"not a picture", FrameStage.LOADING))
        assert self._label(preview, "previewPage").text() == "Page 1"
        assert self._visible_captions(preview) == ["Page 1"]

    def test_strip_keeps_the_last_pages_only(self, preview: PreviewPanel, png: bytes) -> None:
        """With more pages than ``MAX_PREVIEW_PAGES``, the oldest pages leave the strip."""
        extra = 3
        last = MAX_PREVIEW_PAGES + extra
        for page_number in range(1, last + 1):
            preview.show_frame(self._frame(page_number, png, FrameStage.LOADING))
        expected = [f"Page {number}" for number in range(extra + 1, last + 1)]
        assert self._visible_captions(preview) == expected

    def test_strip_keeps_one_picture_per_page(self, preview: PreviewPanel, png: bytes) -> None:
        """Several frames of one page take one place in the strip, marked as current."""
        for stage in (FrameStage.LOADING, FrameStage.SCROLLING, FrameStage.MATCHED):
            preview.show_frame(self._frame(1, png, stage))
        preview.show_frame(self._frame(2, png, FrameStage.LOADING))
        assert self._visible_captions(preview) == ["Page 1", "Page 2"]
        current = [s.property("current") for s in self._visible_slots(preview)]
        assert current == [False, True]

    def test_end_of_run_takes_the_live_badge_away(
        self, preview: PreviewPanel, png: bytes
    ) -> None:
        """When the run ends the badge goes; the last picture, page and strip stay."""
        preview.show_frame(self._frame(2, png, FrameStage.MATCHED, 3))
        preview.end_run()
        assert not self._label(preview, "previewLive").isVisibleTo(preview)
        assert not self._label(preview, "previewPicture").pixmap().isNull()
        assert self._label(preview, "previewPage").text() == "Page 2"
        assert self._label(preview, "previewPage").isVisibleTo(preview)
        assert self._visible_captions(preview) == ["Page 2"]

    def test_end_of_run_without_pictures_keeps_the_hint(self, preview: PreviewPanel) -> None:
        """A run that sent no picture ends with the hint and still no badge."""
        preview.end_run()
        assert "loaded with Chrome" in self._label(preview, "previewPicture").text()
        assert not self._label(preview, "previewLive").isVisibleTo(preview)

    def test_new_picture_after_the_end_shows_the_badge_again(
        self, preview: PreviewPanel, png: bytes
    ) -> None:
        """The badge comes back with the first picture of the next run."""
        preview.show_frame(self._frame(1, png, FrameStage.LOADING))
        preview.end_run()
        preview.clear()
        preview.show_frame(self._frame(1, png, FrameStage.LOADING))
        assert self._label(preview, "previewLive").isVisibleTo(preview)

    def test_clear_returns_to_the_hint(self, preview: PreviewPanel, png: bytes) -> None:
        """Clearing removes the picture, the badge and the strip."""
        preview.show_frame(self._frame(1, png, FrameStage.LOADING))
        preview.clear()
        picture = self._label(preview, "previewPicture")
        assert picture.pixmap().isNull()
        assert "loaded with Chrome" in picture.text()
        assert not self._label(preview, "previewLive").isVisibleTo(preview)
        assert self._visible_captions(preview) == []

    def _assert_fitted(self, preview: PreviewPanel) -> None:
        """Check the shown picture fits its area and has the source's proportions."""
        picture = self._label(preview, "previewPicture")
        shown = picture.pixmap()
        area = picture.contentsRect().size()
        assert not shown.isNull()
        assert shown.width() <= area.width() and shown.height() <= area.height()
        assert shown.width() == area.width() or shown.height() == area.height()
        ratio = shown.width() / shown.height()
        assert abs(ratio - PICTURE_WIDTH / PICTURE_HEIGHT) < RATIO_TOLERANCE

    @staticmethod
    def _frame(
        page_number: int, png: bytes, stage: FrameStage, matched_count: int = 0
    ) -> PreviewFrame:
        """A frame of one page at one stage."""
        url = PAGE_URL.format(page_number)
        return PreviewFrame(url, page_number, stage, png, matched_count)

    @staticmethod
    def _label(preview: PreviewPanel, name: str) -> QLabel:
        """One of the panel's labels, by object name."""
        label = preview.findChild(QLabel, name)
        assert label is not None
        return label

    @staticmethod
    def _visible_slots(preview: PreviewPanel) -> list[QFrame]:
        """The thumbnail slots in use, left to right."""
        slots = preview.findChildren(QFrame, "previewThumb")
        return [slot for slot in slots if slot.isVisibleTo(preview)]

    def _visible_captions(self, preview: PreviewPanel) -> list[str]:
        """Captions of the thumbnails in use, left to right."""
        captions: list[str] = []
        for slot in self._visible_slots(preview):
            caption = slot.findChild(QLabel, "previewThumbCaption")
            assert caption is not None
            captions.append(caption.text())
        return captions


class TestPreviewPanelHtml:
    """Checks the HTML view and the Picture/HTML toggle."""

    def test_toggle_switches_between_the_views(self, preview: PreviewPanel) -> None:
        """The Picture view is first; HTML shows the text view, Picture switches back."""
        html_view = self._html_view(preview)
        assert not html_view.isVisibleTo(preview)
        QTest.mouseClick(self._button(preview, "htmlButton"), Qt.MouseButton.LeftButton)
        assert html_view.isVisibleTo(preview)
        QTest.mouseClick(self._button(preview, "pictureButton"), Qt.MouseButton.LeftButton)
        assert not html_view.isVisibleTo(preview)

    def test_html_is_shown_as_plain_text(self, preview: PreviewPanel) -> None:
        """Markup and scripts are shown as typed, never rendered or run."""
        html = '<html><body><script>alert("x")</script><b>bold</b></body></html>'
        preview.show_page(FetchedPage(PAGE_URL.format(1), 200, html, 1))
        assert self._html_view(preview).toPlainText() == html
        note = self._note(preview).text()
        assert PAGE_URL.format(1) in note
        assert "cut" not in note

    @pytest.mark.parametrize(("html", "count"), [("a", "(1 character)"), ("ab", "(2 characters)")])
    def test_note_counts_characters_in_words(
        self, preview: PreviewPanel, html: str, count: str
    ) -> None:
        """The note names the length in the singular for one character, the plural above."""
        preview.show_page(FetchedPage(PAGE_URL.format(1), 200, html, 1))
        assert self._note(preview).text().endswith(count)

    def test_long_html_is_cut_with_a_note(self, preview: PreviewPanel) -> None:
        """HTML longer than ``MAX_HTML_PREVIEW_CHARS`` is cut, and the note says so."""
        html = "a" * (MAX_HTML_PREVIEW_CHARS + 10)
        preview.show_page(FetchedPage(PAGE_URL.format(1), 200, html, 1))
        assert len(self._html_view(preview).toPlainText()) == MAX_HTML_PREVIEW_CHARS
        assert "cut" in self._note(preview).text()

    def test_clear_empties_the_html_view(self, preview: PreviewPanel) -> None:
        """Clearing removes the HTML and its note."""
        preview.show_page(FetchedPage(PAGE_URL.format(1), 200, "<p>x</p>", 1))
        preview.clear()
        assert self._html_view(preview).toPlainText() == ""
        assert not self._note(preview).isVisibleTo(preview)

    @staticmethod
    def _html_view(preview: PreviewPanel) -> QPlainTextEdit:
        """The panel's HTML text view."""
        view = preview.findChild(QPlainTextEdit, "previewHtml")
        assert view is not None
        return view

    @staticmethod
    def _note(preview: PreviewPanel) -> QLabel:
        """The note above the HTML view."""
        note = preview.findChild(QLabel, "previewHtmlNote")
        assert note is not None
        return note

    @staticmethod
    def _button(preview: PreviewPanel, name: str) -> QPushButton:
        """One of the two view buttons, by object name."""
        button = preview.findChild(QPushButton, name)
        assert button is not None
        return button


class TestPreviewPanelSignIn:
    """Checks the message that asks the user to sign in, and its Continue button."""

    def test_message_takes_the_place_of_the_picture(self, preview: PreviewPanel) -> None:
        """The message says what to do, what is kept, and offers Continue."""
        preview.show_sign_in(SIGN_IN_URL)
        message = preview.findChild(QWidget, "signInMessage")
        assert message is not None and message.isVisibleTo(preview)
        assert not self._label(preview, "previewPicture").isVisibleTo(preview)
        assert self._label(preview, "signInTitle").text() == (
            "Sign in in the Chrome window, then press Continue."
        )
        assert self._label(preview, "signInNote").text() == (
            "The application does not see or keep what you type there, and nothing of the "
            "session is kept after the run. Reading pages behind a sign-in is subject to that "
            "site's terms: use it for your own account."
        )
        assert self._label(preview, "previewUrl").text() == SIGN_IN_URL
        button = self._continue(preview)
        assert button.text() == "Continue"
        assert button.property("role") == "primary"

    def test_continue_emits_once(self, preview: PreviewPanel) -> None:
        """Pressing Continue tells the window once; the button then waits for the run."""
        preview.show_sign_in(SIGN_IN_URL)
        recorder = ContinueRecorder()
        preview.continue_requested.connect(recorder.on_continue)
        self._continue(preview).click()
        self._continue(preview).click()
        assert recorder.count == 1

    @pytest.mark.parametrize("ending", ["clear", "end_run", "frame"])
    def test_message_goes_away(self, preview: PreviewPanel, png: bytes, ending: str) -> None:
        """Clearing, the run's end and the first picture take the message away."""
        preview.show_sign_in(SIGN_IN_URL)
        if ending == "clear":
            preview.clear()
        elif ending == "end_run":
            preview.end_run()
        else:
            preview.show_frame(TestPreviewPanelPictures._frame(1, png, FrameStage.LOADING))
        message = preview.findChild(QWidget, "signInMessage")
        assert message is not None and not message.isVisibleTo(preview)
        assert self._label(preview, "previewPicture").isVisibleTo(preview)

    @staticmethod
    def _label(preview: PreviewPanel, name: str) -> QLabel:
        """One of the panel's labels, by object name."""
        label = preview.findChild(QLabel, name)
        assert label is not None, name
        return label

    @staticmethod
    def _continue(preview: PreviewPanel) -> QPushButton:
        """The Continue button of the sign-in message."""
        button = preview.findChild(QPushButton, "continueButton")
        assert button is not None
        return button


class ContinueRecorder(QObject):
    """Counts how often Continue was passed on.

    Attributes:
        count: How many times ``continue_requested`` arrived.
    """

    def __init__(self) -> None:
        """Start at zero."""
        super().__init__()
        self.count = 0

    def on_continue(self) -> None:
        """Count one press."""
        self.count += 1


class TestPreviewPanelPicking:
    """Checks the picking message: its words, its place, its wrapping and its end."""

    def test_message_takes_the_place_of_the_picture(self, preview: PreviewPanel) -> None:
        """The message replaces the picture, names the address, and has no button."""
        preview.show_picking(PICK_URL)
        message = preview.findChild(QWidget, "pickMessage")
        assert message is not None and message.isVisibleTo(preview)
        assert not self._label(preview, "previewPicture").isVisibleTo(preview)
        assert self._label(preview, "pickTitle").text() == PICK_TITLE
        assert self._label(preview, "pickNote").text() == PICK_NOTE
        assert self._label(preview, "previewUrl").text() == PICK_URL
        assert message.findChildren(QPushButton) == []
        sign_in = preview.findChild(QWidget, "signInMessage")
        assert sign_in is not None and not sign_in.isVisibleTo(preview)

    def test_wrapped_lines_get_the_height_they_need(
        self, preview: PreviewPanel, qtbot: QtBot
    ) -> None:
        """Shown in a window, each wrapped label is as tall as its wrapped text."""
        preview.resize(*WIDE_SIZE)
        preview.show()
        qtbot.waitExposed(preview)
        preview.show_picking(PICK_URL)
        qtbot.wait(SETTLE_MS)
        for name in ("pickTitle", "pickNote"):
            label = self._label(preview, name)
            assert label.wordWrap()
            assert label.height() >= label.heightForWidth(label.width()), name

    @pytest.mark.parametrize("ending", ["clear", "end_run", "sign_in"])
    def test_message_goes_away(self, preview: PreviewPanel, ending: str) -> None:
        """Clearing, the end of the pick and a sign-in message take the message away."""
        preview.show_picking(PICK_URL)
        if ending == "clear":
            preview.clear()
        elif ending == "end_run":
            preview.end_run()
            assert self._label(preview, "previewStage").text() == ""
        else:
            preview.show_sign_in(SIGN_IN_URL)
        message = preview.findChild(QWidget, "pickMessage")
        assert message is not None and not message.isVisibleTo(preview)

    @staticmethod
    def _label(preview: PreviewPanel, name: str) -> QLabel:
        """One of the panel's labels, by object name."""
        label = preview.findChild(QLabel, name)
        assert label is not None, name
        return label

import re
from typing import Final

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import QHBoxLayout, QLabel, QLineEdit, QPushButton, QVBoxLayout, QWidget

from scrapelab.core.limits import MAX_URL_LENGTH
from scrapelab.core.models import RobotsVerdict

ADDRESS_LABEL: Final[str] = "Page address"
ADDRESS_PLACEHOLDER: Final[str] = "https://example.com/page.html"
ANALYSE_TEXT: Final[str] = "Analyse"
ALLOWED_TEXT: Final[str] = "✓  robots.txt allows this page"
BLOCKED_TEXT: Final[str] = "✕  robots.txt blocks this page"
NO_RULE_TEXT: Final[str] = "No rule in robots.txt covers this page."
TONE_OK: Final[str] = "ok"
TONE_BAD: Final[str] = "bad"
MARGIN_X: Final[int] = 16
MARGIN_Y: Final[int] = 12
SPACING: Final[int] = 12
LABEL_SPACING: Final[int] = 4
# A scheme is letters, digits, "+", "." or "-" before a colon; a colon followed by a digit
# starts a port instead (``localhost:8000``), so that address has no scheme.
SCHEME_PATTERN: Final[re.Pattern[str]] = re.compile(r"([A-Za-z][A-Za-z0-9+.\-]*):(?!\d)")
WEB_SCHEMES: Final[frozenset[str]] = frozenset({"http", "https"})
DEFAULT_SCHEME: Final[str] = "https"
NO_ADDRESS_MESSAGE: Final[str] = "Type the address of a page first."
SCHEME_MESSAGE: Final[str] = (
    "Web Scraper only reads web pages, and “{scheme}:” addresses are not web pages. Type "
    "an address that starts with http:// or https://, or leave that part out."
)
TOO_LONG_MESSAGE: Final[str] = f"The address is longer than {MAX_URL_LENGTH} characters."


class UrlBar(QWidget):
    """Holds the page address field, the Analyse button and the robots.txt chip.

    Pressing Enter in the field or clicking Analyse asks for the address to be analysed,
    blank or not, so the receiver can tell the user what is missing. While a run is going
    (``set_running``) Analyse is disabled and Enter does nothing; the field can still be
    edited. The chip stays hidden until a verdict is shown.

    Attributes:
        analyse_requested: Emitted with the trimmed address, possibly empty, when the user
            asks to analyse it.
    """

    analyse_requested = Signal(str)

    def __init__(self, parent: QWidget | None = None) -> None:
        """Build the address bar.

        Args:
            parent: Qt parent widget, or ``None``.
        """
        super().__init__(parent)
        self.setObjectName("urlBar")
        self.setProperty("role", "bar")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self._field: Final[QLineEdit] = QLineEdit(self)
        self._button: Final[QPushButton] = QPushButton(ANALYSE_TEXT, self)
        self._chip: Final[QLabel] = QLabel(self)
        self._running: bool = False
        self._build()
        self._field.returnPressed.connect(self._request_analysis)
        self._button.clicked.connect(self._request_analysis)

    def url(self) -> str:
        """Give the address as typed.

        Returns:
            The field's text without surrounding whitespace; empty when blank.
        """
        return self._field.text().strip()

    def set_url(self, url: str) -> None:
        """Fill the address field.

        Args:
            url: The address to show; surrounding whitespace is removed.

        Raises:
            ValueError: If the address is longer than ``MAX_URL_LENGTH`` characters.
        """
        if len(url) > MAX_URL_LENGTH:
            raise ValueError(f"address is longer than {MAX_URL_LENGTH} characters")
        self._field.setText(url.strip())

    @staticmethod
    def completed(address: str) -> str:
        """Give a typed address as a run needs it, with ``https://`` added if no scheme is named.

        ``example.com/page`` becomes ``https://example.com/page`` and ``//example.com``
        becomes ``https://example.com``; an address that starts with ``http:`` or
        ``https:`` (in any case) is kept as it is.

        Args:
            address: The address as typed; surrounding whitespace is removed.

        Returns:
            The address, starting with ``http:`` or ``https:``.

        Raises:
            ValueError: With one sentence for the user when the address is blank, names
                another scheme (such as ``ftp:`` or ``mailto:``), or is longer than
                ``MAX_URL_LENGTH`` characters once completed.
        """
        text = address.strip()
        if not text:
            raise ValueError(NO_ADDRESS_MESSAGE)
        match = SCHEME_PATTERN.match(text)
        if match is None:
            separator = ":" if text.startswith("//") else "://"
            text = f"{DEFAULT_SCHEME}{separator}{text}"
        elif match.group(1).lower() not in WEB_SCHEMES:
            raise ValueError(SCHEME_MESSAGE.format(scheme=match.group(1)))
        if len(text) > MAX_URL_LENGTH:
            raise ValueError(TOO_LONG_MESSAGE)
        return text

    def set_running(self, running: bool) -> None:
        """Disable Analyse and the Enter key while a run is going, enable them after.

        Args:
            running: Whether a run is going on.
        """
        self._running = running
        self._button.setEnabled(not running)

    def focus_address(self) -> None:
        """Put the keyboard focus in the address field with its whole text selected."""
        self._field.setFocus(Qt.FocusReason.OtherFocusReason)
        self._field.selectAll()

    def show_verdict(self, verdict: RobotsVerdict) -> None:
        """Colour and word the robots.txt chip for a verdict.

        An allowed address gets a green chip, a blocked one a red chip. The tooltip
        names the robots.txt that was read and the rule that decided.

        Args:
            verdict: The answer robots.txt gave for the address.
        """
        self._chip.setText(ALLOWED_TEXT if verdict.allowed else BLOCKED_TEXT)
        self._chip.setProperty("tone", TONE_OK if verdict.allowed else TONE_BAD)
        rule = verdict.rule.strip() or NO_RULE_TEXT
        self._chip.setToolTip(f"{verdict.robots_url}\n\n{rule}")
        self._chip.setVisible(True)
        self._chip.style().unpolish(self._chip)
        self._chip.style().polish(self._chip)

    def clear_verdict(self) -> None:
        """Hide the robots.txt chip."""
        self._chip.setVisible(False)
        self._chip.clear()
        self._chip.setToolTip("")

    def _build(self) -> None:
        """Lay out the label, the field, the button and the chip in one row."""
        label = QLabel(ADDRESS_LABEL, self)
        label.setProperty("role", "field-label")
        label.setBuddy(self._field)
        self._field.setObjectName("urlField")
        self._field.setProperty("role", "mono")
        self._field.setPlaceholderText(ADDRESS_PLACEHOLDER)
        self._field.setMaxLength(MAX_URL_LENGTH)
        self._field.setClearButtonEnabled(True)
        self._button.setObjectName("analyseButton")
        self._button.setProperty("role", "primary")
        self._chip.setObjectName("robotsChip")
        self._chip.setProperty("role", "chip")
        self._chip.setProperty("tone", TONE_OK)
        self._chip.setVisible(False)
        column = QVBoxLayout()
        column.setContentsMargins(0, 0, 0, 0)
        column.setSpacing(LABEL_SPACING)
        column.addWidget(label)
        column.addWidget(self._field)
        row = QHBoxLayout(self)
        row.setContentsMargins(MARGIN_X, MARGIN_Y, MARGIN_X, MARGIN_Y)
        row.setSpacing(SPACING)
        row.addLayout(column, 1)
        row.addWidget(self._button, 0, Qt.AlignmentFlag.AlignBottom)
        row.addWidget(self._chip, 0, Qt.AlignmentFlag.AlignBottom)

    def _request_analysis(self) -> None:
        """Announce the address, blank or not, unless a run is going."""
        if not self._running:
            self.analyse_requested.emit(self.url())

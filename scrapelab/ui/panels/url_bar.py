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


class UrlBar(QWidget):
    """Holds the page address field, the Analyse button and the robots.txt chip.

    Pressing Enter in the field or clicking Analyse asks for the address to be analysed,
    but only when the field is not blank. The chip stays hidden until a verdict is shown.

    Attributes:
        analyse_requested: Emitted with the trimmed address when the user asks to
            analyse it.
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
        """Announce the address, unless the field is blank."""
        address = self.url()
        if address:
            self.analyse_requested.emit(address)

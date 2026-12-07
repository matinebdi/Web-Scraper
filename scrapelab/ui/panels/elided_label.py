from PySide6.QtCore import QSize, Qt
from PySide6.QtGui import QResizeEvent
from PySide6.QtWidgets import QLabel, QSizePolicy, QWidget


class ElidedLabel(QLabel):
    """A one-line label that shortens its text with "…" to the width it is given.

    It asks for the width of its whole text, but can be squeezed down to nothing, so a
    long text never makes its window wider; the text is shortened again on every resize.
    The tooltip always holds the whole text. Set the text with ``set_full_text``, not
    with ``setText``, which would show a text that is never shortened.
    """

    def __init__(self, parent: QWidget | None = None) -> None:
        """Create an empty label.

        Args:
            parent: Qt parent widget, or ``None``.
        """
        super().__init__(parent)
        self._full_text: str = ""
        self.setWordWrap(False)
        self.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Preferred)

    @property
    def full_text(self) -> str:
        """The whole text, as given to ``set_full_text``."""
        return self._full_text

    def set_full_text(self, text: str) -> None:
        """Show a text, shortened to the label's width, with the whole of it as tooltip.

        Args:
            text: The text; line breaks are shown as spaces. Empty clears the label.
        """
        self._full_text = " ".join(text.splitlines())
        self.setToolTip(self._full_text)
        self._elide()
        self.updateGeometry()

    def sizeHint(self) -> QSize:  # noqa: N802 - Qt virtual override
        """The size that shows the whole text on one line.

        Returns:
            The width of the whole text plus the margins, and the height of one line.
        """
        margins = self.contentsMargins()
        width = self.fontMetrics().horizontalAdvance(self._full_text)
        height = super().sizeHint().height()
        return QSize(width + margins.left() + margins.right(), height)

    def minimumSizeHint(self) -> QSize:  # noqa: N802 - Qt virtual override
        """The smallest size: no width at all, so the label never widens its window.

        Returns:
            Zero width and the height of one line.
        """
        return QSize(0, super().minimumSizeHint().height())

    def resizeEvent(self, event: QResizeEvent) -> None:  # noqa: N802 - Qt virtual override
        """Shorten the text again for the new width.

        Args:
            event: Qt's resize event.
        """
        super().resizeEvent(event)
        self._elide()

    def _elide(self) -> None:
        """Show as much of the whole text as fits, ending in "…" when it is cut."""
        width = max(self.contentsRect().width(), 0)
        shown = self.fontMetrics().elidedText(self._full_text, Qt.TextElideMode.ElideRight, width)
        self.setText(shown)

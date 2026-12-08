from collections.abc import Mapping
from pathlib import Path
from string import Template
from types import MappingProxyType
from typing import Final

from PySide6.QtCore import QPointF, QTemporaryDir, Qt
from PySide6.QtGui import QColor, QFont, QImage, QPainter, QPalette, QPen
from PySide6.QtWidgets import QApplication

from scrapelab.ui.app.theme import Theme

DEFAULT_THEME: Final[Theme] = Theme.LIGHT
STYLE_NAME: Final[str] = "Fusion"
FONT_FAMILIES: Final[tuple[str, ...]] = ("IBM Plex Sans", "Segoe UI", "Helvetica Neue", "Arial")
FONT_PIXEL_SIZE: Final[int] = 13

COLOURS: Final[Mapping[Theme, Mapping[str, str]]] = MappingProxyType(
    {
        Theme.LIGHT: MappingProxyType(
            {
                "window": "#F1F4F3",
                "surface": "#FFFFFF",
                "field": "#FFFFFF",
                "sunken": "#F8FAF9",
                "header": "#E9EEEC",
                "border": "#CFD7D4",
                "text": "#17201E",
                "muted": "#51605B",
                "accent": "#0B6E63",
                "accent_hover": "#095A51",
                "accent_soft": "#D5ECE8",
                "on_accent": "#FFFFFF",
                "ok_bg": "#DFF1E5",
                "ok_text": "#1B5E33",
                "warn_bg": "#FBF0D6",
                "warn_text": "#7A5200",
                "bad_bg": "#FBE7E3",
                "bad_text": "#9A2418",
                "spin_button": "#E9EEEC",
                "spin_button_hover": "#CFD7D4",
                "disabled_field": "#EEF2F0",
                "disabled_border": "#DCE3E0",
                "spin_button_disabled": "#F3F6F5",
                "indicator_disabled": "#AEB9B5",
            }
        ),
        Theme.DARK: MappingProxyType(
            {
                "window": "#11181A",
                "surface": "#192225",
                "field": "#11181A",
                "sunken": "#141C1E",
                "header": "#202B2E",
                "border": "#33423F",
                "text": "#E6ECEA",
                "muted": "#A3B4AF",
                "accent": "#39BFAE",
                "accent_hover": "#5CCFC0",
                "accent_soft": "#1D3B37",
                "on_accent": "#06201C",
                "ok_bg": "#15301F",
                "ok_text": "#86DBA1",
                "warn_bg": "#352A10",
                "warn_text": "#E9C46A",
                "bad_bg": "#3A1A16",
                "bad_text": "#F2A496",
                "spin_button": "#8A9C97",
                "spin_button_hover": "#A3B4AF",
                "disabled_field": "#2A3639",
                "disabled_border": "#3A4946",
                "spin_button_disabled": "#56645F",
                "indicator_disabled": "#5A6A66",
            }
        ),
    }
)

ACTIVE_ROLES: Final[Mapping[QPalette.ColorRole, str]] = MappingProxyType(
    {
        QPalette.ColorRole.Window: "window",
        QPalette.ColorRole.WindowText: "text",
        QPalette.ColorRole.Base: "field",
        QPalette.ColorRole.AlternateBase: "sunken",
        QPalette.ColorRole.ToolTipBase: "surface",
        QPalette.ColorRole.ToolTipText: "text",
        QPalette.ColorRole.PlaceholderText: "muted",
        QPalette.ColorRole.Text: "text",
        QPalette.ColorRole.Button: "surface",
        QPalette.ColorRole.ButtonText: "text",
        QPalette.ColorRole.BrightText: "bad_text",
        QPalette.ColorRole.Light: "surface",
        QPalette.ColorRole.Midlight: "header",
        QPalette.ColorRole.Mid: "border",
        QPalette.ColorRole.Dark: "border",
        QPalette.ColorRole.Shadow: "border",
        QPalette.ColorRole.Highlight: "accent",
        QPalette.ColorRole.HighlightedText: "on_accent",
        QPalette.ColorRole.Link: "accent",
        QPalette.ColorRole.LinkVisited: "accent",
        QPalette.ColorRole.Accent: "accent",
    }
)

# Base is what Fusion fills the square of a check box that the style sheet does not reach.
DISABLED_ROLES: Final[Mapping[QPalette.ColorRole, str]] = MappingProxyType(
    {
        QPalette.ColorRole.WindowText: "muted",
        QPalette.ColorRole.Text: "muted",
        QPalette.ColorRole.ButtonText: "muted",
        QPalette.ColorRole.Base: "disabled_field",
    }
)

MONO_FAMILIES: Final[tuple[str, ...]] = ("IBM Plex Mono", "Consolas", "Courier New", "monospace")
MONO_FONT: Final[str] = ", ".join(f'"{family}"' for family in MONO_FAMILIES)
# Qt's own arrow pictures, built into QtWidgets; they are near-black, so the spin buttons
# behind them keep a light colour in both themes.
ARROW_UP_IMAGE: Final[str] = ":/qt-project.org/styles/commonstyle/images/arrow-up-16.png"
ARROW_DOWN_IMAGE: Final[str] = ":/qt-project.org/styles/commonstyle/images/arrow-down-16.png"
# Qt has no picture of a tick built in, so the theme draws its own, once per colour, into
# a temporary folder; drawn large and shown small, it stays sharp at 200 % scaling.
TICK_IMAGE_PIXELS: Final[int] = 64
TICK_PEN_WIDTH: Final[float] = 9.0
TICK_POINTS: Final[tuple[tuple[float, float], ...]] = ((0.2, 0.53), (0.42, 0.74), (0.8, 0.28))
TICK_COLOUR_KEYS: Final[tuple[str, ...]] = ("on_accent", "surface")
NO_IMAGE: Final[str] = "none"

STYLE_TEMPLATE: Final[str] = """
QWidget { font-family: "IBM Plex Sans", "Segoe UI", sans-serif; font-size: 13px; }
QMainWindow, QDialog { background: $window; }
QToolTip { background: $surface; color: $text; border: 1px solid $border; padding: 4px 6px; }

QWidget[role="bar"] { background: $surface; border: none; border-bottom: 1px solid $border; }
QWidget[role="sunken"] { background: $sunken; border: none; border-top: 1px solid $border; }
QWidget[role="side"] { background: $surface; border: none; border-right: 1px solid $border; }
QSplitter::handle { background: transparent; }
QFrame[role="card"] { background: $surface; border: 1px solid $border; border-radius: 6px; }
QFrame[role="thumb"] { background: $surface; border: 1px solid $border; border-radius: 6px; }
QFrame[role="thumb"][current="true"] { border: 2px solid $accent; }
QFrame[role="segmented"] { background: $window; border: 1px solid $border; border-radius: 8px; }

QLabel { background: transparent; border: none; }
QLabel[role="section"] { color: $muted; font-size: 11px; font-weight: 600; }
QLabel[role="field-label"] { color: $muted; font-size: 12px; font-weight: 500; }
QLabel[role="muted"] { color: $muted; font-size: 12px; }
QLabel[role="strong"] { font-weight: 600; }
QLabel[role="heading"] { font-size: 20px; font-weight: 600; }
QLabel[role="app-title"] { font-size: 14px; font-weight: 600; }
QLabel[role="logo"] { color: $accent; font-size: 18px; font-weight: 600; }
QLabel[role="mono"] { color: $muted; font-family: $mono; font-size: 12px; }
QLabel[role="hint"] { color: $muted; font-size: 13px; }
QLabel[role="thumb-picture"] { background: $header; border-radius: 3px; }
QLabel[role="chip"] {
    min-height: 36px; max-height: 36px; padding: 0 12px; border-radius: 6px; font-weight: 600;
}
QLabel[role="pill"] { padding: 2px 9px; border-radius: 10px; font-size: 12px; font-weight: 600; }
QLabel[role="chip"][tone="ok"], QLabel[role="pill"][tone="ok"] {
    background: $ok_bg; color: $ok_text;
}
QLabel[role="chip"][tone="warn"], QLabel[role="pill"][tone="warn"] {
    background: $warn_bg; color: $warn_text;
}
QLabel[role="chip"][tone="bad"], QLabel[role="pill"][tone="bad"] {
    background: $bad_bg; color: $bad_text;
}
QLabel[role="chip"][tone="neutral"] { background: $header; color: $muted; }
QLabel[role="pill"][tone="neutral"] {
    background: transparent; color: $muted; border: 1px solid $border; font-weight: 400;
    padding: 1px 8px;
}
QLabel[role="status"] { color: $text; font-size: 12px; font-weight: 600; }
QLabel[role="status"][tone="ok"] { color: $ok_text; }
QLabel[role="status"][tone="warn"] { color: $warn_text; }
QLabel[role="status"][tone="bad"] { color: $bad_text; }

QLineEdit, QSpinBox, QDoubleSpinBox, QComboBox {
    min-height: 34px; padding: 0 10px; border: 1px solid $border; border-radius: 6px;
    background: $field; color: $text;
    selection-background-color: $accent; selection-color: $on_accent;
}
QLineEdit:focus, QSpinBox:focus, QDoubleSpinBox:focus, QComboBox:focus { border-color: $accent; }
QLineEdit:disabled, QSpinBox:disabled, QDoubleSpinBox:disabled, QComboBox:disabled {
    background: $disabled_field; border-color: $disabled_border; color: $muted;
}
QLineEdit[role="mono"] { font-family: $mono; }
QSpinBox, QDoubleSpinBox { padding-right: 30px; }
QSpinBox::up-button, QDoubleSpinBox::up-button,
QSpinBox::down-button, QDoubleSpinBox::down-button {
    subcontrol-origin: padding; width: 24px; background: $spin_button;
    border: none; border-left: 1px solid $border;
}
QSpinBox::up-button, QDoubleSpinBox::up-button {
    subcontrol-position: top right; border-bottom: 1px solid $border;
    border-top-right-radius: 5px;
}
QSpinBox::down-button, QDoubleSpinBox::down-button {
    subcontrol-position: bottom right; border-bottom-right-radius: 5px;
}
QSpinBox::up-button:hover, QDoubleSpinBox::up-button:hover,
QSpinBox::down-button:hover, QDoubleSpinBox::down-button:hover {
    background: $spin_button_hover;
}
QSpinBox::up-button:disabled, QDoubleSpinBox::up-button:disabled,
QSpinBox::down-button:disabled, QDoubleSpinBox::down-button:disabled {
    background: $spin_button_disabled; border-color: $disabled_border;
}
QSpinBox::up-arrow, QDoubleSpinBox::up-arrow {
    image: url($arrow_up); width: 9px; height: 9px;
}
QSpinBox::down-arrow, QDoubleSpinBox::down-arrow {
    image: url($arrow_down); width: 9px; height: 9px;
}
QSpinBox::up-arrow:disabled, QDoubleSpinBox::up-arrow:disabled {
    image: url($arrow_up); width: 7px; height: 7px;
}
QSpinBox::down-arrow:disabled, QDoubleSpinBox::down-arrow:disabled {
    image: url($arrow_down); width: 7px; height: 7px;
}
QCheckBox { spacing: 8px; }
QCheckBox:disabled { color: $muted; }
QCheckBox::indicator {
    width: 14px; height: 14px; border: 2px solid $muted; border-radius: 4px;
    background: $field;
}
QCheckBox::indicator:hover { border-color: $accent; }
QCheckBox::indicator:checked { background: $accent; border-color: $accent; image: $tick; }
QCheckBox::indicator:checked:hover { background: $accent_hover; border-color: $accent_hover; }
QCheckBox::indicator:disabled { background: $disabled_field; border-color: $indicator_disabled; }
QCheckBox::indicator:checked:disabled {
    background: $indicator_disabled; border-color: $indicator_disabled; image: $tick_disabled;
}
QComboBox { padding-right: 30px; }
QComboBox::drop-down {
    subcontrol-origin: padding; subcontrol-position: center right; width: 24px;
    border: none; border-left: 1px solid $border; background: $spin_button;
    border-top-right-radius: 5px; border-bottom-right-radius: 5px;
}
QComboBox::drop-down:disabled { background: $spin_button_disabled; border-color: $disabled_border; }
QComboBox::down-arrow { image: url($arrow_down); width: 9px; height: 9px; }
QComboBox QAbstractItemView {
    background: $field; color: $text; border: 1px solid $border; outline: none;
    selection-background-color: $accent_soft; selection-color: $text;
}

QListWidget {
    background: $field; color: $text; border: 1px solid $border; border-radius: 6px;
    padding: 4px; outline: none;
}
QListWidget::item { min-height: 28px; padding: 0 8px; border: none; border-radius: 4px; }
QListWidget::item:hover { background: $sunken; }
QListWidget::item:selected { background: $accent_soft; color: $text; font-weight: 600; }

QPushButton {
    min-height: 34px; padding: 0 14px; border: 1px solid $border; border-radius: 6px;
    background: $surface; color: $text; font-weight: 500;
}
QPushButton:hover { border-color: $muted; }
QPushButton:pressed { background: $header; }
QPushButton:disabled {
    background: $disabled_field; color: $muted; border-color: $disabled_border;
}
QPushButton[role="primary"] {
    padding: 0 18px; background: $accent; border-color: $accent; color: $on_accent;
    font-weight: 600;
}
QPushButton[role="primary"]:hover { background: $accent_hover; border-color: $accent_hover; }
QPushButton[role="primary"]:disabled {
    background: $accent_soft; border-color: $accent_soft; color: $muted;
}
QPushButton[role="segment"] {
    min-height: 28px; padding: 0 12px; border: none; border-radius: 5px;
    background: transparent; color: $muted; font-weight: 500;
}
QPushButton[role="segment"]:hover { color: $text; }
QPushButton[role="segment"]:checked { background: $accent; color: $on_accent; font-weight: 600; }
QPushButton[role="icon"] {
    min-width: 34px; max-width: 34px; padding: 0; font-size: 16px; font-weight: 400;
}

QTableView {
    background: $field; alternate-background-color: $sunken; color: $text;
    border: 1px solid $border; border-radius: 6px; gridline-color: $border;
    selection-background-color: $accent_soft; selection-color: $text;
}
QHeaderView { background: $header; border: none; }
QHeaderView::section {
    background: $header; color: $muted; font-size: 12px; font-weight: 600;
    padding: 6px 12px; border: none; border-bottom: 1px solid $border;
    border-right: 1px solid $border;
}
QTableCornerButton::section { background: $header; border: none; border-bottom: 1px solid $border; }

QPlainTextEdit, QTextEdit {
    background: $field; color: $text; border: 1px solid $border; border-radius: 6px;
    selection-background-color: $accent_soft; selection-color: $text;
}
QPlainTextEdit[role="mono"], QTextEdit[role="mono"] { font-family: $mono; font-size: 12px; }
QPlainTextEdit#logView { background: $sunken; border: none; font-family: $mono; font-size: 12px; }
QWidget#logPanel {
    qproperty-time_color: $muted; qproperty-info_color: $text;
    qproperty-warning_color: $warn_text; qproperty-error_color: $bad_text;
}

QTabWidget::pane { background: $window; border: none; border-top: 1px solid $border; }
QTabBar::tab {
    min-height: 34px; padding: 0 12px; border: none; border-bottom: 2px solid transparent;
    background: transparent; color: $muted; font-weight: 500;
}
QTabBar::tab:hover { color: $text; }
QTabBar::tab:selected { color: $text; border-bottom-color: $accent; font-weight: 600; }

QProgressBar {
    min-height: 6px; max-height: 6px; border: none; border-radius: 3px; background: $header;
}
QProgressBar::chunk { border-radius: 3px; background: $accent; }

QScrollBar:vertical { width: 10px; margin: 0; border: none; background: transparent; }
QScrollBar:horizontal { height: 10px; margin: 0; border: none; background: transparent; }
QScrollBar::handle:vertical { min-height: 32px; margin: 2px; border-radius: 3px; background: $border; }
QScrollBar::handle:horizontal { min-width: 32px; margin: 2px; border-radius: 3px; background: $border; }
QScrollBar::handle:hover { background: $muted; }
QScrollBar::add-line, QScrollBar::sub-line { width: 0; height: 0; border: none; background: none; }
QScrollBar::add-page, QScrollBar::sub-page { background: none; }

QStatusBar { background: $surface; border-top: 1px solid $border; }
QStatusBar::item { border: none; }
QStatusBar QLabel { color: $muted; font-size: 12px; }
"""


class ThemeManager:
    """Applies the light or dark palette and one application-wide style sheet.

    Every colour of the window comes from ``COLOURS``, one table per theme, so widgets
    hold no colour of their own. A widget asks for a look by its dynamic properties and
    object names, which the style sheet matches; after changing a property on a widget
    that is already polished, call ``widget.style().unpolish(widget)`` and
    ``widget.style().polish(widget)`` so the new look shows.

    Dynamic property ``role`` (a string) chooses the look:

    - ``QPushButton`` with no role: secondary button (surface, border).
    - ``QPushButton`` ``primary``: filled with the accent colour (Analyse, Run).
    - ``QPushButton`` ``segment``: one checkable half of a segmented toggle, filled
      with the accent colour while checked; put the buttons in a ``QFrame`` with role
      ``segmented``.
    - ``QPushButton`` ``icon``: a square secondary button holding one symbol instead of
      a word (the header's theme toggle); give it a tooltip that names what it does.
    - ``QWidget`` ``bar``: a surface band with a line below (header, address bar);
      ``sunken``: the log band with a line above; ``side``: a surface column with a
      line on its right (the setup panel beside the results). Plain ``QWidget``
      subclasses need ``Qt.WidgetAttribute.WA_StyledBackground`` for these.
    - ``QFrame`` ``card``: a bordered surface box with rounded corners; ``thumb``: one
      preview thumbnail, whose ``current`` property (``true``/``false``) marks the
      newest page with an accent border.
    - ``QLabel`` ``section`` (small muted heading; write its text in capitals),
      ``field-label`` (label above an input), ``muted``, ``strong``, ``heading`` (a
      large title, such as the refusal's), ``app-title`` (the application's name in the
      header), ``logo`` (the header's symbol, in the accent colour), ``mono`` (muted
      monospace, for addresses and file names), ``hint`` (empty-state text) and
      ``thumb-picture`` (the picture area of a thumbnail).
    - ``QLabel`` ``chip`` (36 px badge beside inputs), ``pill`` (small rounded badge) and
      ``status`` (the status bar's bold word) take a second property ``tone``: ``ok``
      (green), ``warn`` (amber), ``bad`` (red) or ``neutral``.
    - ``QLineEdit``, ``QPlainTextEdit`` and ``QTextEdit`` ``mono``: monospace text in
      the families of ``MONO_FAMILIES``. A table cell cannot carry a property, so a
      cell meant to look the same takes a font with only those families set (its size
      still comes from the style sheet), and its in-place editor gets the ``mono`` role.

    Object names the style sheet matches: ``logPanel`` (the log's colours are set
    through its Qt properties ``time_color``, ``info_color``, ``warning_color`` and
    ``error_color``) and ``logView`` (the log's text area). ``QTableView``,
    ``QHeaderView``, ``QTabBar``, ``QProgressBar``, ``QStatusBar``, ``QListWidget``
    (rounded rows, the selected one tinted with the soft accent), ``QSplitter`` (its
    handle is transparent, so the panels' own lines show), ``QScrollBar`` (a slim
    rounded handle without arrow buttons), inputs and tooltips are styled by type, with
    no property needed. Spin boxes get a stacked pair of arrow buttons inside their right
    edge. Disabled inputs, buttons and check boxes keep their shape but are filled with
    ``disabled_field`` and written in ``muted``; disabled spin boxes keep smaller arrows
    on ``spin_button_disabled``, so they stay recognisable in both themes. A drop-down
    list (``QComboBox``) has an arrow button like the spin boxes', and its list is
    tinted like ``QListWidget``.

    A check box's square is drawn by the style sheet, so it shows on every screen: an
    unticked box is a ``field`` square with a 2 px ``muted`` border (``accent`` under
    the mouse); a ticked one is filled with ``accent`` and holds a tick in
    ``on_accent``; a disabled one has an ``indicator_disabled`` border on
    ``disabled_field``, and filled with ``indicator_disabled`` with a tick in
    ``surface`` when ticked. Qt has no picture of a tick, so the manager draws one per
    colour (``TICK_IMAGE_PIXELS`` square, much larger than shown, so it stays sharp at
    any scaling) into a temporary folder that lives as long as the manager. If that
    folder cannot be written, ticked boxes are still filled with the accent colour.

    Colour keys in ``COLOURS``: ``window``, ``surface``, ``field``, ``sunken``,
    ``header``, ``border``, ``text``, ``muted``, ``accent``, ``accent_hover``,
    ``accent_soft``, ``on_accent``, ``ok_bg``, ``ok_text``, ``warn_bg``, ``warn_text``,
    ``bad_bg``, ``bad_text``, ``spin_button`` and ``spin_button_hover`` (the spin boxes'
    arrow buttons, light in both themes because Qt's arrow pictures are near-black),
    ``disabled_field`` and ``disabled_border`` (fill and outline of disabled inputs,
    buttons and check boxes) and ``spin_button_disabled`` (disabled arrow buttons, light
    enough for the near-black arrows to show), and ``indicator_disabled`` (the border of
    a disabled check box and the fill of a disabled ticked one).
    """

    def __init__(self, app: QApplication, theme: Theme = DEFAULT_THEME) -> None:
        """Switch the application to the Fusion style and apply the first theme.

        Fusion is used because it draws every control from the palette, so the dark
        theme looks dark on every platform.

        Args:
            app: The application whose palette and style sheet are set.
            theme: The theme to apply at once.

        Raises:
            RuntimeError: If Qt cannot provide the Fusion style.
        """
        if app.setStyle(STYLE_NAME) is None:
            raise RuntimeError(f"Qt has no {STYLE_NAME} style")
        font = QFont(app.font())
        font.setFamilies(list(FONT_FAMILIES))
        font.setPixelSize(FONT_PIXEL_SIZE)
        app.setFont(font)
        self._app: Final[QApplication] = app
        self._theme: Theme = theme
        self._folder: Final[QTemporaryDir] = QTemporaryDir()
        self._ticks: Final[dict[str, str]] = self._write_ticks()
        self.apply(theme)

    @property
    def theme(self) -> Theme:
        """The theme now applied."""
        return self._theme

    def apply(self, theme: Theme) -> None:
        """Switch the whole application to a theme.

        Args:
            theme: The theme to apply.
        """
        colours = COLOURS[theme]
        self._app.setPalette(self._palette(colours))
        self._app.setStyleSheet(self._style_sheet(colours))
        self._theme = theme

    def toggle(self) -> Theme:
        """Switch to the other theme.

        Returns:
            The theme now applied.
        """
        other = Theme.DARK if self._theme is Theme.LIGHT else Theme.LIGHT
        self.apply(other)
        return other

    @staticmethod
    def _palette(colours: Mapping[str, str]) -> QPalette:
        """Build the palette for one colour table."""
        palette = QPalette()
        for role, key in ACTIVE_ROLES.items():
            palette.setColor(role, QColor(colours[key]))
        for role, key in DISABLED_ROLES.items():
            palette.setColor(QPalette.ColorGroup.Disabled, role, QColor(colours[key]))
        return palette

    def _style_sheet(self, colours: Mapping[str, str]) -> str:
        """Fill the style sheet template with one colour table, the fonts, arrows and ticks."""
        return Template(STYLE_TEMPLATE).substitute(
            colours,
            mono=MONO_FONT,
            arrow_up=ARROW_UP_IMAGE,
            arrow_down=ARROW_DOWN_IMAGE,
            tick=self._ticks.get(colours["on_accent"], NO_IMAGE),
            tick_disabled=self._ticks.get(colours["surface"], NO_IMAGE),
        )

    def _write_ticks(self) -> dict[str, str]:
        """Draw one tick picture per colour the themes need, into the temporary folder.

        Returns:
            For each colour, as ``#RRGGBB``, the style sheet value naming its picture.
            A colour whose picture could not be written is left out, so its ticked boxes
            are drawn filled but without the tick.
        """
        ticks: dict[str, str] = {}
        if not self._folder.isValid():
            return ticks
        colours = {table[key] for table in COLOURS.values() for key in TICK_COLOUR_KEYS}
        for colour in sorted(colours):
            path = Path(self._folder.path()) / f"tick-{colour.removeprefix('#').lower()}.png"
            if self._tick_image(QColor(colour)).save(str(path)):
                ticks[colour] = f'url("{path.as_posix()}")'
        return ticks

    @staticmethod
    def _tick_image(colour: QColor) -> QImage:
        """Draw a tick of one colour on a transparent square of ``TICK_IMAGE_PIXELS``."""
        image = QImage(TICK_IMAGE_PIXELS, TICK_IMAGE_PIXELS, QImage.Format.Format_ARGB32)
        image.fill(Qt.GlobalColor.transparent)
        painter = QPainter(image)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        pen = QPen(colour, TICK_PEN_WIDTH)
        pen.setCapStyle(Qt.PenCapStyle.RoundCap)
        pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
        painter.setPen(pen)
        points = [QPointF(x * TICK_IMAGE_PIXELS, y * TICK_IMAGE_PIXELS) for x, y in TICK_POINTS]
        painter.drawPolyline(points)
        painter.end()
        return image

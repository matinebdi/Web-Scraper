from dataclasses import replace
from typing import Final

import pytest
from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDoubleSpinBox,
    QLabel,
    QLineEdit,
    QPushButton,
    QSpinBox,
    QWidget,
)
from PySide6.QtTest import QTest
from pytestqt.qtbot import QtBot

from scrapelab.core.limits import DEFAULT_DELAY_SECONDS, MAX_DELAY_SECONDS, MAX_PAGES
from scrapelab.core.models import (
    DatasetKind,
    ExtractMode,
    FetchMode,
    FieldSpec,
    PickedPart,
    ScrapeJob,
)
from scrapelab.ui.panels.selector_fields_editor import SelectorFieldsEditor
from scrapelab.ui.panels.elided_label import ElidedLabel
from scrapelab.ui.panels.setup_panel import (
    FETCH_CHOICES,
    KIND_CHOICES,
    LOAD_SECTION,
    PICK_HINT,
    PICK_TEXT,
    PICTURES_HINT,
    PICTURES_TEXT,
    SIGN_IN_HINT,
    SIGN_IN_TEXT,
    SetupPanel,
)

ADDRESS: Final[str] = "https://books.toscrape.com/catalogue/page-1.html"
LEFT: Final[Qt.MouseButton] = Qt.MouseButton.LeftButton
KIND_BOXES: Final[tuple[str, ...]] = (
    "kindTables", "kindLinks", "kindImages", "kindHeadings", "kindMetadata", "kindJsonLd",
)
ALL_KINDS: Final[frozenset[DatasetKind]] = frozenset(
    {
        DatasetKind.TABLE, DatasetKind.LINKS, DatasetKind.IMAGES,
        DatasetKind.HEADINGS, DatasetKind.METADATA, DatasetKind.JSON_LD,
    }
)
AUTO_JOB: Final[ScrapeJob] = ScrapeJob(
    start_url=ADDRESS,
    fetch_mode=FetchMode.BROWSER,
    extract_mode=ExtractMode.AUTO,
    auto_kinds=frozenset({DatasetKind.TABLE, DatasetKind.JSON_LD}),
    item_selector="",
    fields=(),
    next_page="https://books.toscrape.com/catalogue/page-{page}.html",
    max_pages=12,
    delay_seconds=3.5,
)
SELECTOR_JOB: Final[ScrapeJob] = ScrapeJob(
    start_url=ADDRESS,
    fetch_mode=FetchMode.HTTP,
    extract_mode=ExtractMode.SELECTORS,
    auto_kinds=frozenset(),
    item_selector="article.product_pod",
    fields=(FieldSpec("title", "h3 a", "title"), FieldSpec("price", "p.price_color", "")),
    next_page="li.next a",
    max_pages=50,
    delay_seconds=1.0,
)
PICKED: Final[PickedPart] = PickedPart(
    page_url=ADDRESS,
    item_selector="article.product_pod",
    fields=(
        FieldSpec("title", "h3 a", "title"),
        FieldSpec("link", "h3 a", "href"),
        FieldSpec("price", "p.price_color", ""),
        FieldSpec("picture", "img", "src"),
    ),
    match_count=20,
)


@pytest.fixture
def panel(qtbot: QtBot) -> SetupPanel:
    """Hand a test a setup panel that is closed after the test.

    Args:
        qtbot: pytest-qt's helper, which owns the widget.

    Returns:
        A new panel in its default state.
    """
    widget = SetupPanel(SelectorFieldsEditor())
    qtbot.addWidget(widget)
    return widget


class SetupPanelChecks:
    """Shared helpers of the setup panel tests."""

    @staticmethod
    def _find(panel: SetupPanel, kind: type[QWidget], name: str) -> QWidget:
        """Find one child of the panel by its type and object name."""
        child = panel.findChild(kind, name)
        assert child is not None, name
        return child


class TestSetupPanelJob(SetupPanelChecks):
    """Checks the job the controls describe and the round trip through ``set_job``."""

    def test_default_job_detects_every_kind_in_chrome_shown_here(self, panel: SetupPanel) -> None:
        """A fresh panel describes an auto job, every kind ticked, Chrome shown in the preview."""
        job = panel.job(f"  {ADDRESS}  ")
        assert job.start_url == ADDRESS
        assert job.extract_mode is ExtractMode.AUTO
        assert job.auto_kinds == ALL_KINDS
        assert job.fetch_mode is FetchMode.BROWSER
        assert panel.fetch_mode() is FetchMode.BROWSER
        assert job.delay_seconds == DEFAULT_DELAY_SECONDS
        assert (job.item_selector, job.fields, job.next_page) == ("", (), "")

    @pytest.mark.parametrize(
        "job",
        [AUTO_JOB, SELECTOR_JOB, replace(AUTO_JOB, fetch_mode=FetchMode.BROWSER_WINDOW)],
        ids=["auto-chrome", "selectors-http", "auto-chrome-window"],
    )
    def test_set_job_round_trips(self, panel: SetupPanel, job: ScrapeJob) -> None:
        """A job shown with ``set_job`` comes back equal from ``job``."""
        panel.set_job(job)
        assert panel.job(job.start_url) == job

    def test_set_job_after_another_job_replaces_everything(self, panel: SetupPanel) -> None:
        """Showing an auto job after a selector job leaves nothing of the first one."""
        panel.set_job(SELECTOR_JOB)
        panel.set_job(AUTO_JOB)
        assert panel.job(ADDRESS) == AUTO_JOB

    @pytest.mark.parametrize(
        ("index", "mode"),
        [(0, FetchMode.BROWSER), (1, FetchMode.BROWSER_WINDOW), (2, FetchMode.HTTP)],
    )
    def test_each_choice_loads_pages_its_way(
        self, panel: SetupPanel, index: int, mode: FetchMode
    ) -> None:
        """Each entry of "How to load pages" gives its mode to the job and to ``fetch_mode``."""
        combo = self._find(panel, QComboBox, "fetchModeCombo")
        assert isinstance(combo, QComboBox)
        combo.setCurrentIndex(index)
        assert panel.fetch_mode() is mode
        assert panel.job(ADDRESS).fetch_mode is mode

    def test_set_job_shows_its_mode_and_its_line(self, panel: SetupPanel) -> None:
        """A recipe in plain HTTP shows "Fast, no browser" with that choice's line."""
        panel.set_job(SELECTOR_JOB)
        combo = self._find(panel, QComboBox, "fetchModeCombo")
        hint = self._find(panel, QLabel, "fetchModeHint")
        assert isinstance(combo, QComboBox) and isinstance(hint, QLabel)
        assert combo.currentText() == "Fast, no browser"
        assert hint.text() == "Quicker, but misses content built by JavaScript."

    def test_pictures_are_a_setting_of_the_window(self, panel: SetupPanel) -> None:
        """"Show the pictures" is on at first, can be turned off, and no job changes it."""
        box = self._find(panel, QCheckBox, "picturesCheck")
        assert isinstance(box, QCheckBox)
        assert panel.shows_pictures()
        box.setChecked(False)
        assert not panel.shows_pictures()
        panel.set_job(AUTO_JOB)
        assert not panel.shows_pictures()
        assert panel.job(ADDRESS) == AUTO_JOB


class TestSetupPanelMessages(SetupPanelChecks):
    """Checks the sentences ``job`` raises when the settings cannot work."""

    def test_blank_address(self, panel: SetupPanel) -> None:
        """A blank address is refused before anything else."""
        with pytest.raises(ValueError, match="Type the address of a page first"):
            panel.job("   ")

    def test_no_kind_ticked(self, panel: SetupPanel) -> None:
        """Auto mode with every box unticked is refused."""
        for name in KIND_BOXES:
            box = self._find(panel, QCheckBox, name)
            assert isinstance(box, QCheckBox)
            box.setChecked(False)
        with pytest.raises(ValueError, match="Tick at least one kind"):
            panel.job(ADDRESS)

    def test_no_item_selector(self, panel: SetupPanel) -> None:
        """Selector mode without an item selector is refused."""
        panel.set_job(SELECTOR_JOB)
        item = self._find(panel, QLineEdit, "itemSelectorField")
        assert isinstance(item, QLineEdit)
        item.setText("   ")
        with pytest.raises(ValueError, match="CSS selector that finds each item"):
            panel.job(ADDRESS)

    def test_no_field(self, panel: SetupPanel, qtbot: QtBot) -> None:
        """Selector mode with an item selector but no complete field is refused."""
        QTest.mouseClick(self._find(panel, QPushButton, "selectorModeButton"), LEFT)
        item = self._find(panel, QLineEdit, "itemSelectorField")
        assert isinstance(item, QLineEdit)
        item.setText("article")
        with pytest.raises(ValueError, match="Add at least one field"):
            panel.job(ADDRESS)

    def test_two_fields_with_one_name(self, panel: SetupPanel) -> None:
        """Two fields sharing a name are refused with the name in the sentence."""
        panel.set_job(SELECTOR_JOB)
        editor = panel.findChild(SelectorFieldsEditor)
        assert editor is not None
        editor.set_fields((FieldSpec("title", "h3 a", ""), FieldSpec("title", "h3", "")))
        with pytest.raises(ValueError, match="Two fields are named “title”"):
            panel.job(ADDRESS)


class TestSetupPanelControls(SetupPanelChecks):
    """Checks which controls are shown and enabled, and the Run and Stop signals."""

    def test_mode_toggle_shows_only_that_modes_controls(
        self, panel: SetupPanel, qtbot: QtBot
    ) -> None:
        """Auto shows the kind boxes; My selectors shows the item selector and the fields."""
        auto = self._find(panel, QWidget, "autoOptions")
        selectors = self._find(panel, QWidget, "selectorOptions")
        assert auto.isVisibleTo(panel) and not selectors.isVisibleTo(panel)
        QTest.mouseClick(self._find(panel, QPushButton, "selectorModeButton"), LEFT)
        assert selectors.isVisibleTo(panel) and not auto.isVisibleTo(panel)
        QTest.mouseClick(self._find(panel, QPushButton, "autoModeButton"), LEFT)
        assert auto.isVisibleTo(panel) and not selectors.isVisibleTo(panel)

    def test_idle_state(self, panel: SetupPanel) -> None:
        """When idle, Run and the settings are enabled and Stop is not."""
        panel.set_running(True)
        panel.set_running(False)
        assert self._find(panel, QPushButton, "runButton").isEnabled()
        assert not self._find(panel, QPushButton, "stopButton").isEnabled()
        assert self._find(panel, QWidget, "setupSettings").isEnabled()

    def test_running_state(self, panel: SetupPanel) -> None:
        """While running, only Stop is enabled; the loading choice and pictures tick are off."""
        panel.set_running(True)
        assert not self._find(panel, QPushButton, "runButton").isEnabled()
        assert self._find(panel, QPushButton, "stopButton").isEnabled()
        assert not self._find(panel, QWidget, "setupSettings").isEnabled()
        assert not self._find(panel, QLineEdit, "nextPageField").isEnabled()
        assert not self._find(panel, QComboBox, "fetchModeCombo").isEnabled()
        assert not self._find(panel, QCheckBox, "picturesCheck").isEnabled()
        panel.set_running(False)
        assert self._find(panel, QComboBox, "fetchModeCombo").isEnabled()
        assert self._find(panel, QCheckBox, "picturesCheck").isEnabled()

    def test_how_to_load_pages_is_a_visible_section(self, panel: SetupPanel) -> None:
        """The section has its heading, three named choices, a line for the choice and the tick."""
        headings = [
            label.text()
            for label in panel.findChildren(QLabel)
            if label.property("role") == "section"
        ]
        assert headings == ["WHAT TO EXTRACT", "CRAWL", LOAD_SECTION]
        combo = self._find(panel, QComboBox, "fetchModeCombo")
        assert isinstance(combo, QComboBox)
        texts = [combo.itemText(index) for index in range(combo.count())]
        assert texts == ["Chrome, shown here", "Chrome, in its own window", "Fast, no browser"]
        for index, (_, _, line) in enumerate(FETCH_CHOICES):
            combo.setCurrentIndex(index)
            hint = self._find(panel, QLabel, "fetchModeHint")
            assert isinstance(hint, QLabel)
            assert hint.text() == line
            assert hint.isVisibleTo(panel)
        box = self._find(panel, QCheckBox, "picturesCheck")
        assert isinstance(box, QCheckBox)
        assert box.text() == PICTURES_TEXT
        pictures = self._find(panel, QLabel, "picturesHint")
        assert isinstance(pictures, QLabel)
        assert pictures.text() == PICTURES_HINT
        assert pictures.isVisibleTo(panel)

    def test_run_button_requests_a_run(self, panel: SetupPanel, qtbot: QtBot) -> None:
        """Clicking Run emits ``run_requested``."""
        with qtbot.waitSignal(panel.run_requested):
            QTest.mouseClick(self._find(panel, QPushButton, "runButton"), LEFT)

    def test_stop_button_requests_a_stop(self, panel: SetupPanel, qtbot: QtBot) -> None:
        """Clicking Stop during a run emits ``stop_requested``."""
        panel.set_running(True)
        with qtbot.waitSignal(panel.stop_requested):
            QTest.mouseClick(self._find(panel, QPushButton, "stopButton"), LEFT)

    def test_next_page_hint_is_one_line_with_the_rest_as_tooltip(self, panel: SetupPanel) -> None:
        """The hint is one short line; the tooltip names the selector, {page} and one page."""
        hint = self._find(panel, QLabel, "nextPageHint")
        field = self._find(panel, QLineEdit, "nextPageField")
        assert isinstance(hint, QLabel)
        assert not hint.wordWrap()
        assert "\n" not in hint.text()
        assert "CSS selector" in hint.text() and "{page}" in hint.text()
        tooltip = hint.toolTip()
        assert "CSS selector" in tooltip and "{page}" in tooltip and "one page" in tooltip
        assert field.toolTip() == tooltip

    def test_each_kind_has_its_description_beside_it(self, panel: SetupPanel) -> None:
        """Every kind's description is on its row and whole in the tooltips."""
        notes = panel.findChildren(ElidedLabel)
        assert [note.full_text for note in notes] == [choice[2] for choice in KIND_CHOICES]
        for (_, _, description, name), note in zip(KIND_CHOICES, notes, strict=True):
            box = self._find(panel, QCheckBox, name)
            assert box.toolTip() == description
            assert note.toolTip() == description
            assert note.property("role") == "muted"

    @pytest.mark.parametrize(
        ("name", "typed", "expected"),
        [
            ("maxPagesSpin", "51", MAX_PAGES),
            ("maxPagesSpin", "0", 1),
            ("delaySpin", "99", MAX_DELAY_SECONDS),
        ],
    )
    def test_typing_beyond_a_limit_gives_the_limit(
        self, panel: SetupPanel, qtbot: QtBot, name: str, typed: str, expected: float
    ) -> None:
        """A number typed past a spin box's limit becomes that limit when Enter is pressed."""
        panel.show()
        qtbot.waitExposed(panel)
        spin = self._find(panel, QWidget, name)
        assert isinstance(spin, QSpinBox | QDoubleSpinBox)
        spin.setFocus()
        spin.selectAll()
        QTest.keyClicks(spin, typed)
        QTest.keyClick(spin, Qt.Key.Key_Return)
        assert spin.value() == expected
        job = panel.job(ADDRESS)
        assert expected in (job.max_pages, job.delay_seconds)


class TestSetupPanelSignIn(SetupPanelChecks):
    """Checks the "Sign in first" tick and how it goes with the way pages load."""

    def test_tick_is_off_at_the_start_with_its_line(self, panel: SetupPanel) -> None:
        """A fresh panel does not sign in first and says what the tick does."""
        box = self._find(panel, QCheckBox, "signInCheck")
        hint = self._find(panel, QLabel, "signInHint")
        assert isinstance(box, QCheckBox) and isinstance(hint, QLabel)
        assert box.text() == SIGN_IN_TEXT == "Sign in first"
        assert not box.isChecked()
        assert hint.text() == SIGN_IN_HINT
        assert SIGN_IN_HINT == "Chrome opens the page and waits while you sign in yourself."
        assert panel.job(ADDRESS).sign_in_first is False

    def test_ticking_chooses_chrome_in_its_own_window(self, panel: SetupPanel) -> None:
        """Signing in works only in Chrome's window, so the tick chooses it."""
        self._choose(panel, FetchMode.HTTP)
        self._sign_in_box(panel).setChecked(True)
        assert panel.fetch_mode() is FetchMode.BROWSER_WINDOW
        assert panel.signs_in_first() is True
        job = panel.job(ADDRESS)
        assert (job.fetch_mode, job.sign_in_first) == (FetchMode.BROWSER_WINDOW, True)

    @pytest.mark.parametrize("mode", [FetchMode.BROWSER, FetchMode.HTTP], ids=["shown", "http"])
    def test_choosing_another_way_unticks(self, panel: SetupPanel, mode: FetchMode) -> None:
        """Any way of loading pages other than Chrome's window takes the tick away."""
        self._sign_in_box(panel).setChecked(True)
        self._choose(panel, mode)
        assert panel.signs_in_first() is False
        assert panel.job(ADDRESS).sign_in_first is False

    def test_set_job_restores_the_tick(self, panel: SetupPanel) -> None:
        """A recipe that signs in first comes back ticked, and one that does not unticked."""
        signing = replace(AUTO_JOB, fetch_mode=FetchMode.BROWSER_WINDOW, sign_in_first=True)
        panel.set_job(signing)
        assert panel.job(ADDRESS) == signing
        panel.set_job(replace(signing, sign_in_first=False))
        assert panel.signs_in_first() is False
        assert panel.fetch_mode() is FetchMode.BROWSER_WINDOW

    def test_tick_is_disabled_while_running(self, panel: SetupPanel) -> None:
        """The tick cannot change during a run."""
        panel.set_running(True)
        assert not self._sign_in_box(panel).isEnabled()
        panel.set_running(False)
        assert self._sign_in_box(panel).isEnabled()

    def _sign_in_box(self, panel: SetupPanel) -> QCheckBox:
        """The "Sign in first" tick."""
        box = self._find(panel, QCheckBox, "signInCheck")
        assert isinstance(box, QCheckBox)
        return box

    def _choose(self, panel: SetupPanel, mode: FetchMode) -> None:
        """Choose a way of loading pages in the drop-down list, as the user would."""
        combo = self._find(panel, QComboBox, "fetchModeCombo")
        assert isinstance(combo, QComboBox)
        combo.setCurrentIndex([choice[0] for choice in FETCH_CHOICES].index(mode))


class TestSetupPanelPick(SetupPanelChecks):
    """Checks "Pick on the page", its hint, its signal and ``set_picked``."""

    def test_button_and_hint_sit_under_the_item_selector(self, panel: SetupPanel) -> None:
        """In My selectors, the button and its one muted, wrapped line follow the item field."""
        button = self._find(panel, QPushButton, "pickButton")
        hint = self._find(panel, QLabel, "pickHint")
        assert isinstance(button, QPushButton) and isinstance(hint, QLabel)
        assert button.text() == PICK_TEXT
        assert hint.text() == PICK_HINT
        assert hint.property("role") == "muted"
        assert hint.wordWrap()
        assert not button.isVisibleTo(panel)
        QTest.mouseClick(self._find(panel, QPushButton, "selectorModeButton"), LEFT)
        assert button.isVisibleTo(panel) and hint.isVisibleTo(panel)
        item = self._find(panel, QLineEdit, "itemSelectorField")
        box = button.parentWidget()
        assert box is not None and box is item.parentWidget()
        layout = box.layout()
        assert layout is not None
        assert layout.indexOf(item) < layout.indexOf(button) < layout.indexOf(hint)

    def test_button_requests_a_pick(self, panel: SetupPanel, qtbot: QtBot) -> None:
        """Pressing the button emits ``pick_requested``."""
        QTest.mouseClick(self._find(panel, QPushButton, "selectorModeButton"), LEFT)
        with qtbot.waitSignal(panel.pick_requested, timeout=1_000):
            QTest.mouseClick(self._find(panel, QPushButton, "pickButton"), LEFT)

    def test_button_is_disabled_while_running(self, panel: SetupPanel) -> None:
        """Nothing can be picked while a run, a download or a pick goes on."""
        button = self._find(panel, QPushButton, "pickButton")
        panel.set_running(True)
        assert not button.isEnabled()
        panel.set_running(False)
        assert button.isEnabled()

    def test_set_picked_fills_my_selectors(self, panel: SetupPanel) -> None:
        """A picked part switches to My selectors with its item selector and fields."""
        panel.set_job(SELECTOR_JOB)
        panel.set_picked(PICKED)
        selectors = self._find(panel, QWidget, "selectorOptions")
        assert selectors.isVisibleTo(panel)
        job = panel.job(ADDRESS)
        assert job.extract_mode is ExtractMode.SELECTORS
        assert job.item_selector == PICKED.item_selector
        assert job.fields == PICKED.fields
        assert job.next_page == SELECTOR_JOB.next_page
        assert job.max_pages == SELECTOR_JOB.max_pages

    def test_set_picked_from_auto_mode(self, panel: SetupPanel) -> None:
        """From Auto-detect, the picked part still lands in My selectors."""
        panel.set_picked(PICKED)
        assert panel.job(ADDRESS).fields == PICKED.fields
        assert not self._find(panel, QWidget, "autoOptions").isVisibleTo(panel)

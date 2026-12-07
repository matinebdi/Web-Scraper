from typing import Final

import pytest
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QCheckBox, QDoubleSpinBox, QLabel, QLineEdit, QPushButton, QSpinBox, QWidget
from PySide6.QtTest import QTest
from pytestqt.qtbot import QtBot

from scrapelab.core.limits import DEFAULT_DELAY_SECONDS, MAX_DELAY_SECONDS, MAX_PAGES
from scrapelab.core.models import DatasetKind, ExtractMode, FetchMode, FieldSpec, ScrapeJob
from scrapelab.ui.panels.selector_fields_editor import SelectorFieldsEditor
from scrapelab.ui.panels.elided_label import ElidedLabel
from scrapelab.ui.panels.setup_panel import KIND_CHOICES, SetupPanel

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

    def test_default_job_detects_every_kind_over_http(self, panel: SetupPanel) -> None:
        """A fresh panel describes an auto job with every kind ticked and the default delay."""
        job = panel.job(f"  {ADDRESS}  ")
        assert job.start_url == ADDRESS
        assert job.extract_mode is ExtractMode.AUTO
        assert job.auto_kinds == ALL_KINDS
        assert job.fetch_mode is FetchMode.HTTP
        assert job.delay_seconds == DEFAULT_DELAY_SECONDS
        assert (job.item_selector, job.fields, job.next_page) == ("", (), "")

    @pytest.mark.parametrize("job", [AUTO_JOB, SELECTOR_JOB], ids=["auto", "selectors"])
    def test_set_job_round_trips(self, panel: SetupPanel, job: ScrapeJob) -> None:
        """A job shown with ``set_job`` comes back equal from ``job``."""
        panel.set_job(job)
        assert panel.job(job.start_url) == job

    def test_set_job_after_another_job_replaces_everything(self, panel: SetupPanel) -> None:
        """Showing an auto job after a selector job leaves nothing of the first one."""
        panel.set_job(SELECTOR_JOB)
        panel.set_job(AUTO_JOB)
        assert panel.job(ADDRESS) == AUTO_JOB

    def test_chrome_checkbox_chooses_the_browser(self, panel: SetupPanel) -> None:
        """Ticking the Chrome box makes the job load pages with the browser."""
        box = self._find(panel, QCheckBox, "chromeCheck")
        assert isinstance(box, QCheckBox)
        box.setChecked(True)
        assert panel.job(ADDRESS).fetch_mode is FetchMode.BROWSER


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
        """While running, only Stop is enabled."""
        panel.set_running(True)
        assert not self._find(panel, QPushButton, "runButton").isEnabled()
        assert self._find(panel, QPushButton, "stopButton").isEnabled()
        assert not self._find(panel, QWidget, "setupSettings").isEnabled()
        assert not self._find(panel, QLineEdit, "nextPageField").isEnabled()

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

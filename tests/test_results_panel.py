from pathlib import Path
from typing import Final

import pytest
from PySide6.QtCore import QSize, Qt
from PySide6.QtGui import QColor, QImage
from PySide6.QtWidgets import (
    QFrame,
    QLabel,
    QPlainTextEdit,
    QPushButton,
    QTabBar,
    QTableView,
    QWidget,
)
from PySide6.QtTest import QTest
from pytestqt.qtbot import QtBot

from scrapelab.core.limits import MAX_DATASETS
from scrapelab.core.models import Dataset, DatasetKind, ExportFormat, RobotsVerdict
from scrapelab.ui.panels.dataset_table_model import DatasetTableModel
from scrapelab.ui.panels.preview_panel import PreviewPanel
from scrapelab.ui.panels.results_panel import (
    PICTURE_COLUMN_WIDTH,
    PICTURE_ROW_HEIGHT,
    SAVE_FILES_TOOLTIP,
    ResultsPanel,
)
from scrapelab.ui.panels.thumbnail_cache import ThumbnailCache

PAGE: Final[str] = "https://books.toscrape.com/catalogue/page-1.html"
LEFT: Final[Qt.MouseButton] = Qt.MouseButton.LeftButton
REFUSED_ADDRESS: Final[str] = "https://example.com/private/report"
ROBOTS_URL: Final[str] = "https://example.com/robots.txt"
RULE: Final[str] = "User-agent: *\nDisallow: /private/"
BLOCKED: Final[RobotsVerdict] = RobotsVerdict(REFUSED_ADDRESS, False, ROBOTS_URL, RULE)
EXPORT_BUTTONS: Final[tuple[tuple[str, ExportFormat], ...]] = (
    ("exportCsvButton", ExportFormat.CSV),
    ("exportJsonButton", ExportFormat.JSON),
    ("exportExcelButton", ExportFormat.XLSX),
    ("exportSqliteButton", ExportFormat.SQLITE),
)
GROWTH_STEPS: Final[int] = 10
PANEL_WIDTH: Final[int] = 1_200
PANEL_HEIGHT: Final[int] = 500
PICTURE: Final[str] = "https://books.toscrape.com/media/cover.jpg"
IMAGES: Final[Dataset] = Dataset(
    "Images",
    DatasetKind.IMAGES,
    ("page_url", "src", "alt"),
    ((PAGE, PICTURE, "Cover"), (PAGE, PICTURE, "Cover again")),
)
SAVED_IMAGES: Final[Dataset] = Dataset(
    "Images",
    DatasetKind.IMAGES,
    ("page_url", "src", "alt", "file"),
    ((PAGE, PICTURE, "Cover", "C:/saved/cover.jpg"), (PAGE, PICTURE, "Cover again", "")),
)
SETTLE_MILLISECONDS: Final[int] = 20
PICTURE_SIZE: Final[QSize] = QSize(120, 80)


class RecordingResultsPanel(ResultsPanel):
    """A results panel that records the addresses it is asked to open, opening none.

    Attributes:
        opened: Every address ``open_in_browser`` was given, in order.
    """

    def __init__(self, preview: PreviewPanel, thumbnails: ThumbnailCache) -> None:
        """Build the panel with nothing opened yet.

        Args:
            preview: The preview panel shown in the first tab.
            thumbnails: The cache of small pictures the tables use.
        """
        super().__init__(preview, thumbnails)
        self.opened: list[str] = []

    def open_in_browser(self, address: str) -> bool:
        """Record the address instead of starting a web browser.

        Args:
            address: The address the panel would open.

        Returns:
            Always ``True``, as if the browser had accepted it.
        """
        self.opened.append(address)
        return True


class ResultsPanelChecks:
    """Shared helpers of the results panel tests."""

    @staticmethod
    def _dataset(name: str, rows: int) -> Dataset:
        """Make a dataset with a given name and number of rows."""
        cells = tuple((PAGE, f"{name} {row}") for row in range(rows))
        return Dataset(name, DatasetKind.LINKS, ("page_url", "text"), cells)

    @staticmethod
    def _tabs(panel: ResultsPanel) -> QTabBar:
        """The panel's tab bar."""
        tabs = panel.findChild(QTabBar, "resultTabs")
        assert tabs is not None
        return tabs

    def _tab_texts(self, panel: ResultsPanel) -> list[str]:
        """The texts of every tab, left to right."""
        tabs = self._tabs(panel)
        return [tabs.tabText(index) for index in range(tabs.count())]

    @staticmethod
    def _child(panel: ResultsPanel, kind: type[QWidget], name: str) -> QWidget:
        """One child of the panel, by type and object name."""
        child = panel.findChild(kind, name)
        assert child is not None, name
        return child


@pytest.fixture
def preview(qtbot: QtBot) -> PreviewPanel:
    """Hand a test an empty preview panel.

    Args:
        qtbot: pytest-qt's helper; the results panel that takes the preview over owns it.

    Returns:
        A new preview panel.
    """
    return PreviewPanel()


@pytest.fixture
def downloads(tmp_path: Path) -> Path:
    """Hand a test a downloads folder inside its own folder.

    Args:
        tmp_path: The test's own folder.

    Returns:
        The folder, created.
    """
    folder = tmp_path / "downloads"
    folder.mkdir()
    return folder


@pytest.fixture
def panel(qtbot: QtBot, preview: PreviewPanel, downloads: Path) -> ResultsPanel:
    """Hand a test a results panel that is closed after the test.

    Args:
        qtbot: pytest-qt's helper, which owns the widget.
        preview: The preview panel shown in the first tab.
        downloads: The folder whose pictures the tables show.

    Returns:
        A new panel in its empty state.
    """
    widget = RecordingResultsPanel(preview, ThumbnailCache(downloads))
    qtbot.addWidget(widget)
    return widget


class TestResultsPanelTabs(ResultsPanelChecks):
    """Checks the tabs for no, one and several datasets."""

    def test_empty_state_before_any_result(self, panel: ResultsPanel, preview: PreviewPanel) -> None:
        """At first: Live preview and an empty Results tab, selected, with the hint shown."""
        assert self._tab_texts(panel) == ["Live preview", "Results"]
        assert self._tabs(panel).currentIndex() == 1
        assert self._child(panel, QWidget, "resultsEmpty").isVisibleTo(panel)
        assert preview.parent() is not None
        assert panel.datasets() == ()

    def test_one_dataset(self, panel: ResultsPanel) -> None:
        """One dataset gives one tab with its name and row count, selected and shown."""
        links = self._dataset("Links", 1_234)
        panel.show_datasets((links,))
        assert self._tab_texts(panel) == ["Live preview", "Links (1,234)"]
        assert self._tabs(panel).currentIndex() == 1
        assert panel.datasets() == (links,)
        tables = panel.findChildren(QTableView, "datasetTable")
        assert len(tables) == 1 and tables[0].isVisibleTo(panel)
        model = tables[0].model()
        assert isinstance(model, DatasetTableModel)
        assert model.rowCount() == 1_234
        summary = self._child(panel, QLabel, "datasetSummary")
        assert isinstance(summary, QLabel)
        assert "1,234 rows, 2 columns" in summary.text()

    def test_several_datasets_keep_their_order(self, panel: ResultsPanel) -> None:
        """Several datasets give one tab each, after Live preview, in the given order."""
        datasets = (self._dataset("Table 1", 3), self._dataset("Links", 1), self._dataset("Meta", 0))
        panel.show_datasets(datasets)
        assert self._tab_texts(panel) == ["Live preview", "Table 1 (3)", "Links (1)", "Meta (0)"]
        assert panel.datasets() == datasets

    def test_tables_are_read_only(self, panel: ResultsPanel) -> None:
        """No cell of a dataset table can be edited."""
        panel.show_datasets((self._dataset("Links", 2),))
        table = self._child(panel, QTableView, "datasetTable")
        assert isinstance(table, QTableView)
        assert table.editTriggers() == QTableView.EditTrigger.NoEditTriggers

    def test_tables_show_no_row_numbers(self, panel: ResultsPanel) -> None:
        """Dataset tables have no row-number column, as in the approved design."""
        panel.show_datasets((self._dataset("Links", 2), self._dataset("Images", 3)))
        tables = panel.findChildren(QTableView, "datasetTable")
        assert len(tables) == 2
        assert not any(table.verticalHeader().isVisibleTo(table) for table in tables)

    def test_repeated_updates_reuse_the_tables(self, panel: ResultsPanel) -> None:
        """Showing growing datasets once per page keeps one table and one model per tab."""
        for step in range(1, GROWTH_STEPS + 1):
            panel.show_datasets((self._dataset("Links", step), self._dataset("Images", step * 2)))
        assert len(panel.findChildren(QTableView, "datasetTable")) == 2
        assert len(panel.findChildren(DatasetTableModel)) == 2
        assert self._tab_texts(panel) == ["Live preview", "Links (10)", "Images (20)"]

    def test_fewer_datasets_delete_the_extra_tables(self, panel: ResultsPanel, qtbot: QtBot) -> None:
        """Tables no longer needed are deleted, models included."""
        panel.show_datasets(tuple(self._dataset(f"Set {n}", 1) for n in range(5)))
        panel.show_datasets((self._dataset("Set 0", 1),))
        qtbot.wait(SETTLE_MILLISECONDS)
        assert len(panel.findChildren(QTableView, "datasetTable")) == 1
        assert len(panel.findChildren(DatasetTableModel)) == 1

    def test_selected_dataset_stays_selected_by_name(self, panel: ResultsPanel) -> None:
        """The dataset the user was looking at stays selected when the tabs are rebuilt."""
        panel.show_datasets((self._dataset("Links", 1), self._dataset("Images", 1)))
        self._tabs(panel).setCurrentIndex(2)
        panel.show_datasets(
            (self._dataset("Headings", 1), self._dataset("Links", 2), self._dataset("Images", 5))
        )
        assert self._tabs(panel).tabText(self._tabs(panel).currentIndex()) == "Images (5)"

    def test_live_preview_stays_selected(self, panel: ResultsPanel, preview: PreviewPanel) -> None:
        """A user watching the live preview is not pulled away by new results."""
        self._tabs(panel).setCurrentIndex(0)
        panel.show_datasets((self._dataset("Links", 1),))
        assert self._tabs(panel).currentIndex() == 0
        assert preview.isVisibleTo(panel)

    def test_too_many_datasets_are_refused(self, panel: ResultsPanel) -> None:
        """More than ``MAX_DATASETS`` datasets are refused."""
        too_many = tuple(self._dataset(f"Set {n}", 0) for n in range(MAX_DATASETS + 1))
        with pytest.raises(ValueError, match=str(MAX_DATASETS)):
            panel.show_datasets(too_many)

    def test_clear_returns_to_the_empty_state(self, panel: ResultsPanel) -> None:
        """After clear, only Live preview and the empty Results tab remain."""
        panel.show_datasets((self._dataset("Links", 1), self._dataset("Images", 1)))
        panel.clear()
        assert self._tab_texts(panel) == ["Live preview", "Results"]
        assert panel.datasets() == ()
        assert self._child(panel, QWidget, "resultsEmpty").isVisibleTo(panel)


class TestResultsPanelExport(ResultsPanelChecks):
    """Checks when the export buttons are enabled and what they announce."""

    def test_buttons_are_disabled_without_datasets(self, panel: ResultsPanel) -> None:
        """Nothing can be exported before a result."""
        for name, _ in EXPORT_BUTTONS:
            assert not self._child(panel, QPushButton, name).isEnabled()

    def test_buttons_are_enabled_with_datasets(self, panel: ResultsPanel) -> None:
        """Every format can be exported while datasets are shown, and not after clear."""
        panel.show_datasets((self._dataset("Links", 1),))
        assert all(self._child(panel, QPushButton, name).isEnabled() for name, _ in EXPORT_BUTTONS)
        panel.clear()
        assert not any(self._child(panel, QPushButton, name).isEnabled() for name, _ in EXPORT_BUTTONS)

    def test_buttons_are_disabled_while_a_run_goes_on(self, panel: ResultsPanel) -> None:
        """Partial results cannot be exported during a run; at its end the data can."""
        panel.show_datasets((self._dataset("Links", 1),))
        panel.set_running(True)
        assert not any(self._child(panel, QPushButton, name).isEnabled() for name, _ in EXPORT_BUTTONS)
        panel.show_datasets((self._dataset("Links", 2),))
        assert not any(self._child(panel, QPushButton, name).isEnabled() for name, _ in EXPORT_BUTTONS)
        panel.set_running(False)
        assert all(self._child(panel, QPushButton, name).isEnabled() for name, _ in EXPORT_BUTTONS)

    def test_a_run_ending_without_data_leaves_export_disabled(self, panel: ResultsPanel) -> None:
        """A run that ends with nothing shown keeps the buttons disabled."""
        panel.set_running(True)
        panel.clear()
        panel.set_running(False)
        assert not any(self._child(panel, QPushButton, name).isEnabled() for name, _ in EXPORT_BUTTONS)

    @pytest.mark.parametrize(("name", "export_format"), EXPORT_BUTTONS)
    def test_button_announces_its_format(
        self, panel: ResultsPanel, qtbot: QtBot, name: str, export_format: ExportFormat
    ) -> None:
        """Each button emits ``export_requested`` with its own format."""
        panel.show_datasets((self._dataset("Links", 1),))
        with qtbot.waitSignal(panel.export_requested) as blocker:
            QTest.mouseClick(self._child(panel, QPushButton, name), LEFT)
        assert blocker.args == [export_format]


class TestResultsPanelRefusal(ResultsPanelChecks):
    """Checks the view that explains a robots.txt refusal."""

    def test_refusal_shows_the_address_and_the_rule(self, panel: ResultsPanel) -> None:
        """The refusal names the address, the robots.txt and its rule, in its own tab."""
        panel.show_datasets((self._dataset("Links", 1),))
        panel.show_refusal(BLOCKED)
        assert self._tab_texts(panel) == ["Live preview", "Refused by robots.txt"]
        assert self._child(panel, QWidget, "refusalView").isVisibleTo(panel)
        address = self._child(panel, QLabel, "refusalAddress")
        rule = self._child(panel, QPlainTextEdit, "refusalRule")
        source = self._child(panel, QLabel, "refusalRuleLabel")
        assert isinstance(address, QLabel) and isinstance(rule, QPlainTextEdit)
        assert isinstance(source, QLabel)
        assert address.text() == REFUSED_ADDRESS
        assert rule.toPlainText() == RULE
        assert ROBOTS_URL in source.text()
        assert panel.datasets() == ()

    def test_refusal_says_nothing_was_downloaded(self, panel: ResultsPanel) -> None:
        """The view states plainly that nothing was downloaded."""
        panel.show_refusal(BLOCKED)
        explanation = self._child(panel, QLabel, "refusalExplanation")
        assert isinstance(explanation, QLabel)
        assert "nothing was downloaded" in explanation.text()

    def test_refusal_disables_export(self, panel: ResultsPanel) -> None:
        """After a refusal there is nothing to export."""
        panel.show_datasets((self._dataset("Links", 1),))
        panel.show_refusal(BLOCKED)
        assert not any(self._child(panel, QPushButton, name).isEnabled() for name, _ in EXPORT_BUTTONS)

    def test_new_datasets_hide_the_refusal(self, panel: ResultsPanel) -> None:
        """Results of a later run replace the refusal."""
        panel.show_refusal(BLOCKED)
        panel.show_datasets((self._dataset("Links", 1),))
        assert self._tab_texts(panel) == ["Live preview", "Links (1)"]
        assert not self._child(panel, QWidget, "refusalView").isVisibleTo(panel)

    def test_an_allowed_verdict_is_refused(self, panel: ResultsPanel) -> None:
        """Only a refusal can be shown as one."""
        allowed = RobotsVerdict(PAGE, True, "https://books.toscrape.com/robots.txt", "")
        with pytest.raises(ValueError, match="allows"):
            panel.show_refusal(allowed)

    def test_view_robots_txt_opens_the_robots_address(
        self, panel: RecordingResultsPanel, qtbot: QtBot
    ) -> None:
        """"View robots.txt" opens the robots.txt that refused the address, nothing else."""
        panel.show_refusal(BLOCKED)
        button = self._child(panel, QPushButton, "viewRobotsButton")
        assert button.isVisibleTo(panel)
        QTest.mouseClick(button, LEFT)
        assert panel.opened == [ROBOTS_URL]

    @pytest.mark.parametrize("robots_url", ["", "   ", "ftp://example.com/robots.txt", "robots.txt"])
    def test_view_robots_txt_is_hidden_without_a_web_address(
        self, panel: RecordingResultsPanel, robots_url: str
    ) -> None:
        """A verdict naming no http or https robots.txt address hides the button."""
        panel.show_refusal(RobotsVerdict(REFUSED_ADDRESS, False, robots_url, RULE))
        assert not self._child(panel, QPushButton, "viewRobotsButton").isVisibleTo(panel)
        assert self._child(panel, QPushButton, "anotherAddressButton").isVisibleTo(panel)
        panel.open_robots_txt()
        assert panel.opened == []

    def test_a_later_refusal_shows_the_button_again(self, panel: RecordingResultsPanel) -> None:
        """The button follows the verdict shown last."""
        panel.show_refusal(RobotsVerdict(REFUSED_ADDRESS, False, "", RULE))
        panel.show_refusal(BLOCKED)
        assert self._child(panel, QPushButton, "viewRobotsButton").isVisibleTo(panel)

    def test_enter_another_address_is_announced(self, panel: ResultsPanel, qtbot: QtBot) -> None:
        """"Enter another address" asks for the address field."""
        panel.show_refusal(BLOCKED)
        with qtbot.waitSignal(panel.new_address_requested):
            QTest.mouseClick(self._child(panel, QPushButton, "anotherAddressButton"), LEFT)

    @pytest.mark.parametrize(
        "address", ["ftp://example.com/robots.txt", "file:///C:/robots.txt", "", "example.com"]
    )
    def test_only_web_addresses_are_opened(
        self, preview: PreviewPanel, qtbot: QtBot, downloads: Path, address: str
    ) -> None:
        """The real panel refuses to open anything but an http or https address."""
        real = ResultsPanel(preview, ThumbnailCache(downloads))
        qtbot.addWidget(real)
        assert not real.open_in_browser(address)


class TestResultsPanelSaveFiles(ResultsPanelChecks):
    """Checks "Save files", the dataset in view, and replacing a dataset."""

    def test_button_follows_the_export_buttons_with_a_tooltip(
        self, panel: ResultsPanel, qtbot: QtBot
    ) -> None:
        """"Save files" sits right of the export buttons, set apart, and says what it does."""
        panel.resize(PANEL_WIDTH, PANEL_HEIGHT)
        panel.show_datasets((IMAGES,))
        panel.show()
        qtbot.waitExposed(panel)
        button = self._child(panel, QPushButton, "saveFilesButton")
        separator = self._child(panel, QFrame, "saveFilesSeparator")
        sqlite = self._child(panel, QPushButton, "exportSqliteButton")
        assert isinstance(button, QPushButton)
        assert button.text() == "Save files"
        assert button.toolTip() == SAVE_FILES_TOOLTIP
        assert button.isVisible()
        assert sqlite.geometry().right() < separator.geometry().left()
        assert separator.geometry().right() < button.geometry().left()

    def test_button_needs_an_address_column(self, panel: ResultsPanel) -> None:
        """Data alone is not enough; the button works once address columns are named."""
        button = self._child(panel, QPushButton, "saveFilesButton")
        assert not button.isEnabled()
        panel.show_datasets((IMAGES,))
        assert not button.isEnabled()
        panel.set_download_columns(("src",))
        assert button.isEnabled()
        panel.set_download_columns(())
        assert not button.isEnabled()

    def test_another_tab_forgets_the_columns(self, panel: ResultsPanel, qtbot: QtBot) -> None:
        """Changing tabs disables the button and asks for the new dataset's columns."""
        panel.show_datasets((IMAGES, self._dataset("Links", 2)))
        panel.set_download_columns(("src",))
        with qtbot.waitSignal(panel.current_dataset_changed):
            self._tabs(panel).setCurrentIndex(2)
        assert panel.current_dataset() == self._dataset("Links", 2)
        assert not self._child(panel, QPushButton, "saveFilesButton").isEnabled()

    def test_a_dataset_without_rows_cannot_save(self, panel: ResultsPanel) -> None:
        """A dataset with no rows keeps the button off, whatever its columns."""
        empty = Dataset("Images", DatasetKind.IMAGES, ("page_url", "src"), ())
        panel.show_datasets((empty,))
        panel.set_download_columns(("src",))
        assert not self._child(panel, QPushButton, "saveFilesButton").isEnabled()

    def test_button_is_off_while_running(self, panel: ResultsPanel) -> None:
        """Nothing can be saved while a run or a download goes on."""
        panel.show_datasets((IMAGES,))
        panel.set_download_columns(("src",))
        panel.set_running(True)
        assert not self._child(panel, QPushButton, "saveFilesButton").isEnabled()
        panel.set_running(False)
        assert self._child(panel, QPushButton, "saveFilesButton").isEnabled()

    def test_columns_of_another_dataset_are_refused(self, panel: ResultsPanel) -> None:
        """Only columns of the dataset in view can be named."""
        panel.show_datasets((IMAGES,))
        with pytest.raises(ValueError, match="href"):
            panel.set_download_columns(("href",))
        panel.clear()
        with pytest.raises(ValueError, match="src"):
            panel.set_download_columns(("src",))

    def test_current_dataset_follows_the_tab(self, panel: ResultsPanel) -> None:
        """The dataset in view is the selected dataset tab's; ``None`` on any other tab."""
        assert panel.current_dataset() is None
        links = self._dataset("Links", 1)
        panel.show_datasets((IMAGES, links))
        assert panel.current_dataset() == IMAGES
        self._tabs(panel).setCurrentIndex(2)
        assert panel.current_dataset() == links
        self._tabs(panel).setCurrentIndex(0)
        assert panel.current_dataset() is None
        panel.show_refusal(BLOCKED)
        assert panel.current_dataset() is None

    def test_button_announces_the_download(self, panel: ResultsPanel, qtbot: QtBot) -> None:
        """Pressing "Save files" emits ``download_requested``."""
        panel.show_datasets((IMAGES,))
        panel.set_download_columns(("src",))
        with qtbot.waitSignal(panel.download_requested):
            QTest.mouseClick(self._child(panel, QPushButton, "saveFilesButton"), LEFT)

    def test_replaced_dataset_shows_its_new_column_in_the_same_tab(
        self, panel: ResultsPanel, qtbot: QtBot
    ) -> None:
        """The new version takes the old one's place and tab, which stays in view."""
        links = self._dataset("Links", 1)
        panel.show_datasets((links, IMAGES))
        self._tabs(panel).setCurrentIndex(2)
        panel.set_download_columns(("src",))
        with qtbot.waitSignal(panel.current_dataset_changed):
            panel.replace_dataset(SAVED_IMAGES)
        assert self._tabs(panel).currentIndex() == 2
        assert self._tab_texts(panel) == ["Live preview", "Links (1)", "Images (2)"]
        assert panel.datasets() == (links, SAVED_IMAGES)
        assert panel.current_dataset() == SAVED_IMAGES
        tables = panel.findChildren(QTableView, "datasetTable")
        tables = [table for table in tables if table.isVisibleTo(panel)]
        assert len(tables) == 1
        model = tables[0].model()
        assert model.columnCount() == 4
        assert model.headerData(3, Qt.Orientation.Horizontal) == "file"
        summary = self._child(panel, QLabel, "datasetSummary")
        assert isinstance(summary, QLabel)
        assert summary.text() == "Images: 2 rows, 4 columns"
        assert not self._child(panel, QPushButton, "saveFilesButton").isEnabled()

    def test_replacing_while_the_preview_is_in_view_keeps_it(
        self, panel: ResultsPanel, preview: PreviewPanel
    ) -> None:
        """A user watching the live preview is not pulled away by a replaced dataset."""
        panel.show_datasets((IMAGES,))
        self._tabs(panel).setCurrentIndex(0)
        panel.replace_dataset(SAVED_IMAGES)
        assert self._tabs(panel).currentIndex() == 0
        assert preview.isVisibleTo(panel)
        assert panel.datasets() == (SAVED_IMAGES,)

    def test_replacing_an_unknown_dataset_is_refused(self, panel: ResultsPanel) -> None:
        """Only a dataset that is shown can be replaced."""
        panel.show_datasets((self._dataset("Links", 1),))
        with pytest.raises(ValueError, match="Images"):
            panel.replace_dataset(SAVED_IMAGES)


class TestResultsPanelPictures(ResultsPanelChecks):
    """Checks how a table of saved pictures is laid out, and the tabs brought into view."""

    @staticmethod
    def _saved_images(downloads: Path, rows: int) -> Dataset:
        """An Images dataset with a ``file`` column of real pictures in the downloads folder."""
        cells: list[tuple[str, ...]] = []
        for number in range(rows):
            path = downloads / "Images_1" / f"picture-{number}.png"
            path.parent.mkdir(parents=True, exist_ok=True)
            image = QImage(PICTURE_SIZE, QImage.Format.Format_RGB32)
            image.fill(QColor("#336699"))
            assert image.save(str(path))
            cells.append((PAGE, PICTURE, f"Cover {number}", str(path)))
        return Dataset("Images", DatasetKind.IMAGES, ("page_url", "src", "alt", "file"), tuple(cells))

    @staticmethod
    def _table(panel: ResultsPanel, index: int) -> QTableView:
        """The table view of the dataset at one position, brought into view."""
        names = [dataset.name for dataset in panel.datasets()]
        assert 0 <= index < len(names)
        panel.select_dataset(names[index])
        tables = panel.findChildren(QTableView, "datasetTable")
        shown = [table for table in tables if table.isVisibleTo(panel)]
        assert len(shown) == 1
        return shown[0]

    def test_picture_column_comes_first_with_tall_rows(
        self, panel: ResultsPanel, downloads: Path
    ) -> None:
        """The ``file`` column is shown first, wide enough, with rows tall enough for a picture."""
        panel.show_datasets((self._saved_images(downloads, 2),))
        table = self._table(panel, 0)
        header = table.horizontalHeader()
        assert header.logicalIndex(0) == 3
        assert header.sectionSize(3) >= PICTURE_COLUMN_WIDTH
        assert table.verticalHeader().defaultSectionSize() == PICTURE_ROW_HEIGHT
        assert table.rowHeight(0) == PICTURE_ROW_HEIGHT
        assert panel.datasets()[0].columns == ("page_url", "src", "alt", "file")

    def test_plain_tables_look_as_before_after_pictures(
        self, panel: ResultsPanel, downloads: Path
    ) -> None:
        """A table view reused for a dataset without pictures gets back its order and rows."""
        panel.show_datasets((self._saved_images(downloads, 1),))
        panel.show_datasets((self._dataset("Links", 3),))
        table = self._table(panel, 0)
        header = table.horizontalHeader()
        assert [header.logicalIndex(visual) for visual in range(header.count())] == [0, 1]
        assert table.verticalHeader().defaultSectionSize() < PICTURE_ROW_HEIGHT

    def test_replaced_dataset_with_pictures_is_laid_out(
        self, panel: ResultsPanel, downloads: Path
    ) -> None:
        """When the saved files come back, the replaced table shows the pictures first."""
        images = self._saved_images(downloads, 2)
        plain = Dataset("Images", DatasetKind.IMAGES, ("page_url", "src", "alt"), tuple(
            row[:3] for row in images.rows
        ))
        panel.show_datasets((self._dataset("Links", 1), plain))
        panel.select_dataset("Images")
        panel.replace_dataset(images)
        table = self._table(panel, 1)
        assert table.horizontalHeader().logicalIndex(0) == 3
        assert table.rowHeight(1) == PICTURE_ROW_HEIGHT

    def test_show_preview_and_select_dataset(self, panel: ResultsPanel) -> None:
        """``show_preview`` brings Live preview into view, ``select_dataset`` a named tab."""
        panel.show_datasets((self._dataset("Links", 1), self._dataset("Headings", 2)))
        panel.show_preview()
        assert self._tabs(panel).currentIndex() == 0
        assert panel.current_dataset() is None
        panel.select_dataset("Headings")
        assert self._tabs(panel).currentIndex() == 2
        current = panel.current_dataset()
        assert current is not None and current.name == "Headings"
        with pytest.raises(ValueError, match="no dataset named 'Images'"):
            panel.select_dataset("Images")

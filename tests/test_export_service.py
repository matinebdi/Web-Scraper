import os
import sys
from pathlib import Path
from typing import Final

import pytest
from scrapelab.core.errors import ExportError
from scrapelab.core.exporters.csv_exporter import CsvExporter
from scrapelab.core.exporters.export_service import ExportService
from scrapelab.core.exporters.exporter import Exporter
from scrapelab.core.limits import MAX_DATASETS, MAX_ROWS_PER_DATASET
from scrapelab.core.models import Dataset, DatasetKind, ExportFormat

PAGE: Final[str] = "https://example.com/"
BOOKS: Final[Dataset] = Dataset(
    "Books", DatasetKind.TABLE, ("page_url", "title"), ((PAGE, "A Light in the Attic"),)
)
SPARE_DRIVES: Final[tuple[str, ...]] = ("Q:", "R:")


class RecordingExporter(Exporter):
    """Fake exporter that records each call and writes nothing.

    Attributes:
        calls: The datasets and target of every call, in order.
    """

    def __init__(self) -> None:
        """Create an exporter that has not been called yet."""
        self.calls: list[tuple[tuple[Dataset, ...], Path]] = []

    def export(self, datasets: tuple[Dataset, ...], target: Path) -> tuple[Path, ...]:
        """Record the call.

        Args:
            datasets: The datasets that would be written.
            target: The file that would be written.

        Returns:
            The target, as if it had been written.
        """
        self.calls.append((datasets, target))
        return (target,)


class TestExportService:
    """Behaviour of ExportService: choosing the exporter and keeping targets in the folder."""

    def test_relative_target_is_resolved_inside_root(self, tmp_path: Path) -> None:
        """A relative target is taken relative to the export folder."""
        exporter = RecordingExporter()
        service = ExportService(tmp_path, {ExportFormat.CSV: exporter})
        written = service.export((BOOKS,), ExportFormat.CSV, Path("sub") / "out.csv")
        expected = tmp_path.resolve() / "sub" / "out.csv"
        assert written == (expected,)
        assert exporter.calls == [((BOOKS,), expected)]

    def test_absolute_target_inside_root_is_accepted(self, tmp_path: Path) -> None:
        """An absolute path inside the folder, even through a harmless ``..``, is accepted."""
        exporter = RecordingExporter()
        service = ExportService(tmp_path, {ExportFormat.JSON: exporter})
        target = tmp_path / "a" / ".." / "out.json"
        assert service.export((BOOKS,), ExportFormat.JSON, target) == (
            tmp_path.resolve() / "out.json",
        )

    @pytest.mark.parametrize(
        "relative", ["../outside.csv", "sub/../../outside.csv", "../" + "x/" * 3 + "../out.csv"]
    )
    def test_dot_dot_escape_is_refused(self, tmp_path: Path, relative: str) -> None:
        """A target that leaves the folder through ``..`` is refused before any export."""
        exporter = RecordingExporter()
        service = ExportService(tmp_path / "root", {ExportFormat.CSV: exporter})
        with pytest.raises(ExportError, match="outside"):
            service.export((BOOKS,), ExportFormat.CSV, Path(relative))
        with pytest.raises(ExportError, match="outside"):
            service.export((BOOKS,), ExportFormat.CSV, tmp_path / "root" / relative)
        assert exporter.calls == []

    def test_absolute_target_outside_root_is_refused(self, tmp_path: Path) -> None:
        """A sibling folder that merely shares the root's name as a prefix is outside."""
        exporter = RecordingExporter()
        service = ExportService(tmp_path / "root", {ExportFormat.CSV: exporter})
        with pytest.raises(ExportError, match="outside"):
            service.export((BOOKS,), ExportFormat.CSV, tmp_path / "root-other" / "out.csv")
        assert exporter.calls == []

    @pytest.mark.skipif(sys.platform != "win32", reason="drive letters exist only on Windows")
    def test_target_on_another_drive_is_refused(self, tmp_path: Path) -> None:
        """A path on another drive is outside the folder, whatever its folders are called."""
        exporter = RecordingExporter()
        service = ExportService(tmp_path, {ExportFormat.CSV: exporter})
        drive = next(name for name in SPARE_DRIVES if name != tmp_path.resolve().drive)
        with pytest.raises(ExportError):
            service.export((BOOKS,), ExportFormat.CSV, Path(f"{drive}/out.csv"))
        with pytest.raises(ExportError):
            service.export((BOOKS,), ExportFormat.CSV, Path(f"{drive}out.csv"))
        assert exporter.calls == []

    def test_link_leading_out_of_root_is_refused(self, tmp_path: Path) -> None:
        """A symbolic link inside the folder that points outside it is followed and refused."""
        root = tmp_path / "root"
        root.mkdir()
        (tmp_path / "outside").mkdir()
        try:
            os.symlink(tmp_path / "outside", root / "link", target_is_directory=True)
        except OSError:
            pytest.skip("this system does not allow creating symbolic links")
        service = ExportService(root, {ExportFormat.CSV: RecordingExporter()})
        with pytest.raises(ExportError, match="outside"):
            service.export((BOOKS,), ExportFormat.CSV, Path("link") / "out.csv")

    def test_root_itself_is_refused(self, tmp_path: Path) -> None:
        """The export folder is not a file and cannot be the target."""
        service = ExportService(tmp_path, {ExportFormat.CSV: RecordingExporter()})
        with pytest.raises(ExportError):
            service.export((BOOKS,), ExportFormat.CSV, tmp_path)
        with pytest.raises(ExportError):
            service.export((BOOKS,), ExportFormat.CSV, Path("."))

    def test_unregistered_format_is_refused(self, tmp_path: Path) -> None:
        """Asking for a format without an exporter is an export error."""
        service = ExportService(tmp_path, {ExportFormat.CSV: RecordingExporter()})
        with pytest.raises(ExportError, match="xlsx"):
            service.export((BOOKS,), ExportFormat.XLSX, Path("out.xlsx"))

    def test_no_datasets_is_refused(self, tmp_path: Path) -> None:
        """Exporting nothing is refused before the exporter is called."""
        exporter = RecordingExporter()
        service = ExportService(tmp_path, {ExportFormat.CSV: exporter})
        with pytest.raises(ExportError):
            service.export((), ExportFormat.CSV, Path("out.csv"))
        assert exporter.calls == []

    def test_too_many_datasets_are_refused(self, tmp_path: Path) -> None:
        """More than ``MAX_DATASETS`` datasets is over the declared limit."""
        service = ExportService(tmp_path, {ExportFormat.CSV: RecordingExporter()})
        with pytest.raises(ExportError, match=str(MAX_DATASETS)):
            service.export((BOOKS,) * (MAX_DATASETS + 1), ExportFormat.CSV, Path("out.csv"))

    def test_too_many_rows_are_refused(self, tmp_path: Path) -> None:
        """A dataset with more than ``MAX_ROWS_PER_DATASET`` rows is over the declared limit."""
        rows = ((PAGE,),) * (MAX_ROWS_PER_DATASET + 1)
        huge = Dataset("Huge", DatasetKind.TABLE, ("page_url",), rows)
        service = ExportService(tmp_path, {ExportFormat.CSV: RecordingExporter()})
        with pytest.raises(ExportError, match="rows"):
            service.export((huge,), ExportFormat.CSV, Path("out.csv"))

    def test_root_is_resolved_and_read_only(self, tmp_path: Path) -> None:
        """``root`` is the absolute, resolved folder and cannot be reassigned."""
        service = ExportService(tmp_path / "a" / "..", {ExportFormat.CSV: RecordingExporter()})
        assert service.root == tmp_path.resolve()
        with pytest.raises(AttributeError):
            service.root = tmp_path.parent  # type: ignore[misc]  # proves the property refuses it

    def test_exporters_are_required(self, tmp_path: Path) -> None:
        """A service with no exporter at all is a wiring mistake."""
        with pytest.raises(ValueError, match="exporter"):
            ExportService(tmp_path, {})

    def test_real_exporter_writes_inside_root(self, tmp_path: Path) -> None:
        """Wired to a real exporter, the service writes the file and returns its path."""
        service = ExportService(tmp_path, {ExportFormat.CSV: CsvExporter()})
        written = service.export((BOOKS,), ExportFormat.CSV, Path("books.csv"))
        assert written == (tmp_path.resolve() / "books.csv",)
        assert written[0].is_file()

    def test_missing_folders_are_created_inside_root(self, tmp_path: Path) -> None:
        """A target in folders that do not exist yet gets them, inside the export folder."""
        service = ExportService(tmp_path, {ExportFormat.CSV: CsvExporter()})
        written = service.export((BOOKS,), ExportFormat.CSV, Path("2026") / "12" / "books.csv")
        assert written == (tmp_path.resolve() / "2026" / "12" / "books.csv",)
        assert written[0].is_file()

    def test_folder_that_cannot_be_created_is_worded_plainly(self, tmp_path: Path) -> None:
        """A file where a folder is needed is reported in plain words, nothing written."""
        (tmp_path / "taken").write_text("a file", encoding="utf-8")
        service = ExportService(tmp_path, {ExportFormat.CSV: CsvExporter()})
        with pytest.raises(ExportError, match="a file has that name") as caught:
            service.export((BOOKS,), ExportFormat.CSV, Path("taken") / "books.csv")
        assert "Errno" not in str(caught.value)

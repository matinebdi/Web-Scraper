from pathlib import Path

import pytest

from scrapelab.core.errors import ExportError
from scrapelab.core.exporters.export_folder import ExportFolder


class TestExportFolder:
    """Behaviour of ExportFolder: files go inside one folder and nowhere else."""

    def test_root_is_resolved(self, tmp_path: Path) -> None:
        """The folder is kept as an absolute, resolved path."""
        folder = ExportFolder(tmp_path / "a" / ".." / "out")
        assert folder.root == (tmp_path / "out").resolve()

    def test_path_inside_is_resolved_and_kept(self, tmp_path: Path) -> None:
        """A relative path is taken inside the folder."""
        folder = ExportFolder(tmp_path)
        assert folder.confine(Path("sub") / "data.csv") == (tmp_path / "sub" / "data.csv").resolve()

    @pytest.mark.parametrize("target", [Path("."), Path("..") / "data.csv", Path("a/../../x.csv")])
    def test_root_itself_and_paths_outside_are_refused(self, tmp_path: Path, target: Path) -> None:
        """The folder itself, and anything reached through ``..`` beyond it, is refused."""
        folder = ExportFolder(tmp_path / "out")
        with pytest.raises(ExportError, match="outside the export folder"):
            folder.confine(target)

    def test_link_leading_out_is_refused(self, tmp_path: Path) -> None:
        """A path through a symbolic link that leaves the folder is refused."""
        root = tmp_path / "out"
        root.mkdir()
        outside = tmp_path / "elsewhere"
        outside.mkdir()
        try:
            (root / "link").symlink_to(outside, target_is_directory=True)
        except OSError:
            pytest.skip("this system does not let the test create a symbolic link")
        with pytest.raises(ExportError, match="outside the export folder"):
            ExportFolder(root).confine(Path("link") / "data.csv")

    def test_prepare_creates_missing_folders_inside(self, tmp_path: Path) -> None:
        """``prepare`` creates the parent folders of the target, inside the folder."""
        folder = ExportFolder(tmp_path / "out")
        prepared = folder.prepare(Path("2026") / "december" / "data.csv")
        assert prepared.parent.is_dir()
        assert prepared == (tmp_path / "out" / "2026" / "december" / "data.csv").resolve()
        assert not prepared.exists()

    def test_prepare_words_a_file_in_the_way_plainly(self, tmp_path: Path) -> None:
        """A file where a folder must be created is reported in plain words."""
        root = tmp_path / "out"
        root.mkdir()
        (root / "taken").write_text("a file", encoding="utf-8")
        with pytest.raises(ExportError, match="could not create the folder") as caught:
            ExportFolder(root).prepare(Path("taken") / "data.csv")
        assert "Errno" not in str(caught.value)
        assert "WinError" not in str(caught.value)

    def test_prepare_refuses_outside_paths_before_creating_anything(self, tmp_path: Path) -> None:
        """A path outside the folder is refused and no folder is created for it."""
        with pytest.raises(ExportError, match="outside the export folder"):
            ExportFolder(tmp_path / "out").prepare(Path("..") / "new" / "data.csv")
        assert not (tmp_path / "new").exists()

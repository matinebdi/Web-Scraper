from pathlib import Path
from typing import Final

from scrapelab.core.errors import ExportError


class ExportFolder:
    """A folder that files may be written into, and nowhere else.

    Every path is resolved first, following ``..`` and symbolic links, and must then lie
    strictly inside the folder. A path on another drive, outside the folder through
    ``..``, or reached through a link that leads out of the folder is refused before
    any file is touched. ``ExportService`` confines every target to its export folder
    with this rule, and ``CsvExporter`` confines the extra files it writes beside a
    target to the target's own folder the same way.

    Attributes:
        root: The folder, resolved to an absolute path.
    """

    def __init__(self, root: Path) -> None:
        """Create the rule for one folder; the folder need not exist yet.

        Args:
            root: The folder files must stay inside.

        Raises:
            ValueError: If ``root`` cannot be resolved.
        """
        try:
            resolved = root.resolve()
        except (OSError, RuntimeError) as error:
            raise ValueError(f"export folder {root} cannot be resolved") from error
        self._root: Final[Path] = resolved

    @property
    def root(self) -> Path:
        """The folder, resolved to an absolute path."""
        return self._root

    def confine(self, target: Path) -> Path:
        """Resolve a path and confirm it lies strictly inside the folder.

        Args:
            target: The path to check; a relative path is taken relative to ``root``.

        Returns:
            The resolved path, the one to write to.

        Raises:
            ExportError: If the path cannot be resolved, is ``root`` itself, or lies
                outside it.
        """
        try:
            resolved = (self._root / target).resolve()
        except (OSError, RuntimeError, ValueError) as error:
            raise ExportError(f"{target} is not a usable path") from error
        if resolved == self._root or not resolved.is_relative_to(self._root):
            raise ExportError(f"{target} is outside the export folder {self._root}")
        return resolved

    def prepare(self, target: Path) -> Path:
        """Confine a path, create its missing parent folders inside the folder, and check again.

        Args:
            target: The file about to be written; a relative path is taken relative to
                ``root``.

        Returns:
            The resolved path, whose folder now exists.

        Raises:
            ExportError: If the path is refused by ``confine``, or a folder cannot be
                created.
        """
        resolved = self.confine(target)
        try:
            resolved.parent.mkdir(parents=True, exist_ok=True)
        except FileExistsError as error:
            message = f"could not create the folder {resolved.parent}: a file has that name"
            raise ExportError(message) from error
        except PermissionError as error:
            message = f"could not create the folder {resolved.parent}: access was denied"
            raise ExportError(message) from error
        except OSError as error:
            message = f"could not create the folder {resolved.parent}: the system refused it"
            raise ExportError(message) from error
        # A folder created just now may be a link someone slipped in; check the path again.
        return self.confine(target)

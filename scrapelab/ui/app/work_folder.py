from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Final

WORK_FOLDER_VARIABLE: Final[str] = "SCRAPELAB_WORK"
RECIPES_NAME: Final[str] = "recipes"
HISTORY_NAME: Final[str] = "history.json"
EXPORTS_NAME: Final[str] = "exports"
DOWNLOADS_NAME: Final[str] = "downloads"


@dataclass(frozen=True, slots=True)
class WorkFolder:
    """The one folder that holds everything the application keeps.

    Recipes, the run history, exports and the files a run saves (the pictures among them)
    each have their place inside it: ``recipes``, ``history_file``, ``exports`` and
    ``downloads``. It is chosen on the command line, else by the ``SCRAPELAB_WORK``
    environment variable, else a default (``choose``), and made at start (``create``).

    Attributes:
        root: Absolute path of the work folder.
    """

    root: Path

    def __post_init__(self) -> None:
        """Reject a relative path, which would depend on where the program was started.

        Raises:
            ValueError: If ``root`` is not absolute.
        """
        if not self.root.is_absolute():
            raise ValueError(f"the work folder must be an absolute path, got {self.root}")

    @classmethod
    def choose(
        cls, argument: str | None, environment: Mapping[str, str], default: Path
    ) -> "WorkFolder":
        """Pick the work folder from the command line, the environment, or the default.

        Args:
            argument: The value of ``--work-dir``, or ``None`` when it was not given; a
                blank value counts as not given.
            environment: The process's environment variables, read for
                ``WORK_FOLDER_VARIABLE``; a blank value counts as not set.
            default: The folder used when neither names one.

        Returns:
            The chosen folder, with ``~`` expanded and made absolute; nothing is created.
        """
        text = (argument or "").strip() or environment.get(WORK_FOLDER_VARIABLE, "").strip()
        chosen = Path(text).expanduser() if text else default
        return cls(chosen.resolve())

    @property
    def recipes(self) -> Path:
        """Folder the recipes are saved in."""
        return self.root / RECIPES_NAME

    @property
    def history_file(self) -> Path:
        """File the run history is kept in."""
        return self.root / HISTORY_NAME

    @property
    def exports(self) -> Path:
        """Folder the exports are written in."""
        return self.root / EXPORTS_NAME

    @property
    def downloads(self) -> Path:
        """Folder the saved files and pictures go in."""
        return self.root / DOWNLOADS_NAME

    def create(self) -> None:
        """Make the work folder, with its parents, when it does not exist yet.

        Raises:
            ValueError: With a sentence for the user when the path is an existing file
                or the folder cannot be made.
        """
        if self.root.exists() and not self.root.is_dir():
            raise ValueError(f"the work folder {self.root} is a file; give a folder instead")
        try:
            self.root.mkdir(parents=True, exist_ok=True)
        except OSError as error:
            raise ValueError(f"the work folder {self.root} cannot be made: {error}") from error

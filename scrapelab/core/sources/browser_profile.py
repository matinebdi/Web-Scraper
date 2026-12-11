import logging
import shutil
import tempfile
import time
from pathlib import Path
from typing import Final

PROFILE_PREFIX: Final[str] = "scrapelab-chrome-"
PROFILE_REMOVE_ATTEMPTS: Final[int] = 5
PROFILE_REMOVE_PAUSE_SECONDS: Final[float] = 0.2
LOGGER: Final[logging.Logger] = logging.getLogger(__name__)


class BrowserProfile:
    """Owns the folder one browser keeps its session in, so nothing of it outlives the run.

    Creating the object makes a new, empty folder whose name starts with ``PROFILE_PREFIX``
    in the system's temporary folder (or in a given parent folder). Chrome is started on it
    and keeps its cookies and cache there; ``remove()`` deletes it with everything in it
    once the browser is closed. Windows releases a closed browser's files a moment late, so
    removing is tried at most ``PROFILE_REMOVE_ATTEMPTS`` times,
    ``PROFILE_REMOVE_PAUSE_SECONDS`` apart; a folder that still cannot be removed is a
    warning in Python's ``logging``, never an error.

    Attributes:
        folder: The profile folder.
    """

    def __init__(self, parent: Path | None = None) -> None:
        """Make a new, empty profile folder.

        Args:
            parent: Folder to make it in; None means the system's temporary folder.

        Raises:
            OSError: If the folder cannot be made.
        """
        made = tempfile.mkdtemp(prefix=PROFILE_PREFIX, dir=parent)
        self._folder: Final[Path] = Path(made)

    @property
    def folder(self) -> Path:
        """The profile folder."""
        return self._folder

    def remove(self) -> bool:
        """Delete the folder with everything in it; safe to call more than once.

        Returns:
            True when the folder is gone, False when it could not be removed (logged).
        """
        for attempt in range(1, PROFILE_REMOVE_ATTEMPTS + 1):
            if not self._folder.exists():
                return True
            try:
                shutil.rmtree(self._folder)
            except OSError as error:
                if attempt == PROFILE_REMOVE_ATTEMPTS:
                    message = "Chrome's profile folder %s could not be removed: %s"
                    LOGGER.warning(message, self._folder, error)
                    return False
                time.sleep(PROFILE_REMOVE_PAUSE_SECONDS)
        return not self._folder.exists()

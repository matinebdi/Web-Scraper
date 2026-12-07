import subprocess
import sys
from pathlib import Path
from typing import Final

PROJECT_FOLDER: Final[Path] = Path(__file__).resolve().parent.parent
PROBE_TIMEOUT_SECONDS: Final[float] = 120.0
PROBE: Final[str] = (
    "import importlib, pkgutil, sys\n"
    "import scrapelab.core as core\n"
    "names = [m.name for m in pkgutil.walk_packages(core.__path__, 'scrapelab.core.')]\n"
    "loaded = [importlib.import_module(name) for name in names]\n"
    "print(len(loaded), any(name.split('.')[0] == 'PySide6' for name in sys.modules))\n"
)


class TestCoreIsolation:
    """Checks that the core package can be used without Qt."""

    def test_importing_core_does_not_load_qt(self) -> None:
        """Importing every module under ``scrapelab.core`` in a fresh interpreter loads no PySide6."""
        completed = subprocess.run(  # noqa: S603 - fixed command, no outside input
            [sys.executable, "-c", PROBE],
            cwd=PROJECT_FOLDER,
            capture_output=True,
            text=True,
            timeout=PROBE_TIMEOUT_SECONDS,
            check=False,
        )
        assert completed.returncode == 0, completed.stderr
        module_count, qt_loaded = completed.stdout.split()
        assert int(module_count) >= 2
        assert qt_loaded == "False"

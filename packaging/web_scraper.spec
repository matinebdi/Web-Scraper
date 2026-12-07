# PyInstaller build description for the Windows application.
#
# Run from the project folder:
#   uv run pyinstaller packaging/web_scraper.spec --noconfirm
#
# Result: dist/WebScraper/WebScraper.exe with its libraries beside it (a "one-folder"
# build). The folder is the portable version, and packaging/web_scraper.iss wraps the
# same folder into the installer. Google Chrome is not bundled; it is only needed for
# JavaScript pages and the live preview.

from pathlib import Path

from PyInstaller.utils.hooks import collect_submodules

PROJECT = Path(SPECPATH).parent

analysis = Analysis(
    [str(PROJECT / "main.py")],
    pathex=[str(PROJECT)],
    binaries=[],
    datas=[],
    # Selenium loads its browser modules by name when they are first used, so PyInstaller
    # cannot see them by reading the imports.
    hiddenimports=collect_submodules("selenium"),
    excludes=["pytest", "pytestqt", "bs4", "tkinter"],
    noarchive=False,
)

# Left out to keep the download small: Selenium's driver finder for other systems, Qt's
# own interface translations (the application is in English) and the software OpenGL
# fallback (the window is drawn without OpenGL).
UNNEEDED = (
    "selenium/webdriver/common/linux",
    "selenium/webdriver/common/macos",
    "PySide6/translations",
    "opengl32sw.dll",
)


def is_needed(entry):
    """Tell whether a collected file belongs in the Windows build."""
    name = entry[0].replace("\\", "/")
    return not any(part in name for part in UNNEEDED)


analysis.datas = [entry for entry in analysis.datas if is_needed(entry)]
analysis.binaries = [entry for entry in analysis.binaries if is_needed(entry)]

archive = PYZ(analysis.pure)

executable = EXE(
    archive,
    analysis.scripts,
    [],
    exclude_binaries=True,
    name="WebScraper",
    icon=str(PROJECT / "packaging" / "web_scraper.ico"),
    console=False,
    upx=False,
)

folder = COLLECT(
    executable,
    analysis.binaries,
    analysis.datas,
    name="WebScraper",
    upx=False,
)

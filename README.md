# Web Scraper

An educational desktop application for scraping a website without writing code. You paste a page address, choose what to extract, and export the result.

The project is a course exercise. It is built to be polite to the sites it visits, and it is not meant for scraping at scale.

**Status: version 0.1.0.** The window, the command-line mode and the Windows installer all work. The tests run offline.

## What it does

- **Auto-detect:** tables, links, images, headings, metadata and JSON-LD on a page.
- **Custom selectors:** one record per item, with one CSS selector per field. A field that reads the `src` of an image gives the picture's real address, also when the page fills it in later with a script.
- **Pick on the page:** in "My selectors", press **Pick on the page**. Chrome opens the page in its own window and outlines the part under the pointer; click the one you want. When that part repeats on the page (a product card, a row), the item selector matches every one of them; a part that stands alone, such as a page title, is taken by itself. The fields are proposed for you, up to eight: the whole text, the heading, the first link, the first image, and the labelled pieces of text such as a price. Rename or remove them as you like, then press Run.
- **Several pages:** follows a next-page link or an address pattern containing `{page}`, up to a declared page limit.
- **Chrome at work, in view:** pages are loaded with Chrome, so content built by JavaScript is read too. You choose how: shown as live pictures inside the window (the starting choice), in a real Chrome window on your screen, or a fast plain download without a browser.
- **Sign in first:** for a site that needs an account, also with a second step by code or phone, tick "Sign in first". Chrome opens in its own window, you sign in yourself, press Continue, and the run reads the pages as you see them.
- **Pictures and files:** the images a run finds are fetched and shown in the Images table. Each image is listed with the heading of the block it stands in, so a product card gives its name next to its picture. **Save files** fetches the files behind any column of addresses. They are kept in the `downloads` folder of the work folder, and every export gets a `file` column with the path of each saved file.
- **Export:** CSV, JSON, Excel (`.xlsx`) and SQLite.
- **Recipes and history:** save a set of settings to run again, and see past runs.
- **Activity log and themes:** a log below the panels says what the run is doing, page by page, and what it refused and why. The ☼ button switches between the light and the dark theme.
- **Work folder:** everything the application writes is in one folder, `scrapelab` in your home folder by default: pictures and files in `downloads`, exports in `exports`, beside the recipes and the history. The **Work folder** button opens it. `--work-dir PATH` or the environment variable `SCRAPELAB_WORK` choose another folder.

## A first run

1. Paste an address in **Page address**, for example `https://books.toscrape.com/`, and press **Analyse**. The application reads the site's robots.txt and says whether the page is allowed.
2. Leave **Auto-detect** on to get the page's tables, links, images, headings and metadata. For your own records, choose **My selectors** and press **Pick on the page**, or type the selectors yourself.
3. To read several pages, fill in **Next-page link** (on that site, `li.next a`) and raise **Max pages**.
4. Press **Run**. The **Live preview** tab shows Chrome loading and scrolling each page; the results arrive in one tab per table.
5. Use **Export** for CSV, JSON, Excel or SQLite, and **Save files** to keep the files behind a column of addresses. **Work folder** opens the folder where all of it is kept.

[`docs/demo-script.md`](docs/demo-script.md) has nine such walks, step by step.

## Rules it keeps

- **robots.txt is obeyed strictly.** Every address the application requests is checked first, including each step of a redirect. A disallowed address is refused, nothing is downloaded from it, and the rule that blocked it is shown. If robots.txt cannot be read, nothing is requested. When a site's robots.txt address redirects to another site, the redirect is followed over https, as the standard asks. An address written with an encoded slash or a backslash is refused outright, because sites and browsers read those differently from robots.txt.
- **One site per run.** The application reads pages only from the site of the start address: same host, same scheme and same port (the one change allowed is the usual upgrade from `http` to `https`). Links and redirects that lead anywhere else are refused.
- **A pause between pages** of at least one second, and at most 50 pages per run.
- **Files follow the same rules as pages.** robots.txt is asked for each file and each redirect, a file on another site is left alone and counted, and a link that answers with a web page is not saved. Pictures are the one exception to the one-site rule: most sites keep them on a separate image server, so the pictures of the Images table may also come from up to 8 other sites, over https only, and each of those sites has its own robots.txt asked first. One download saves at most 200 files, 20 MB each and 500 MB in all, with a short pause between files. On Windows a saved file is marked as downloaded from the Internet, as a browser would mark it, so Windows warns before a saved program is opened.
- **Every wait has a time limit**, and Stop works while a page is still loading.
- **Every limit is declared** as a named constant, most of them in [`scrapelab/core/limits.py`](scrapelab/core/limits.py), and explained in [`docs/structure.md`](docs/structure.md).

### What the rules do not cover

- **In Chrome mode, the browser loads what the page asks for.** Images, scripts and fonts hosted elsewhere are requested by Chrome, as in any browser. Chrome also follows a redirect by itself, whether the server sends it or the page does, so the request to the new address has been made by the time the application can check it. The application then checks that address against the site boundary and robots.txt, and if either refuses it, the page is never read or kept and the run stops there. One picture of such a page may appear in the live preview.
- **robots.txt is read the way the standard says.** A server that answers two different spellings of an address with the same page, for example upper and lower case, is not second-guessed.
- **Pictures a page draws from a style sheet are not listed.** The Images table lists `<img>` pictures, including those a script fills in later (lazy loading, `srcset`, `<picture>`), and backgrounds written on the element itself. A background set in a separate style sheet is not found.
- **Signing in is yours to do.** With "Sign in first", Chrome opens in its own window on the start address and the run waits, up to ten minutes, until you press Continue. The application does not see or keep what you type, and Chrome's session is thrown away after the run. Some sites refuse to sign in a browser that is driven by a program; the application does not try to get around that. Reading pages behind a sign-in is subject to that site's terms.
- **In its own window, Chrome is yours to touch.** The run reads the page that window shows, so leave it alone while it works. The address the page ended on is checked against the one-site rule and robots.txt before the page is read.
- **While picking, the click is taken by the application.** No link is followed and no button pressed on the page; the page is checked against robots.txt before Chrome loads it, as for a run. Chrome waits up to five minutes for the click, then closes. The selectors are written from the tag and class names of the page, so a field can get an odd name; a page that changes its class names needs a new pick.
- **Host names are compared as written.** The application does not look up where a name points, so two names for the same server count as two sites.

## Setup

There are two ways to get the application:

- **On Windows, with the installer:** no Python and no terminal are needed. See [Install on Windows](#install-on-windows) just below.
- **From the source, on Windows, Linux or macOS:** the numbered steps after it.

### Install on Windows

1. Download [**WebScraper-Setup.exe**](https://github.com/matinebdi/Web-Scraper/releases/latest/download/WebScraper-Setup.exe) (about 34 MB), from the [latest release](https://github.com/matinebdi/Web-Scraper/releases/latest).
2. Run it. Windows may say the publisher is unknown, because the file is not signed: choose **More info**, then **Run anyway**. It installs for your account only and asks for no administrator rights.
3. Start **Web Scraper** from the Start menu.

Install [Google Chrome](https://www.google.com/chrome/) too if the computer does not have it; without it, choose "Fast, no browser" in the window. To update, close Web Scraper and run a newer installer over the old one. To remove it, use **Installed apps** in Windows settings; the work folder with your results is left in place.

### 1. Install the tools

| Tool | What it is for | Needed? |
| --- | --- | --- |
| [uv](https://docs.astral.sh/uv/getting-started/installation/) | installs Python and the project's packages | yes |
| [Git](https://git-scm.com/downloads) | gets the code | or download the repository as a ZIP from GitHub |
| [Google Chrome](https://www.google.com/chrome/) | pages built by JavaScript, "Sign in first", "Pick on the page" | no: without it, choose "Fast, no browser" |

To install uv:

```sh
# Windows, in PowerShell
powershell -ExecutionPolicy ByPass -c "irm https://astral.sh/uv/install.ps1 | iex"

# Linux and macOS
curl -LsSf https://astral.sh/uv/install.sh | sh
```

Python itself does not need to be installed: uv reads `.python-version` (3.11) and downloads that version if the computer does not have it. Close and reopen the terminal after installing uv, so that the `uv` command is found.

### 2. Get the code and install

```sh
git clone https://github.com/matinebdi/Web-Scraper.git
cd Web-Scraper
uv sync
```

`uv sync` creates the project's own environment in `.venv`, with the exact package versions of `uv.lock`, including the test and build tools. It does not touch any other Python on the computer. Run it again after each `git pull`.

### 3. Check that it works

```sh
uv run pytest -m "not browser"                                 # the offline tests, a few minutes, no Chrome
uv run python main.py --headless https://books.toscrape.com/   # one real page, printed in the terminal
uv run python main.py                                          # the window
```

The first run in Chrome mode needs an internet connection: Selenium fetches the `chromedriver` that matches the installed Chrome by itself and keeps it for later runs.

### If something goes wrong

- **`uv` is not recognised:** reopen the terminal, or the editor that holds it, after installing uv.
- **"Chrome not found" or a chromedriver error:** install Google Chrome, or choose "Fast, no browser" in the window.
- **Running scripts is disabled (PowerShell):** use the uv install command above as written; it passes `-ExecutionPolicy ByPass` for that one command only.
- **The window does not open on Linux:** Qt needs the usual desktop libraries; on Debian or Ubuntu, `sudo apt install libxkbcommon-x11-0 libxcb-cursor0` is the common fix.

## Running

```sh
uv run python main.py                                          # the window
uv run python main.py --headless https://books.toscrape.com/   # one page, printed in the terminal
uv run python main.py --headless https://books.toscrape.com/ --max-pages 3 --next "li.next a"
uv run python main.py --work-dir ~/scrapelab-demo              # the window, with another work folder
```

In the terminal mode, `--max-pages` sets how many pages to visit and `--next` says how to reach the next one: a CSS selector for the next-page link, or an address pattern containing `{page}`. The exit code is 0 only when the run completed.

Recipes, run history, exports and saved files are kept in the work folder: `scrapelab` in your home folder, unless `--work-dir PATH` or the environment variable `SCRAPELAB_WORK` names another one.

## Browse a SQLite export with Docker

The `docker` folder builds a small image, `webscraper-sqlite`, that shows the newest SQLite export of the work folder in your browser, read-only. Docker Desktop must be running. From inside the `docker` folder:

```sh
docker compose up -d --build --wait   # start, then open http://127.0.0.1:8765/
docker compose down                   # stop
```

Export to SQLite from the application first. [`docker/README.md`](docker/README.md) says how to open another work folder or a particular export.

## Windows installer

The installer of each version is attached to its [release](https://github.com/matinebdi/Web-Scraper/releases) on GitHub; it is not stored among the files of the repository. To build it yourself from the source, with the portable folder:

```sh
uv run pyinstaller packaging/web_scraper.spec --noconfirm
"%LOCALAPPDATA%\Programs\Inno Setup 6\ISCC.exe" packaging\web_scraper.iss
```

- The first command builds `dist/WebScraper/`, a folder that runs on its own: copy it anywhere and start `WebScraper.exe`.
- The second command needs [Inno Setup 6](https://jrsoftware.org/isinfo.php) and wraps that folder into `dist/WebScraper-Setup.exe`. It installs for the current user without administrator rights and adds a Start menu entry and an uninstaller.

Google Chrome is not included. Windows may warn that the publisher is unknown, because the files are not signed.

### Publishing a new version

The download link of [Install on Windows](#install-on-windows) always serves the installer of the newest release, so the link never has to change. To publish a new installer:

1. Write the new version number in three places: `version` in `pyproject.toml`, `AppVersion` in `packaging/web_scraper.iss`, and the status line at the top of this file. Commit and push.
2. Build the installer with the two commands above.
3. Create the release with the [GitHub CLI](https://cli.github.com/), with the new number in place of `0.2.0`:

```sh
gh release create v0.2.0 dist/WebScraper-Setup.exe --target main --title "Web Scraper 0.2.0" --generate-notes
```

Keep the file name `WebScraper-Setup.exe`: the link looks for that name. The release page shows the SHA-256 of the file, for anyone who wants to check a download.

## Tests and checks

```sh
uv run pytest                    # everything; tests marked "browser" start a real headless Chrome
uv run pytest -m "not browser"   # without Chrome
uv run python .claude/skills/coding-standards/scripts/check_style.py .
```

The tests run against a small website served from `tests/data/site/` on `127.0.0.1`, so they need no internet connection.

## How the code is organised

- [`docs/structure.md`](docs/structure.md) describes every file and class, the data flow and the declared limits.
- [`docs/diagrams/index.html`](docs/diagrams/index.html) shows the class diagrams on one page (open it in a browser).
- [`docs/demo-script.md`](docs/demo-script.md) is a step-by-step script for nine short demos, with addresses and selectors that work.
- `scrapelab/core/` holds the scraping logic and never imports Qt; `scrapelab/ui/` holds the PySide6 window.
- `packaging/` holds the build description for PyInstaller, the installer script for Inno Setup and the application icon.
- `docker/` holds the SQLite viewer image; it is not needed to run the application.
- `.claude/skills/coding-standards/` holds the coding standards the project is written to, with the checker and the diagram generator.

# Web Scraper

An educational desktop application for scraping a website without writing code. You paste a page address, choose what to extract, and export the result.

The project is a course exercise. It is built to be polite to the sites it visits, and it is not meant for scraping at scale.

**Status: version 0.1.0.** The window, the command-line mode and the Windows installer all work. The tests run offline.

## What it does

- **Auto-detect:** tables, links, images, headings, metadata and JSON-LD on a page.
- **Custom selectors:** one record per item, with one CSS selector per field.
- **Pick on the page:** in "My selectors", press **Pick on the page**. Chrome opens the page in its own window; click the part you want, and the item selector and default fields are filled in for you. Press Run.
- **Several pages:** follows a next-page link or an address pattern containing `{page}`, up to a declared page limit.
- **Chrome at work, in view:** pages are loaded with Chrome, so content built by JavaScript is read too. You choose how: shown as live pictures inside the window (the starting choice), in a real Chrome window on your screen, or a fast plain download without a browser.
- **Sign in first:** for a site that needs an account, also with a second step by code or phone, tick "Sign in first". Chrome opens in its own window, you sign in yourself, press Continue, and the run reads the pages as you see them.
- **Pictures and files:** the images a run finds are fetched and shown in the Images table. Each image is listed with the heading of the block it stands in, so a product card gives its name next to its picture. **Save files** fetches the files behind any column of addresses. They are kept in the `downloads` folder of the work folder, and every export gets a `file` column with the path of each saved file.
- **Export:** CSV, JSON, Excel (`.xlsx`) and SQLite.
- **Recipes and history:** save a set of settings to run again, and see past runs.
- **Work folder:** everything the application writes is in one folder, `scrapelab` in your home folder by default: pictures and files in `downloads`, exports in `exports`, beside the recipes and the history. The **Work folder** button opens it. `--work-dir PATH` or the environment variable `SCRAPELAB_WORK` choose another folder.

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
- **While picking, the click is taken by the application.** No link is followed and no button pressed on the page; the page is checked against robots.txt before Chrome loads it, as for a run.
- **Host names are compared as written.** The application does not look up where a name points, so two names for the same server count as two sites.

## Requirements

- Python 3.11 or newer
- [uv](https://docs.astral.sh/uv/)
- Google Chrome, for the two Chrome ways of loading pages (one of them is the starting choice); without it, choose "Fast, no browser"

## Setup

```sh
git clone https://github.com/matinebdi/Web-Scraper.git
cd Web-Scraper
uv sync
```

`uv sync` creates the project's own environment in `.venv`.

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

The installer and the portable folder are built from the source; they are not stored in this repository.

```sh
uv run pyinstaller packaging/web_scraper.spec --noconfirm
"%LOCALAPPDATA%\Programs\Inno Setup 6\ISCC.exe" packaging\web_scraper.iss
```

- The first command builds `dist/WebScraper/`, a folder that runs on its own: copy it anywhere and start `WebScraper.exe`.
- The second command needs [Inno Setup 6](https://jrsoftware.org/isinfo.php) and wraps that folder into `dist/WebScraper-Setup.exe`. It installs for the current user without administrator rights and adds a Start menu entry and an uninstaller.

Google Chrome is not included. Windows may warn that the publisher is unknown, because the files are not signed.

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

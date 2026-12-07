# Web Scraper

An educational desktop application for scraping a website without writing code. You paste a page address, choose what to extract, and export the result.

The project is a course exercise. It is built to be polite to the sites it visits, and it is not meant for scraping at scale.

**Status: under development.** The core (address policy, robots.txt check, fetching, extraction, export, storage) is written and tested. The crawl loop, the command-line entry point and the window are being added; until `main.py` lands, only the tests can be run.

## What it does

- **Auto-detect:** tables, links, images, headings, metadata and JSON-LD on a page.
- **Custom selectors:** one record per item, with one CSS selector per field.
- **Several pages:** follows a next-page link or an address pattern containing `{page}`, up to a declared page limit.
- **JavaScript pages:** loads pages in headless Chrome, with a live preview of the hidden browser inside the window.
- **Export:** CSV, JSON, Excel (`.xlsx`) and SQLite.
- **Recipes and history:** save a set of settings to run again, and see past runs.

## Rules it keeps

- **robots.txt is obeyed strictly.** A disallowed address is refused, nothing is downloaded from it, and the rule that blocked it is shown. If robots.txt cannot be read, nothing is requested.
- **One site per run.** Only the host of the start address is contacted; links and redirects to other sites are refused.
- **A pause between pages** of at least one second, and at most 50 pages per run.
- **Every limit is declared** in [`scrapelab/core/limits.py`](scrapelab/core/limits.py) and explained in [`docs/structure.md`](docs/structure.md).

## Requirements

- Python 3.11 or newer
- [uv](https://docs.astral.sh/uv/)
- Google Chrome, only for JavaScript pages and the live preview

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
```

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
- `scrapelab/core/` holds the scraping logic and never imports Qt; `scrapelab/ui/` holds the PySide6 window.
- `.claude/skills/coding-standards/` holds the coding standards the project is written to, with the checker and the diagram generator.

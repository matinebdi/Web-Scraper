# Project structure

## Purpose

Web Scraper is an educational desktop application. The user pastes a page address and chooses what to extract: content the program detects by itself (tables, links, images, headings, metadata and JSON-LD) or records described with their own CSS selectors. After checking the site's `robots.txt`, the program crawls up to a declared number of pages on that one site, shows the results in a table, and exports them as CSV, JSON, Excel or SQLite. When pages are loaded with headless Chrome, a live preview streams pictures of the hidden browser into the window, a few every second, while each page is loaded, scrolled and matched.

The package is `scrapelab`. Its `core` half never imports Qt and can be run and tested from the command line; its `ui` half is the PySide6 window.

## Diagram

The diagrams are local files in [`diagrams/`](diagrams/), drawn by `build_diagram.py` from the "Classes" section below. Open [`diagrams/index.html`](diagrams/index.html) in a browser for the whole design on one page: the base classes, a map of the packages, every figure, the data flow and the declared limits. The same figures are embedded here, one per package. A class has a dashed border until it exists in the code.

UI mockup (artifact): <https://claude.ai/artifact/F6vMfPgi32tJDgAVgf775E>

<!-- diagrams:start -->
### `scrapelab/core/models.py`

![Classes in scrapelab/core/models.py](diagrams/scrapelab-core-models.svg)

### `scrapelab/core/errors.py`

![Classes in scrapelab/core/errors.py](diagrams/scrapelab-core-errors.svg)

### `scrapelab/core/policy`

![Classes in scrapelab/core/policy](diagrams/scrapelab-core-policy.svg)

### `scrapelab/core/sources`

![Classes in scrapelab/core/sources](diagrams/scrapelab-core-sources.svg)

### `scrapelab/core/paginators`

![Classes in scrapelab/core/paginators](diagrams/scrapelab-core-paginators.svg)

### `scrapelab/core/exporters`

![Classes in scrapelab/core/exporters](diagrams/scrapelab-core-exporters.svg)

### `scrapelab/core/crawl`

![Classes in scrapelab/core/crawl](diagrams/scrapelab-core-crawl.svg)

### `scrapelab/core/pick`

![Classes in scrapelab/core/pick](diagrams/scrapelab-core-pick.svg)

### `scrapelab/core/extractors`

![Classes in scrapelab/core/extractors](diagrams/scrapelab-core-extractors.svg)

### `scrapelab/core/downloads`

![Classes in scrapelab/core/downloads](diagrams/scrapelab-core-downloads.svg)

### `scrapelab/core/storage`

![Classes in scrapelab/core/storage](diagrams/scrapelab-core-storage.svg)

### `scrapelab/ui/run`

![Classes in scrapelab/ui/run](diagrams/scrapelab-ui-run.svg)

### `scrapelab/ui/panels`

![Classes in scrapelab/ui/panels](diagrams/scrapelab-ui-panels.svg)

### `scrapelab/ui/dialogs`

![Classes in scrapelab/ui/dialogs](diagrams/scrapelab-ui-dialogs.svg)

### `scrapelab/ui/app`

![Classes in scrapelab/ui/app](diagrams/scrapelab-ui-app.svg)
<!-- diagrams:end -->

## Folder layout

```text
project-final/                  the repository root
├── README.md                   what the project is and how to set it up
├── pyproject.toml              dependencies and pytest settings; `uv.lock` pins the versions
├── .claude/skills/coding-standards/   the standards the code is written to, with the checker and the diagram generator
├── packaging/                  Windows build: PyInstaller description, Inno Setup script, application icon
├── docker/                     the `webscraper-sqlite` image: shows the newest SQLite export in the browser (see its README.md)
├── docs/
│   ├── structure.md            this document
│   ├── demo-script.md          nine short demos to record, step by step
│   └── diagrams/               generated: index.html and one .svg per figure
├── main.py                     composition root: builds the objects, then starts the window or a console run
├── scrapelab/
│   ├── __init__.py
│   ├── core/                   no Qt anywhere below this folder
│   │   ├── __init__.py
│   │   ├── limits.py           every declared limit
│   │   ├── errors.py           the exception hierarchy
│   │   ├── models.py           data classes and enums passed between classes
│   │   ├── policy/             which addresses may be requested
│   │   ├── sources/            where pages come from (HTTP, Chrome) and preview pictures
│   │   ├── extractors/         turning one page into datasets
│   │   ├── paginators/         finding the next page
│   │   ├── exporters/          writing datasets to files
│   │   ├── crawl/              the bounded crawl loop and what it reports to
│   │   ├── downloads/          saving the files behind a column of addresses
│   │   ├── pick/               letting the user pick a part of a page in Chrome's window
│   │   └── storage/            recipes and run history on disk
│   └── ui/                     PySide6 only
│       ├── __init__.py
│       ├── run/                the worker threads and their signals
│       │   └── pick_runner.py  runs one pick off the window's thread
│       ├── panels/             the parts of the workspace window
│       ├── dialogs/            recipe and history dialogs, and the questions asked of the user
│       └── app/                window, controller, theme, start-up
│           └── work_folder.py  the one folder the application writes in
└── tests/
    ├── conftest.py             shared fixtures
    ├── support/                local test site and fake collaborators
    ├── data/site/              pages served by the local test site
    └── test_*.py               one test file per class under test
```

## Files

This document describes the whole design, and every class in it is written. The diagrams draw a class with a solid border when it exists in the code and a dashed border when it is only designed.

Files that hold a family of classes or no class at all:

| File | Classes | Purpose |
| --- | --- | --- |
| `main.py` | - | Builds the shared objects (HTTP session, planner, service, exporters, download service, stores), then runs `ConsoleApp` when `--headless URL` is given and `DesktopApp` otherwise, the latter with a `PickService`. Chooses the work folder (`WorkFolder.choose`): `--work-dir PATH`, else the environment variable `SCRAPELAB_WORK`, else `~/scrapelab`, and makes it at start; recipes, `history.json`, `exports` and `downloads` live inside it. A work folder that is a file or cannot be made ends with the bad-input exit code. |
| `scrapelab/__init__.py` | - | Marks the package. Empty. |
| `scrapelab/core/__init__.py` | - | Marks the package. Empty, so importing it can never pull in Qt. |
| `scrapelab/core/limits.py` | - | The one place where every limit, timeout and default is declared as a `Final` constant. |
| `scrapelab/core/errors.py` | `ScraperError` and its subclasses | The project's exception hierarchy, read together. |
| `scrapelab/core/models.py` | The data classes and enums | The values passed between classes: jobs, pages, datasets, verdicts, frames, results. Every data class checks its own invariants when it is created and raises `ValueError`. |
| `scrapelab/ui/__init__.py` | - | Marks the package. Empty. |
| `tests/test_core_isolation.py` | `TestCoreIsolation` | Proves that importing `scrapelab.core` does not load PySide6. |
| `tests/test_limits.py` | `TestLimits` | Proves the declared limits are consistent with each other. |
| `tests/test_errors.py` | `TestErrors` | Proves every project exception derives from `ScraperError`. |
| `tests/conftest.py` | - | Shared fixtures: the running sample site (`sample_site`), the trickling server (`trickle_server`), the HTTP session (`http_session`) and the Qt application on the offscreen platform (`qapp_args`). One fixture, used by every test, fails a test in which `ScrapeService` logged a fault of the program; `expects_program_error` switches that off for the tests that provoke one. |
| `tests/support/sample_site.py` and its helpers | `SampleSite`, `SampleSiteServer`, `SampleSiteHandler`, `SiteSettings`, `RobotsMode` | A website served from `tests/data/site/` on `127.0.0.1`, with routes for redirects, slow, failing and oversized answers, and a record of every request, so tests need no internet. |
| `tests/support/trickle_server.py` and its helpers | `TrickleServer`, `TrickleHandler`, `TrickleMode` | A raw server on `127.0.0.1` that answers one byte at a time, floods `100 Continue`, stays silent or sends a slow body, and records when the client hangs up, to test deadlines and Stop. |
| `tests/support/fake_*.py`, `recording_observer.py`, `site_pages.py` | `FakePageSource`, `FakeWebDriver`, `FakeDriverFactory`, `FakeDownloadService`, `RecordingObserver`, `SitePages` | Stand-ins passed through the base classes instead of patching. |

Every sub-package also has an empty `__init__.py`, and so do `tests/` and `tests/support/`. Test classes mirror the class they test (`tests/test_<file>.py`) and are not drawn on the diagram.

Files that hold one class, written by `build_diagram.py` from the "Classes" section:

<!-- files:start -->
| File | Classes | Purpose |
| --- | --- | --- |
| `scrapelab/core/policy/url_policy.py` | `UrlPolicy` | Decides which addresses one run may request: http or https, no credentials, only the host, scheme and port of the start address, and no path written with a backslash or an encoded slash. |
| `scrapelab/core/policy/robots_rule_finder.py` | `RobotsRuleFinder` | Finds the robots.txt lines that cover an address, for display only. |
| `scrapelab/core/policy/robots_gate.py` | `RobotsGate` | Reads a site's robots.txt once per run and answers whether an address may be requested. The download is held to `REQUEST_TIMEOUT_SECONDS` in all unless a test builds the gate with a shorter time. |
| `scrapelab/core/sources/page_source.py` | `PageSource` | Defines how a run gets its pages, one at a time. |
| `scrapelab/core/sources/http_page_source.py` | `HttpPageSource` | Downloads pages with `requests`, following redirects one hop at a time so every hop is checked, and reading at most `MAX_RESPONSE_BYTES` of HTML or plain text. Each hop, from sending it to its last byte, is held to the timeout and to Stop. A redirect or a character set that cannot be read is an ordinary `FetchError`; a declared character set is used only when it is a real text encoding, and UTF-8 otherwise. |
| `scrapelab/core/sources/browser_page_source.py` | `BrowserPageSource` | Loads pages in Chrome, hidden or in its own window, so pages built by JavaScript can be read. It waits for each page in at most `MAX_LOADING_FRAMES` short steps and for at most `PAGE_LOAD_TIMEOUT_SECONDS` on a clock; each step reads the ready state, then checks the address the browser shows, then takes a picture. While a page loads, a command to the page may take at most `LOADING_STEP_TIMEOUT_SECONDS`, so Stop is answered within about one step even when the server has not answered yet. The pause between steps and the clock limit are the declared ones unless a test builds the source with shorter ones. A lost browser driver is reported as `BrowserError`, or as `RunCancelledError` when the user had already stopped the run; a page whose JavaScript keeps Chrome busy ends within `DRIVER_COMMAND_TIMEOUT_SECONDS`; closing never raises, and a browser that will not quit is written to Python's `logging`, not to the activity log. |
| `scrapelab/core/sources/frame_recorder.py` | `FrameRecorder` | Takes pictures of the hidden browser and reports each one at once, which is what makes the preview live. |
| `scrapelab/core/sources/driver_factory.py` | `DriverFactory` | Defines how a browser is started for one run. |
| `scrapelab/core/sources/chrome_driver_factory.py` | `ChromeDriverFactory` | Created with `ChromeDriverFactory(show_window: bool = False)`: hidden (headless) by default, or with its window on the screen, where the user watches it work; everything else is the same in both. Starts Chrome with the declared window size, also forced as the page area so pictures and scroll steps have that size, and the declared user agent, set to hand control back while a page is still loading. It returns a `GuardedChrome`. Every later command to the browser driver is sent once, never repeated, and may take at most `DRIVER_COMMAND_TIMEOUT_SECONDS`. On Windows the driver is started without a console window, so the packaged application shows none. |
| `scrapelab/core/sources/browser_profile.py` | `BrowserProfile` | Owns the folder one browser keeps its session in (cookies, cache), so that nothing of a session outlives its run: the folder is made in the system's temporary folder under a name starting with `scrapelab-chrome-`, and removed with everything in it when the browser is closed, in at most `PROFILE_REMOVE_ATTEMPTS` tries, because Windows releases a closed browser's files a moment late. A folder that cannot be removed is logged. |
| `scrapelab/core/sources/guarded_chrome.py` | `GuardedChrome` | Chrome that gives up a browser its driver stopped answering for, and leaves no process behind. After one command that got no answer, every later command fails at once without being sent. Quitting a given-up browser on Windows ends the driver together with every process it started, because the driver cannot close a Chrome whose page is busy; on other systems only the driver is stopped. |
| `scrapelab/core/sources/request_guard.py` | `RequestGuard` | Holds one HTTP request, from sending it to the last byte of its answer, to a deadline and to the run's Stop. A blocking request cannot be interrupted from Python, so a watcher thread cuts the connection when the time is up or Stop is pressed, and the request ends at once. Used as a context manager around one request. Looking up the name, connecting and the TLS handshake cannot be cut; the socket timeout bounds them. |
| `scrapelab/core/sources/guarded_adapter.py` | `GuardedAdapter` | The transport adapter that lets a `RequestGuard` cut a request: the standard adapter, certificate checks included, with connection pools that show each connection to the active guard. A request sent without a guard behaves as usual. |
| `scrapelab/core/sources/guarded_pool.py` | `GuardedPool` | A pool of plain HTTP connections that hands every connection it lends to the calling thread's active `RequestGuard`. |
| `scrapelab/core/sources/guarded_tls_pool.py` | `GuardedTlsPool` | The same as `GuardedPool`, for https connections. |
| `scrapelab/core/sources/request_failure_wording.py` | `RequestFailureWording` | Words why a request failed as a short phrase a non-programmer understands: the secure connection failed, the site could not be found, could not be reached, did not answer in time, broke off, or sent an answer that could not be read. It also says what an HTTP error status means; for 401 and 403, that the site refuses automated visitors and the program does not try to get around that. The technical detail goes to Python's `logging` only. |
| `scrapelab/core/extractors/extractor.py` | `Extractor` | Defines how one page is turned into datasets. |
| `scrapelab/core/extractors/table_extractor.py` | `TableExtractor` | Turns each HTML table on a page into one dataset, reading each table in one pass. Repeated headers are numbered. A table wider than `MAX_COLUMNS_PER_DATASET`, a page with more than `MAX_TABLES_PER_PAGE` tables or `MAX_TABLE_CELLS_PER_PAGE` cells, and a dataset over its row limit are refused with `DataLimitError`; tables nested deeper than `MAX_TABLE_DEPTH` are left out with a warning in Python's `logging`. |
| `scrapelab/core/extractors/link_extractor.py` | `LinkExtractor` | Lists the text and absolute address of every link on a page. |
| `scrapelab/core/extractors/image_extractor.py` | `ImageExtractor` | Lists the address and description of every image on a page. |
| `scrapelab/core/extractors/heading_extractor.py` | `HeadingExtractor` | Lists the headings of a page, h1 to h6, in document order. |
| `scrapelab/core/extractors/metadata_extractor.py` | `MetadataExtractor` | Lists the title, description and other `meta` values of a page. |
| `scrapelab/core/extractors/json_ld_extractor.py` | `JsonLdExtractor` | Flattens the JSON-LD blocks of a page into rows of block, path and value, visiting at most `MAX_JSON_LD_NODES` values. |
| `scrapelab/core/extractors/selector_extractor.py` | `SelectorExtractor` | Builds one record per item the user's item selector matches, with one cell per field. |
| `scrapelab/core/paginators/paginator.py` | `Paginator` | Defines how the address of the next page is found. |
| `scrapelab/core/paginators/no_paginator.py` | `NoPaginator` | Ends every run after its first page. |
| `scrapelab/core/paginators/next_link_paginator.py` | `NextLinkPaginator` | Follows the link the user's next-page selector matches. |
| `scrapelab/core/paginators/url_pattern_paginator.py` | `UrlPatternPaginator` | Builds the next address by putting the next page number into the user's `{page}` pattern. |
| `scrapelab/core/exporters/exporter.py` | `Exporter` | Defines how datasets are written to disk in one format, and words a failed write as one plain reason. |
| `scrapelab/core/exporters/csv_exporter.py` | `CsvExporter` | Writes one CSV file per dataset, every cell quoted, escaping cells a spreadsheet would run as a formula: a cell whose first character after leading whitespace is `=`, `+`, `-` or `@`, in ordinary or full-width form. The extra files of a multi-dataset export are confined to the target's folder. |
| `scrapelab/core/exporters/json_exporter.py` | `JsonExporter` | Writes all datasets into one JSON file, each as a list of objects. |
| `scrapelab/core/exporters/xlsx_exporter.py` | `XlsxExporter` | Writes one Excel workbook with a sheet per dataset, storing every cell as text. |
| `scrapelab/core/exporters/sqlite_exporter.py` | `SqliteExporter` | Writes one SQLite database with a table per dataset, using cleaned identifiers and bound values. |
| `scrapelab/core/exporters/export_folder.py` | `ExportFolder` | Keeps every written file inside one folder: resolves a target, refuses one outside the folder, and creates missing sub-folders inside it. |
| `scrapelab/core/exporters/export_service.py` | `ExportService` | Picks the exporter for a format after confirming the target is inside the export folder and creating its missing sub-folders there. |
| `scrapelab/core/crawl/crawl_observer.py` | `CrawlObserver` | Defines what a run reports while it is going. |
| `scrapelab/core/crawl/console_observer.py` | `ConsoleObserver` | Prints what a run reports as lines of text. |
| `scrapelab/core/crawl/cancel_flag.py` | `CancelFlag` | Carries a stop request from the window to the running crawl. |
| `scrapelab/core/crawl/crawl_plan.py` | `CrawlPlan` | Holds the objects built for one run. |
| `scrapelab/core/crawl/job_planner.py` | `JobPlanner` | Builds the policy, robots gate, page source, extractors and paginator a job asks for. Created with `JobPlanner(session, driver_factory, window_driver_factory)`: the first factory serves `FetchMode.BROWSER`, the second `FetchMode.BROWSER_WINDOW`. |
| `scrapelab/core/crawl/dataset_merger.py` | `DatasetMerger` | Joins the datasets of every page into one dataset per name, within the declared row, column and dataset limits. |
| `scrapelab/core/crawl/sign_in_gate.py` | `SignInGate` | Holds a run while the user signs in, and lets it go on when they say so. It is safe to use from two threads: the run waits on its own thread, and the window opens the gate from its own. |
| `scrapelab/core/crawl/scrape_service.py` | `ScrapeService` | Runs one job as a loop of at most `max_pages` pages: robots check, fetch, extract, merge, wait, next page. robots.txt is asked about the first address before the page source is opened, so a refused address never starts a browser, and Stop is looked at before each extractor. |
| `scrapelab/core/crawl/console_app.py` | `ConsoleApp` | Runs an auto-detect job from the command line, over one page or several, and prints the robots verdict and a summary of each dataset. It checks the page count and the way to the next page before anything is requested, so a bad value ends with the bad-input exit code and not with a failed run. |
| `scrapelab/core/downloads/file_namer.py` | `FileNamer` | Gives each downloaded file a safe name that is unique within one download: the last part of the address that finally answered, reduced to ASCII letters, digits, hyphens, underscores and dots, at most `FILE_NAME_MAX_CHARS` long, never starting or ending with a dot, with the extension of the address (one to eight letters or digits) or else one that fits the content type, or `bin`. A Windows device name gets an underscore in front (`_CON.png`), a name without a letter or digit becomes `file`, and a name already given, compared without regard to letter case, gets a number (`photo-2.png`). |
| `scrapelab/core/downloads/file_fetcher.py` | `FileFetcher` | Downloads one file to disk under the same rules as a page: the address and every redirect hop are checked by the policy and by robots.txt before they are requested, each hop is held to `FILE_TIMEOUT_SECONDS` and to Stop, and at most `MAX_FILE_BYTES` are written, counted after decoding so a small compressed answer cannot unpack into more. An answer that is an HTML page is refused with `NotAFileError`, because a page is scraped, not saved. The file is written under a temporary name and renamed when complete, so a stopped or failed download leaves nothing behind. On Windows a saved file is marked as coming from the Internet, the way a browser marks what it downloads, so Windows warns before a saved program or document is opened. |
| `scrapelab/core/downloads/download_tally.py` | `DownloadTally` | Keeps what one download has done so far: its folder, which rows hold which address, the saved files and the counts, so a download that ends early still reports everything. |
| `scrapelab/core/pick/element_picker.py` | `ElementPicker` | Lets the user pick a part of a page that Chrome shows. `arm` sends the picking script (`pick_script.py`): the element under the pointer is outlined, and a click is taken by the script instead of the page, so no link is followed and no button pressed. The script climbs from the clicked element to the largest element around it that repeats as often as it does (the whole product card and not only its title), writes a short selector from tag and class names that matches all of those, and proposes the default fields from the first of them. Only the clicked element or its parent may start that climb: a part that stands alone on the page (a page title) is itself the item, with a selector that matches it alone. `poll` reads the answer back and checks every part of it before it becomes a `PickedPart`: types, lengths (`MAX_PICK_SELECTOR_CHARS`), number of fields (`MAX_PICK_FIELDS`), and that a `SelectorExtractor` accepts the selectors; an answer that fails is dropped and logged, never trusted, because it comes from the page. |
| `scrapelab/core/pick/pick_service.py` | `PickService` | Runs one pick from start to end. The address passes a `UrlPolicy` and the site's robots.txt (`RobotsGate`, verdict reported through `CrawlObserver.robots_checked`) before Chrome is started; a refused address is never loaded. Chrome then opens in its own window on a profile of its own, loads the page with the same checks as a run (the address it ended on must pass the policy and robots.txt), and the service waits, at most `timeout_seconds`, looking every `PICK_POLL_SECONDS`, until the user clicks a part, presses Stop, or closes the window. Chrome is quit in every case. Nothing of the page is kept besides the picked selectors. |
| `scrapelab/core/extractors/image_address.py` | `ImageAddress` | Finds the web address of one image element, in this order: the usual lazy-loading attributes, `src`, the first address of its `srcset`, then the first `<source>` of its `<picture>`. `ImageExtractor` uses it for every image, and `SelectorExtractor` for a field that reads `src` from an `<img>`, so a picked product card gives its picture also when a script fills `src` in later. |
| `scrapelab/core/downloads/download_sites.py` | `DownloadSites` | Holds the sites one download may take files from, each held to its own rules: the home site (the site of the page the files were listed on) and, for pictures, at most `max_other_sites` other sites in the order their addresses are first checked. Another site is accepted only over https on port 443 and only under a host name with a dot in it, never a bare name or a numeric address, so a page cannot send the program to a machine of the user's own network. An address and each of its redirect hops stay on the site of the address, and that site's robots.txt is asked before anything is requested from it. |
| `scrapelab/core/downloads/download_service.py` | `DownloadService` | Saves the files behind one column of a dataset as a bounded loop: at most `MAX_DOWNLOAD_FILES` different addresses and `MAX_DOWNLOAD_BYTES` in all, a pause of `FILE_DELAY_SECONDS` between requested files, each address downloaded once however many rows hold it. The site is the one of the dataset's first page address; a file on another site is skipped and counted, like one robots.txt refuses, a page, and a file that is too large. The one exception is the pictures of an `Images` dataset: they may also come from at most `MAX_PICTURE_SITES` other sites over https, each with its own robots.txt asked first (`DownloadSites`), because pages usually keep their pictures on a separate image server; when the robots.txt of such a site cannot be read, its pictures are skipped and the download goes on. Each download gets its own new folder under `root`, named after the dataset and the time (`Images_2026-12-08_14-30-05`), and a folder in which nothing was saved is removed again. A relative address in a cell is read against its row's page address. An unexpected error ends the download with what was saved so far and is written to Python's `logging`. The limits can be passed smaller than the declared ones, never larger, which is how the tests reach them quickly. |
| `scrapelab/core/storage/job_codec.py` | `JobCodec` | Converts a job to and from plain JSON-ready values. |
| `scrapelab/core/storage/recipe_store.py` | `RecipeStore` | Saves and loads recipes as JSON files in one folder. |
| `scrapelab/core/storage/history_store.py` | `HistoryStore` | Keeps the last `MAX_HISTORY_RECORDS` runs in one JSON file. |
| `scrapelab/ui/run/run_signals.py` | `RunSignals` | Declares the Qt signals a run emits, so they arrive on the window's thread. |
| `scrapelab/ui/run/signal_observer.py` | `SignalObserver` | Turns each report from the crawl into the matching Qt signal. |
| `scrapelab/ui/run/pick_runner.py` | `PickRunner` | Runs one pick on a worker thread, like `DownloadRunner` runs one download, and reports the outcome through `RunSignals.pick_completed` (a `PickedPart`, or `None` when nothing was picked) or `RunSignals.run_failed` for an unexpected error. |
| `scrapelab/ui/run/download_runner.py` | `DownloadRunner` | Runs one file download at a time off the window's thread, the way `ScrapeRunner` runs a job, and announces its end through `RunSignals`. |
| `scrapelab/ui/run/scrape_runner.py` | `ScrapeRunner` | Runs one job at a time on a worker thread so the window stays responsive. |
| `scrapelab/ui/panels/thumbnail_cache.py` | `ThumbnailCache` | Makes and keeps the small pictures shown in tables. Only a file inside its root folder (the downloads folder) is read, only when its name ends in a raster picture type (`png`, `jpg`, `jpeg`, `gif`, `webp`, `bmp`), and only when its declared size is at most `MAX_THUMBNAIL_SOURCE_PIXELS`; it is decoded straight to `THUMBNAIL_HEIGHT`, never at full size, and at most `MAX_THUMBNAILS` are kept. Anything else, and a file that cannot be read as a picture, gives no picture and is remembered as such, so it is not tried again. |
| `scrapelab/ui/panels/dataset_table_model.py` | `DatasetTableModel` | Presents one dataset to a Qt table view. A cell that holds the path of a saved picture is shown as that picture, small, with the file's name beside it and the full path as its tooltip; the dataset itself, and so every export, keeps the path. |
| `scrapelab/ui/panels/url_bar.py` | `UrlBar` | Holds the page address field, the Analyse button and the robots.txt chip. |
| `scrapelab/ui/panels/selector_fields_editor.py` | `SelectorFieldsEditor` | Lets the user edit the list of field names and selectors. Rows are as tall as the theme's text fields, and selector and attribute cells are shown and edited in the theme's monospace font. A cell's text stays on one line, shortened with "…" when the column is too narrow, and its tooltip holds the whole text. |
| `scrapelab/ui/panels/setup_panel.py` | `SetupPanel` | Holds the left side of the workspace: what to extract, crawl options, how pages are loaded, Run and Stop. "How to load pages" is a clearly visible choice of three: "Chrome, shown here" (the default: the page appears in the Live preview while it loads), "Chrome, in its own window" and "Fast, no browser", each with one line saying what it means. A tick "Show the pictures", on by default, says whether the images a run finds are fetched and shown in the Images table. The choice is a combo box with the meaning of the current choice in a line under it. In "My selectors", the button "Pick on the page" under the item selector asks for a pick, and the part the user clicked in Chrome's window then fills in the item selector and the fields. |
| `scrapelab/ui/panels/preview_panel.py` | `PreviewPanel` | Shows the live preview: the newest picture of the hidden browser, a strip with the last picture of each of the last `MAX_PREVIEW_PAGES` pages, and the retrieved HTML. |
| `scrapelab/ui/panels/results_panel.py` | `ResultsPanel` | Holds the right side of the workspace: the live preview tab first, then one tab per dataset (or one tab for the empty state or the refusal), the export buttons, which work only when there is data and no run is going, and the refusal message with its two buttons, "View robots.txt" and "Enter another address". Dataset tables show no row numbers. A table with saved pictures shows them: the picture column is moved to the front and its rows are made tall enough. |
| `scrapelab/ui/panels/elided_label.py` | `ElidedLabel` | Shows one line of text shortened with "…" to the room there is, keeps the whole text in its tooltip, and never asks its window to grow. |
| `scrapelab/ui/panels/bounded_spin_box.py` | `BoundedSpinBox` | A whole-number field that turns a typed number outside its range into the nearest allowed one, where Qt would drop the keystroke. |
| `scrapelab/ui/panels/bounded_double_spin_box.py` | `BoundedDoubleSpinBox` | The same as `BoundedSpinBox`, for a decimal number. |
| `scrapelab/ui/panels/log_panel.py` | `LogPanel` | Shows the activity log, keeping the last `MAX_LOG_LINES` lines. |
| `scrapelab/ui/panels/run_status_bar.py` | `RunStatusBar` | Shows the state of the run: status word, progress bar, row count, and a note that is shortened to the room there is. |
| `scrapelab/ui/dialogs/recipe_dialog.py` | `RecipeDialog` | Lets the user pick a saved recipe to open or delete. |
| `scrapelab/ui/dialogs/history_dialog.py` | `HistoryDialog` | Lists past runs, newest first. |
| `scrapelab/ui/dialogs/user_dialogs.py` | `UserDialogs` | Asks the user the questions the controller needs answered, and opens the work folder in the file manager, so the controller never opens a dialog itself and can be tested with a stand-in. |
| `scrapelab/ui/app/theme.py` | `Theme` | Names the window's colour theme. |
| `scrapelab/ui/app/theme_manager.py` | `ThemeManager` | Applies the Fusion style, the application font, and the light or dark palette and style sheet to the application. Its docstring lists the `role` and `tone` properties widgets are styled by. |
| `scrapelab/ui/app/main_window.py` | `MainWindow` | Lays out the workspace: header buttons (Open recipe, Save recipe, History, Work folder and the theme button), address bar, setup panel, results panel, activity log and status bar. |
| `scrapelab/ui/app/workspace_controller.py` | `WorkspaceController` | Connects the window's requests to the runner, the stores and the exporters, and the run's signals back to the panels. It completes an address typed without a scheme, refuses a blank or unusable one before anything starts, switches the panels between running and idle together, and shows the refusal view when a blocked run has no data. It also starts and stops a pick ("Pick on the page"), fills "My selectors" with the picked part, and opens the work folder from the header's Work folder button. |
| `scrapelab/ui/app/desktop_app.py` | `DesktopApp` | Builds the Qt application, the window with its panels, the scrape, download and pick runners and the controller, then runs the event loop. |
| `scrapelab/ui/app/work_folder.py` | `WorkFolder` | Names the one folder that holds everything the application keeps: recipes, the run history, exports and the files a run saves, the pictures among them. It is chosen from `--work-dir PATH`, else the environment variable `SCRAPELAB_WORK` (`WORK_FOLDER_VARIABLE`), else a default, and made at start. |
<!-- files:end -->

## Classes

### `FetchMode`

- **Kind:** enum
- **Inherits from:** nothing
- **File:** `scrapelab/core/models.py`
- **Responsibility:** Names how pages are loaded for a job.
- **Members:** `HTTP` (plain requests, no browser), `BROWSER` (Chrome, hidden, shown as pictures in the Live preview), `BROWSER_WINDOW` (Chrome in its own window on the screen; the pictures are taken as well)

### `ExtractMode`

- **Kind:** enum
- **Inherits from:** nothing
- **File:** `scrapelab/core/models.py`
- **Responsibility:** Names whether a job auto-detects content or uses the user's selectors.
- **Members:** `AUTO`, `SELECTORS`

### `DatasetKind`

- **Kind:** enum
- **Inherits from:** nothing
- **File:** `scrapelab/core/models.py`
- **Responsibility:** Names the kind of content a dataset holds.
- **Members:** `TABLE`, `LINKS`, `IMAGES`, `HEADINGS`, `METADATA`, `JSON_LD`, `RECORDS`

### `RunStatus`

- **Kind:** enum
- **Inherits from:** nothing
- **File:** `scrapelab/core/models.py`
- **Responsibility:** Names how a run ended.
- **Members:** `COMPLETED`, `PAGE_LIMIT`, `CANCELLED`, `BLOCKED`, `FAILED`

### `LogLevel`

- **Kind:** enum
- **Inherits from:** nothing
- **File:** `scrapelab/core/models.py`
- **Responsibility:** Names the severity of an activity log line.
- **Members:** `INFO`, `WARNING`, `ERROR`

### `FrameStage`

- **Kind:** enum
- **Inherits from:** nothing
- **File:** `scrapelab/core/models.py`
- **Responsibility:** Names the moment a preview picture was taken.
- **Members:** `LOADING`, `SCROLLING`, `MATCHED`

### `ExportFormat`

- **Kind:** enum
- **Inherits from:** nothing
- **File:** `scrapelab/core/models.py`
- **Responsibility:** Names a file format results can be exported to.
- **Members:** `CSV`, `JSON`, `XLSX`, `SQLITE`

### `FieldSpec`

- **Kind:** dataclass
- **Inherits from:** nothing
- **File:** `scrapelab/core/models.py`
- **Responsibility:** Describes one field of a record: its name and the CSS selector that finds it inside an item.
- **Public attributes:**
  - `name: str`: column name, unique within a job
  - `selector: str`: CSS selector evaluated inside each item
  - `attribute: str`: HTML attribute to read; empty means the element's text

### `ScrapeJob`

- **Kind:** dataclass
- **Inherits from:** nothing
- **File:** `scrapelab/core/models.py`
- **Responsibility:** Holds everything the user chose for one run.
- **Works with:** `FieldSpec` (lists); `FetchMode` (chooses); `ExtractMode` (chooses); `DatasetKind` (chooses)
- **Public attributes:**
  - `start_url: str`: first page of the run
  - `fetch_mode: FetchMode`: plain HTTP, hidden Chrome, or Chrome in its own window
  - `extract_mode: ExtractMode`: auto-detect or selectors
  - `auto_kinds: frozenset[DatasetKind]`: kinds to detect in auto mode
  - `item_selector: str`: CSS selector of one record in selector mode
  - `fields: tuple[FieldSpec, ...]`: fields of each record, at most `MAX_FIELDS`
  - `next_page: str`: empty, a CSS selector of the next-page link, or an address pattern containing `{page}`
  - `max_pages: int`: between 1 and `MAX_PAGES`
  - `delay_seconds: float`: pause between pages, between `MIN_DELAY_SECONDS` and `MAX_DELAY_SECONDS`
  - `sign_in_first: bool`: whether the run opens the start address and waits for the user to sign in before it reads anything; `False` unless set, and only allowed with `FetchMode.BROWSER_WINDOW` (`ValueError` otherwise)

### `FetchedPage`

- **Kind:** dataclass
- **Inherits from:** nothing
- **File:** `scrapelab/core/models.py`
- **Responsibility:** Holds one downloaded page.
- **Public attributes:**
  - `url: str`: address after redirects
  - `status_code: int`: HTTP status, 200 for browser pages
  - `html: str`: the page's HTML, at most `MAX_RESPONSE_BYTES` when encoded
  - `page_number: int`: position in the run, starting at 1

### `Dataset`

- **Kind:** dataclass
- **Inherits from:** nothing
- **File:** `scrapelab/core/models.py`
- **Responsibility:** Holds one table of extracted text: named columns and rows of string cells.
- **Works with:** `DatasetKind` (is labelled with)
- **Public attributes:**
  - `name: str`: label shown on the results tab, unique within a result
  - `kind: DatasetKind`: what the rows are
  - `columns: tuple[str, ...]`: unique column names; the first is `page_url` (`PAGE_URL_COLUMN` in `models.py`)
  - `rows: tuple[tuple[str, ...], ...]`: one tuple per row, as long as `columns`

### `RobotsVerdict`

- **Kind:** dataclass
- **Inherits from:** nothing
- **File:** `scrapelab/core/models.py`
- **Responsibility:** Holds the answer robots.txt gave for one address.
- **Public attributes:**
  - `url: str`: the address that was checked
  - `allowed: bool`: whether it may be requested
  - `robots_url: str`: where the robots.txt was read from
  - `rule: str`: the lines that decided it, for display; empty when no rule matched

### `LogEntry`

- **Kind:** dataclass
- **Inherits from:** nothing
- **File:** `scrapelab/core/models.py`
- **Responsibility:** Holds one line of the activity log.
- **Works with:** `LogLevel` (is graded by)
- **Public attributes:**
  - `at: datetime`: when it happened
  - `level: LogLevel`: severity
  - `message: str`: text for the user

### `PreviewFrame`

- **Kind:** dataclass
- **Inherits from:** nothing
- **File:** `scrapelab/core/models.py`
- **Responsibility:** Holds one picture of the hidden browser taken while a page was being worked on.
- **Works with:** `FrameStage` (is labelled with)
- **Public attributes:**
  - `page_url: str`: address of the page in the picture
  - `page_number: int`: position in the run, starting at 1
  - `stage: FrameStage`: when the picture was taken
  - `png: bytes`: the picture, at most `MAX_SCREENSHOT_BYTES`
  - `matched_count: int`: elements outlined in the picture; 0 before the `MATCHED` stage

### `PickedPart`

- **Kind:** dataclass
- **Inherits from:** nothing
- **File:** `scrapelab/core/models.py`
- **Responsibility:** Says which part of a page the user picked by clicking it, ready to be used as a job's selectors.
- **Works with:** `FieldSpec` (holds)
- **Public attributes:**
  - `page_url: str`: address of the page the part was picked on
  - `item_selector: str`: CSS selector of the part; when the part repeats on the page (a product card, a row), the selector matches every one of them. Never blank
  - `fields: tuple[FieldSpec, ...]`: the fields read from each item by default: its whole text, and where the first item has them its heading, its first link, its first image and its labelled pieces of text (a price, a rating), at most `MAX_PICK_FIELDS`
  - `match_count: int`: how many parts of the page the selector matched when it was picked, at least 1

### `DownloadResult`

- **Kind:** dataclass
- **Inherits from:** nothing
- **File:** `scrapelab/core/models.py`
- **Responsibility:** Says how saving the files of one dataset ended.
- **Works with:** `Dataset` (holds)
- **Public attributes:**
  - `dataset: Dataset`: the dataset that was given, with one more column, `file` (`FILE_COLUMN`), holding the full path of each saved file and nothing where no file was saved; when the dataset already has a column of that name, the new one gets a number
  - `folder: Path`: the download's own folder when a file was saved, and the downloads folder itself otherwise
  - `saved: int`: files saved
  - `skipped: int`: addresses left alone: another site, refused by robots.txt, a page and not a file, too large, or beyond a limit
  - `failed: int`: addresses that could not be downloaded
  - `cancelled: bool`: whether the user stopped it
  - `message: str`: one sentence for the user about how it ended

### `ScrapeResult`

- **Kind:** dataclass
- **Inherits from:** nothing
- **File:** `scrapelab/core/models.py`
- **Responsibility:** Holds the outcome of one run.
- **Works with:** `ScrapeJob` (records); `Dataset` (carries); `RunStatus` (ends with)
- **Public attributes:**
  - `job: ScrapeJob`: what was asked for
  - `status: RunStatus`: how the run ended
  - `datasets: tuple[Dataset, ...]`: everything extracted, merged across pages
  - `pages_scraped: int`: pages downloaded and extracted
  - `message: str`: one sentence for the user about how it ended
  - `started_at: datetime`: start time
  - `finished_at: datetime`: end time

### `Recipe`

- **Kind:** dataclass
- **Inherits from:** nothing
- **File:** `scrapelab/core/models.py`
- **Responsibility:** Names a job so it can be saved and run again.
- **Works with:** `ScrapeJob` (names)
- **Public attributes:**
  - `name: str`: file-safe name chosen by the user: 1 to 64 letters, digits, spaces, hyphens or underscores, not a Windows device name
  - `job: ScrapeJob`: the saved settings

### `RunRecord`

- **Kind:** dataclass
- **Inherits from:** nothing
- **File:** `scrapelab/core/models.py`
- **Responsibility:** Holds one line of the run history.
- **Works with:** `RunStatus` (ends with)
- **Public attributes:**
  - `started_at: datetime`: start time
  - `start_url: str`: first page of the run
  - `status: RunStatus`: how the run ended
  - `pages_scraped: int`: pages downloaded
  - `row_count: int`: rows across all datasets
  - `duration_seconds: float`: how long the run took

### `ScraperError`

- **Kind:** exception
- **Inherits from:** `Exception`
- **File:** `scrapelab/core/errors.py`
- **Responsibility:** Base class of every error this project raises on purpose.

### `UrlNotAllowedError`

- **Kind:** exception
- **Inherits from:** `ScraperError`
- **File:** `scrapelab/core/errors.py`
- **Responsibility:** Reports an address the policy refuses: wrong scheme, credentials, too long, or another site.

### `RobotsUnavailableError`

- **Kind:** exception
- **Inherits from:** `ScraperError`
- **File:** `scrapelab/core/errors.py`
- **Responsibility:** Reports that robots.txt could not be read, so nothing may be requested.

### `FetchError`

- **Kind:** exception
- **Inherits from:** `ScraperError`
- **File:** `scrapelab/core/errors.py`
- **Responsibility:** Reports a page that could not be downloaded.

### `NotAFileError`

- **Kind:** exception
- **Inherits from:** `FetchError`
- **File:** `scrapelab/core/errors.py`
- **Responsibility:** Reports that an address to save answered with a web page instead of a file; the download counts it as skipped, not failed.

### `BrowserError`

- **Kind:** exception
- **Inherits from:** `ScraperError`
- **File:** `scrapelab/core/errors.py`
- **Responsibility:** Reports that Chrome could not be started or driven.

### `ExtractionError`

- **Kind:** exception
- **Inherits from:** `ScraperError`
- **File:** `scrapelab/core/errors.py`
- **Responsibility:** Reports a selector that is not valid CSS or a page that cannot be parsed.

### `DataLimitError`

- **Kind:** exception
- **Inherits from:** `ScraperError`
- **File:** `scrapelab/core/errors.py`
- **Responsibility:** Reports that a declared size limit was reached: response size, rows, datasets or picture size.

### `ExportError`

- **Kind:** exception
- **Inherits from:** `ScraperError`
- **File:** `scrapelab/core/errors.py`
- **Responsibility:** Reports a file that could not be written or a target outside the export folder.

### `StorageError`

- **Kind:** exception
- **Inherits from:** `ScraperError`
- **File:** `scrapelab/core/errors.py`
- **Responsibility:** Reports a recipe or history file that could not be read, written or understood.

### `RunInProgressError`

- **Kind:** exception
- **Inherits from:** `ScraperError`
- **File:** `scrapelab/core/errors.py`
- **Responsibility:** Reports an attempt to start a run while another is still going.

### `RobotsDisallowedError`

- **Kind:** exception
- **Inherits from:** `ScraperError`
- **File:** `scrapelab/core/errors.py`
- **Responsibility:** Reports that a redirect led to an address robots.txt does not allow, so the page was not read.
- **Works with:** `RobotsVerdict` (carries)
- **Public attributes:**
  - `verdict: RobotsVerdict`: the answer robots.txt gave for the address the redirect led to

### `RunCancelledError`

- **Kind:** exception
- **Inherits from:** `ScraperError`
- **File:** `scrapelab/core/errors.py`
- **Responsibility:** Reports that the user stopped the run while a page was being downloaded or loaded.

### `UrlPolicy`

- **Kind:** concrete class
- **Inherits from:** nothing
- **File:** `scrapelab/core/policy/url_policy.py`
- **Responsibility:** Decides which addresses one run may request: http or https, no credentials, only the host, scheme and port of the start address, and no path written with a backslash or an encoded slash.
- **Public methods:**
  - `check(url: str) -> str`: returns the address normalised (surrounding whitespace removed, scheme and host lower-cased, fragment removed, `.` and `..` path segments resolved, empty path written as `/`), so the address that is checked is exactly the address that is requested; raises `UrlNotAllowedError` for another scheme, credentials, an overlong address, another host, another port or scheme than the start address (the only change allowed is from plain http on its default port to https on its default port), or a path that holds a backslash, `%5C` or `%2F` in either letter case, because sites and browsers read those differently from robots.txt
  - `resolve(base_url: str, link: str) -> str`: joins a link found on a page to its page address and checks the result
  - `for_public_site(url: str) -> UrlPolicy`: class method; creates the policy of a site the user did not type, one a page or a redirect names: https only, port 443, a host name with a dot in it, never a bare name or a numeric address; raises `UrlNotAllowedError` otherwise
- **Public attributes:**
  - `start_url: str`: the address the user typed, normalised
  - `allowed_host: str`: the only host this run may contact; a host name is compared as written, so the policy cannot see which machine a name resolves to

### `RobotsRuleFinder`

- **Kind:** concrete class
- **Inherits from:** nothing
- **File:** `scrapelab/core/policy/robots_rule_finder.py`
- **Responsibility:** Finds the robots.txt lines that cover an address, for display only.
- **Public methods:**
  - `find(robots_text: str, url: str) -> str`: returns the user-agent line and the longest matching rule, or an empty string

### `RobotsGate`

- **Kind:** concrete class
- **Inherits from:** nothing
- **File:** `scrapelab/core/policy/robots_gate.py`
- **Responsibility:** Reads a site's robots.txt once per run and answers whether an address may be requested. The download is held to `REQUEST_TIMEOUT_SECONDS` in all unless a test builds the gate with a shorter time.
- **Works with:** `UrlPolicy` (locates robots.txt with); `RobotsRuleFinder` (finds the rule to show with); `RobotsVerdict` (returns); `RequestGuard` (holds each request to its deadline and to Stop with); `GuardedAdapter` (installs on the session); `CancelFlag` (stops on); `RequestFailureWording` (words failures with)
- **Public methods:**
  - `check(url: str) -> RobotsVerdict`: Protego decides; a missing robots.txt (4xx other than 429) allows; a server error, 429, an answer that takes longer than `REQUEST_TIMEOUT_SECONDS` in all, a connection error or a refused or endless redirect raises `RobotsUnavailableError`, and that failure is not kept for the next check; raises `UrlNotAllowedError` when the address itself is refused by the policy, and `RunCancelledError` when the user stops the run while robots.txt is being read
- **Notes:** a redirect of robots.txt may stay on the site or, as RFC 9309 asks of a crawler, lead to another public site that `UrlPolicy.for_public_site` allows (https, a host name with a dot in it); the rules found at the end of the redirects are the site's rules.

### `PageSource`

- **Kind:** abstract base class
- **Inherits from:** nothing
- **File:** `scrapelab/core/sources/page_source.py`
- **Responsibility:** Defines how a run gets its pages, one at a time.
- **Works with:** `FetchedPage` (returns)
- **Public methods:**
  - `open() -> None`: gets ready to fetch; called once before the first page
  - `fetch(url: str, page_number: int) -> FetchedPage`: downloads one page; raises `FetchError` when it cannot be downloaded, `UrlNotAllowedError` or `RobotsDisallowedError` when the address or a redirect is refused, `RobotsUnavailableError` when robots.txt has to be asked about a redirect and cannot be read, `DataLimitError` when the page is too large, `BrowserError` when the browser fails, and `RunCancelledError` when the user stopped the run meanwhile
  - `close() -> None`: releases what `open()` acquired; always called, also after an error
  - `present(url: str) -> None`: shows a page to the user without reading it, for signing in; only a source with a window on the screen can, and the others raise `BrowserError`. Raises `UrlNotAllowedError` when the address is refused and `RunCancelledError` when the user stopped meanwhile

### `HttpPageSource`

- **Kind:** concrete class
- **Inherits from:** `PageSource`
- **File:** `scrapelab/core/sources/http_page_source.py`
- **Responsibility:** Downloads pages with `requests`, following redirects one hop at a time so every hop is checked, and reading at most `MAX_RESPONSE_BYTES` of HTML or plain text. Each hop, from sending it to its last byte, is held to the timeout and to Stop. A redirect or a character set that cannot be read is an ordinary `FetchError`; a declared character set is used only when it is a real text encoding, and UTF-8 otherwise.
- **Works with:** `UrlPolicy` (checks every hop with); `RobotsGate` (checks every redirect hop with, before requesting it); `CancelFlag` (stops on); `RequestGuard` (holds each hop to its deadline and to Stop with); `GuardedAdapter` (installs on the session); `RequestFailureWording` (words failures and error statuses with)
- **Public attributes:**
  - `timeout_seconds: float`: longest time one request may take

### `BrowserPageSource`

- **Kind:** concrete class
- **Inherits from:** `PageSource`
- **File:** `scrapelab/core/sources/browser_page_source.py`
- **Responsibility:** Loads pages in Chrome, hidden or in its own window, so pages built by JavaScript can be read. It waits for each page in at most `MAX_LOADING_FRAMES` short steps and for at most `PAGE_LOAD_TIMEOUT_SECONDS` on a clock; each step reads the ready state, then checks the address the browser shows, then takes a picture. While a page loads, a command to the page may take at most `LOADING_STEP_TIMEOUT_SECONDS`, so Stop is answered within about one step even when the server has not answered yet. The pause between steps and the clock limit are the declared ones unless a test builds the source with shorter ones. A lost browser driver is reported as `BrowserError`, or as `RunCancelledError` when the user had already stopped the run; a page whose JavaScript keeps Chrome busy ends within `DRIVER_COMMAND_TIMEOUT_SECONDS`; closing never raises, and a browser that will not quit is written to Python's `logging`, not to the activity log.
- **Works with:** `DriverFactory` (starts Chrome with); `UrlPolicy` (checks the address before loading, at every loading step and after loading with); `RobotsGate` (checks the address the page ended on with); `FrameRecorder` (takes pictures with); `CancelFlag` (stops waiting on)
- **Notes:** `present(url)` navigates the browser to the address and returns at once, without waiting for the page, reading it or taking a picture; it is refused with `BrowserError` unless the source was built on the factory that shows a window. While the user signs in no command is sent to the browser. The sign-in itself may pass through other sites (a sign-in service); the application requests nothing there and reads nothing: when the run goes on, `fetch()` loads the start address anew and checks the address it ends on as always. For picking, `load(url) -> str` loads a page with every check `fetch()` makes (policy before and during loading, Chrome's error pages, robots.txt for the address the page ended on) but takes no picture, does not scroll and does not read the HTML; it returns the address the page shows and leaves the page in the browser. The property `driver` gives the open browser to the caller that works on that page (`PickService`), and raises `RuntimeError` before `open()`.

### `FrameRecorder`

- **Kind:** concrete class
- **Inherits from:** nothing
- **File:** `scrapelab/core/sources/frame_recorder.py`
- **Responsibility:** Takes pictures of the hidden browser and reports each one at once, which is what makes the preview live.
- **Works with:** `CrawlObserver` (reports each frame to); `PreviewFrame` (creates); `FrameStage` (labels frames with); `CancelFlag` (stops scrolling on)
- **Public methods:**
  - `capture(driver: WebDriver, page_url: str, page_number: int, stage: FrameStage, cancel: CancelFlag) -> None`: takes one picture and reports it; a picture over `MAX_SCREENSHOT_BYTES`, or one the browser refuses to take, is skipped with a log line; raises `BrowserError` when the browser driver cannot be reached, or `RunCancelledError` when that happens after the user stopped the run
  - `scan(driver: WebDriver, page_url: str, page_number: int, cancel: CancelFlag) -> None`: scrolls down the loaded page in at most `MAX_SCROLL_STEPS` steps, then outlines the matched elements, reporting a picture at each step, and removes the outline again; raises `BrowserError` when the browser cannot be scrolled, the outline cannot be removed or the browser driver cannot be reached, and `RunCancelledError` when the user stops the run between two scroll steps or a command fails after Stop; once a command has failed, no further command is sent and the page is abandoned

### `DriverFactory`

- **Kind:** abstract base class
- **Inherits from:** nothing
- **File:** `scrapelab/core/sources/driver_factory.py`
- **Responsibility:** Defines how a browser is started for one run.
- **Public methods:**
  - `create() -> WebDriver`: starts a browser, or raises `BrowserError`

### `ChromeDriverFactory`

- **Kind:** concrete class
- **Inherits from:** `DriverFactory`
- **File:** `scrapelab/core/sources/chrome_driver_factory.py`
- **Responsibility:** Created with `ChromeDriverFactory(show_window: bool = False)`: hidden (headless) by default, or with its window on the screen, where the user watches it work; everything else is the same in both. Starts Chrome with the declared window size, also forced as the page area so pictures and scroll steps have that size, and the declared user agent, set to hand control back while a page is still loading. It returns a `GuardedChrome`. Every later command to the browser driver is sent once, never repeated, and may take at most `DRIVER_COMMAND_TIMEOUT_SECONDS`. On Windows the driver is started without a console window, so the packaged application shows none.
- **Public methods:**
  - `create() -> WebDriver`: starts Chrome and returns it guarded; raises `BrowserError` when it cannot be started
  - `options() -> ChromeOptions`: the declared start-up options, built without starting anything; the hidden kind adds `--headless=new` and nothing else differs
- **Public attributes:**
  - `show_window: bool`: whether this factory starts Chrome with its window on the screen
- **Notes:** each browser gets its own profile folder, made by the application (`BrowserProfile`) and removed when the browser is closed, also when its processes had to be ended. Nothing of a session, signed in or not, is kept after a run.

### `BrowserProfile`

- **Kind:** concrete class
- **Inherits from:** nothing
- **File:** `scrapelab/core/sources/browser_profile.py`
- **Responsibility:** Owns the folder one browser keeps its session in (cookies, cache), so that nothing of a session outlives its run: the folder is made in the system's temporary folder under a name starting with `scrapelab-chrome-`, and removed with everything in it when the browser is closed, in at most `PROFILE_REMOVE_ATTEMPTS` tries, because Windows releases a closed browser's files a moment late. A folder that cannot be removed is logged.
- **Public methods:**
  - `remove() -> bool`: removes the folder and says whether it is gone; safe to call twice
- **Public attributes:**
  - `folder: Path`: the profile folder

### `GuardedChrome`

- **Kind:** concrete class
- **Inherits from:** `Chrome` (Selenium)
- **File:** `scrapelab/core/sources/guarded_chrome.py`
- **Responsibility:** Chrome that gives up a browser its driver stopped answering for, and leaves no process behind. After one command that got no answer, every later command fails at once without being sent. Quitting a given-up browser on Windows ends the driver together with every process it started, because the driver cannot close a Chrome whose page is busy; on other systems only the driver is stopped.
- **Public methods:**
  - `execute(driver_command: str | Generator[dict[str, Any], Any, Any], params: dict[str, Any] | None = None) -> Any`: sends one command; raises `ConnectionAbortedError` for a browser given up
  - `stop_client() -> None`: Selenium's hook inside `quit()`; ends the process tree of a given-up browser and logs a failure to do so
- **Public attributes:**
  - `is_given_up: bool`: whether a command has already gone unanswered
- **Notes:** it is given the browser's `BrowserProfile` and removes it at the end of `quit()`, after the processes have ended, whether the browser closed by itself or was given up.

### `RequestGuard`

- **Kind:** concrete class
- **Inherits from:** nothing
- **File:** `scrapelab/core/sources/request_guard.py`
- **Responsibility:** Holds one HTTP request, from sending it to the last byte of its answer, to a deadline and to the run's Stop. A blocking request cannot be interrupted from Python, so a watcher thread cuts the connection when the time is up or Stop is pressed, and the request ends at once. Used as a context manager around one request. Looking up the name, connecting and the TLS handshake cannot be cut; the socket timeout bounds them.
- **Works with:** `CancelFlag` (watches); `GuardedPool`, `GuardedTlsPool` (receives connections from)
- **Public methods:**
  - `attach(connection: object) -> None`: takes a connection the request is using; raises `TypeError` for anything else
- **Public attributes:**
  - `tripped: bool`: whether the guard cut the request
  - `expired: bool`: whether the time allowed has passed since the guard was entered

### `GuardedAdapter`

- **Kind:** concrete class
- **Inherits from:** `HTTPAdapter` (requests)
- **File:** `scrapelab/core/sources/guarded_adapter.py`
- **Responsibility:** The transport adapter that lets a `RequestGuard` cut a request: the standard adapter, certificate checks included, with connection pools that show each connection to the active guard. A request sent without a guard behaves as usual.
- **Works with:** `GuardedPool`, `GuardedTlsPool` (uses as its pools)
- **Public methods:**
  - `install(session: requests.Session) -> None`: mounts the adapter for http and https on a session (class method)
  - `init_poolmanager(connections: int, maxsize: int, block: bool = False, **pool_kwargs: Any) -> None`: builds the pool manager with the guarded pools
  - `proxy_manager_for(proxy: str, **proxy_kwargs: Any) -> Any`: the same for connections through a proxy

### `GuardedPool`

- **Kind:** concrete class
- **Inherits from:** `HTTPConnectionPool` (urllib3)
- **File:** `scrapelab/core/sources/guarded_pool.py`
- **Responsibility:** A pool of plain HTTP connections that hands every connection it lends to the calling thread's active `RequestGuard`.
- **Works with:** `RequestGuard` (hands connections to)

### `GuardedTlsPool`

- **Kind:** concrete class
- **Inherits from:** `HTTPSConnectionPool` (urllib3)
- **File:** `scrapelab/core/sources/guarded_tls_pool.py`
- **Responsibility:** The same as `GuardedPool`, for https connections.
- **Works with:** `RequestGuard` (hands connections to)

### `RequestFailureWording`

- **Kind:** concrete class
- **Inherits from:** nothing
- **File:** `scrapelab/core/sources/request_failure_wording.py`
- **Responsibility:** Words why a request failed as a short phrase a non-programmer understands: the secure connection failed, the site could not be found, could not be reached, did not answer in time, broke off, or sent an answer that could not be read. It also says what an HTTP error status means; for 401 and 403, that the site refuses automated visitors and the program does not try to get around that. The technical detail goes to Python's `logging` only.
- **Public methods:**
  - `describe(address: str, error: BaseException) -> str`: the phrase for a failed request (static method)
  - `describe_status(address: str, status: int, reason: str) -> str`: the sentence for an HTTP error status (static method)

### `Extractor`

- **Kind:** abstract base class
- **Inherits from:** nothing
- **File:** `scrapelab/core/extractors/extractor.py`
- **Responsibility:** Defines how one page is turned into datasets.
- **Works with:** `FetchedPage` (reads); `Dataset` (returns)
- **Public methods:**
  - `extract(page: FetchedPage) -> tuple[Dataset, ...]`: returns zero or more datasets; raises `ExtractionError` when the page or a selector cannot be used, and `DataLimitError` when one dataset would pass `MAX_ROWS_PER_DATASET` rows or the page would give more than `MAX_DATASETS` datasets
- **Notes:** text is read with lxml's `text_content()`. Matched elements are held together with their ancestors while a page is read and released deepest first, because lxml frees an element by climbing to its nearest live ancestor, which made many matches under deep nesting take minutes. The climb is bounded by `MAX_ANCESTOR_STEPS`.

### `TableExtractor`

- **Kind:** concrete class
- **Inherits from:** `Extractor`
- **File:** `scrapelab/core/extractors/table_extractor.py`
- **Responsibility:** Turns each HTML table on a page into one dataset, reading each table in one pass. Repeated headers are numbered. A table wider than `MAX_COLUMNS_PER_DATASET`, a page with more than `MAX_TABLES_PER_PAGE` tables or `MAX_TABLE_CELLS_PER_PAGE` cells, and a dataset over its row limit are refused with `DataLimitError`; tables nested deeper than `MAX_TABLE_DEPTH` are left out with a warning in Python's `logging`.

### `LinkExtractor`

- **Kind:** concrete class
- **Inherits from:** `Extractor`
- **File:** `scrapelab/core/extractors/link_extractor.py`
- **Responsibility:** Lists the text and absolute address of every link on a page.
- **Notes:** links nested inside other links more than `MAX_LINK_DEPTH` deep are skipped with one logged warning.

### `ImageExtractor`

- **Kind:** concrete class
- **Inherits from:** `Extractor`
- **File:** `scrapelab/core/extractors/image_extractor.py`
- **Responsibility:** Lists the address and description of every image on a page.
- **Works with:** `ImageAddress` (finds the address of each image with)
- **Notes:** Pages that load their pictures with JavaScript keep the real address somewhere else than `src` until the picture is needed, so the address of an `<img>` is looked for in this order: the usual lazy-loading attributes (`data-src`, `data-lazy-src`, `data-original`, `data-lazy`), `src`, the first address of the image's own `srcset` (or `data-srcset`, `data-lazy-srcset`), then the first address of a `<source>` of its `<picture>`, looking at no more than `MAX_PICTURE_SOURCES` elements. An element of another kind is listed too when its own `style` draws a picture as its background (`background` or `background-image` with `url(...)`), with an empty `alt`. Inline `data:` images with no other address and backgrounds set in a style sheet are left out. The rows of the `<img>` elements come first, then those of the backgrounds. The columns are `page_url`, `src`, `alt` and `heading`. `heading` is the highest heading (`h1` before `h2`, and so on down to `h6`; the first one of that level) of the block the image stands in: the nearest element around the image, at most `MAX_HEADING_REACH` levels up, that holds a heading. A block holding more than `MAX_BLOCK_HEADINGS` headings is a list or a whole page, so the cell stays empty. A product card thus gives its name next to its picture. Only the first `MAX_IMAGE_HEADINGS` headings of a page take part, each read up to `MAX_IMAGE_HEADING_CHARS` characters. The address of an `<img>` is found by `ImageAddress`; the background part stays here.

### `HeadingExtractor`

- **Kind:** concrete class
- **Inherits from:** `Extractor`
- **File:** `scrapelab/core/extractors/heading_extractor.py`
- **Responsibility:** Lists the headings of a page, h1 to h6, in document order.
- **Notes:** headings are found with one query, which also finds headings nested very deep. More than `MAX_ROWS_PER_DATASET` headings is refused before any is read. Headings nested inside other headings more than `MAX_HEADING_DEPTH` deep are skipped with one logged warning; their text still counts in the headings around them.

### `MetadataExtractor`

- **Kind:** concrete class
- **Inherits from:** `Extractor`
- **File:** `scrapelab/core/extractors/metadata_extractor.py`
- **Responsibility:** Lists the title, description and other `meta` values of a page.

### `JsonLdExtractor`

- **Kind:** concrete class
- **Inherits from:** `Extractor`
- **File:** `scrapelab/core/extractors/json_ld_extractor.py`
- **Responsibility:** Flattens the JSON-LD blocks of a page into rows of block, path and value, visiting at most `MAX_JSON_LD_NODES` values.
- **Notes:** at most `MAX_JSON_LD_BLOCKS` blocks of a page are read; the rest is skipped with one logged warning.

### `SelectorExtractor`

- **Kind:** concrete class
- **Inherits from:** `Extractor`
- **File:** `scrapelab/core/extractors/selector_extractor.py`
- **Responsibility:** Builds one record per item the user's item selector matches, with one cell per field.
- **Works with:** `FieldSpec` (reads each cell with); `ImageAddress` (finds the address of a picture with)
- **Notes:** only the first match of each field is evaluated. The items are counted before any is read, and more than `MAX_ROWS_PER_DATASET`, nested ones included, is refused with `DataLimitError` ("the item selector matches more than 50000 items on …, nested ones included"). Items nested more than `MAX_ITEM_DEPTH` deep are skipped with one logged warning. Reading nested items is charged against `MAX_NESTED_ITEM_NODES` and the text of cells against `MAX_RECORD_TEXT_CHARS`; going over either raises `DataLimitError`. A selector with a combinator over a huge page is still evaluated by lxml as written and can take many seconds. A field that reads `src` from an `<img>` asks `ImageAddress`, so a picture that a script fills in later (only `srcset`, `data-src` or a `<picture>` source) still gives its address; when that finds nothing the `src` as written is used. A field whose selector is `:scope` reads the item itself: its whole text, or one of its attributes.

### `Paginator`

- **Kind:** abstract base class
- **Inherits from:** nothing
- **File:** `scrapelab/core/paginators/paginator.py`
- **Responsibility:** Defines how the address of the next page is found.
- **Works with:** `FetchedPage` (reads)
- **Public methods:**
  - `next_url(page: FetchedPage) -> str | None`: returns the next address, or `None` when the listing ends

### `NoPaginator`

- **Kind:** concrete class
- **Inherits from:** `Paginator`
- **File:** `scrapelab/core/paginators/no_paginator.py`
- **Responsibility:** Ends every run after its first page.

### `NextLinkPaginator`

- **Kind:** concrete class
- **Inherits from:** `Paginator`
- **File:** `scrapelab/core/paginators/next_link_paginator.py`
- **Responsibility:** Follows the link the user's next-page selector matches.
- **Works with:** `UrlPolicy` (resolves and checks the link with)

### `UrlPatternPaginator`

- **Kind:** concrete class
- **Inherits from:** `Paginator`
- **File:** `scrapelab/core/paginators/url_pattern_paginator.py`
- **Responsibility:** Builds the next address by putting the next page number into the user's `{page}` pattern.
- **Works with:** `UrlPolicy` (checks the address with)

### `Exporter`

- **Kind:** abstract base class
- **Inherits from:** nothing
- **File:** `scrapelab/core/exporters/exporter.py`
- **Responsibility:** Defines how datasets are written to disk in one format, and words a failed write as one plain reason.
- **Works with:** `Dataset` (writes)
- **Public methods:**
  - `export(datasets: tuple[Dataset, ...], target: Path) -> tuple[Path, ...]`: writes the datasets and returns every file created; raises `ExportError`

### `CsvExporter`

- **Kind:** concrete class
- **Inherits from:** `Exporter`
- **File:** `scrapelab/core/exporters/csv_exporter.py`
- **Responsibility:** Writes one CSV file per dataset, every cell quoted, escaping cells a spreadsheet would run as a formula: a cell whose first character after leading whitespace is `=`, `+`, `-` or `@`, in ordinary or full-width form. The extra files of a multi-dataset export are confined to the target's folder.

### `JsonExporter`

- **Kind:** concrete class
- **Inherits from:** `Exporter`
- **File:** `scrapelab/core/exporters/json_exporter.py`
- **Responsibility:** Writes all datasets into one JSON file, each as a list of objects.

### `XlsxExporter`

- **Kind:** concrete class
- **Inherits from:** `Exporter`
- **File:** `scrapelab/core/exporters/xlsx_exporter.py`
- **Responsibility:** Writes one Excel workbook with a sheet per dataset, storing every cell as text.

### `SqliteExporter`

- **Kind:** concrete class
- **Inherits from:** `Exporter`
- **File:** `scrapelab/core/exporters/sqlite_exporter.py`
- **Responsibility:** Writes one SQLite database with a table per dataset, using cleaned identifiers and bound values.

### `ExportFolder`

- **Kind:** concrete class
- **Inherits from:** nothing
- **File:** `scrapelab/core/exporters/export_folder.py`
- **Responsibility:** Keeps every written file inside one folder: resolves a target, refuses one outside the folder, and creates missing sub-folders inside it.
- **Public methods:**
  - `confine(target: Path) -> Path`: the resolved target; raises `ExportError` when it is outside the folder, is the folder itself, or is not a usable path
  - `prepare(target: Path) -> Path`: `confine`, then creates the target's missing parent folders and checks again; raises `ExportError` when a folder cannot be created
- **Public attributes:**
  - `root: Path`: the folder

### `ExportService`

- **Kind:** concrete class
- **Inherits from:** nothing
- **File:** `scrapelab/core/exporters/export_service.py`
- **Responsibility:** Picks the exporter for a format after confirming the target is inside the export folder and creating its missing sub-folders there.
- **Works with:** `Exporter` (writes with); `ExportFormat` (chooses by); `ExportFolder` (confines the target with)
- **Public methods:**
  - `export(datasets: tuple[Dataset, ...], export_format: ExportFormat, target: Path) -> tuple[Path, ...]`: returns the files written; a relative `target` is taken relative to `root`; raises `ExportError` for no datasets, too many datasets or rows, an unregistered format, and a target that resolves outside `root` or to `root` itself
- **Public attributes:**
  - `root: Path`: folder every export must stay inside

### `CrawlObserver`

- **Kind:** abstract base class
- **Inherits from:** nothing
- **File:** `scrapelab/core/crawl/crawl_observer.py`
- **Responsibility:** Defines what a run reports while it is going.
- **Works with:** `LogEntry` (receives); `PreviewFrame` (receives); `RobotsVerdict` (receives)
- **Public methods:**
  - `log(entry: LogEntry) -> None`: one line for the activity log
  - `progress(page_number: int, max_pages: int) -> None`: the page now being worked on
  - `robots_checked(verdict: RobotsVerdict) -> None`: the robots.txt answer for an address
  - `frame_captured(frame: PreviewFrame) -> None`: a new preview picture
  - `page_done(page: FetchedPage, datasets: tuple[Dataset, ...]) -> None`: a page and what was extracted from it
  - `sign_in_requested(url: str) -> None`: the run is waiting for the user to sign in on this address

### `ConsoleObserver`

- **Kind:** concrete class
- **Inherits from:** `CrawlObserver`
- **File:** `scrapelab/core/crawl/console_observer.py`
- **Responsibility:** Prints what a run reports as lines of text.

### `CancelFlag`

- **Kind:** concrete class
- **Inherits from:** nothing
- **File:** `scrapelab/core/crawl/cancel_flag.py`
- **Responsibility:** Carries a stop request from the window to the running crawl.
- **Public methods:**
  - `cancel() -> None`: asks the run to stop at the next check
  - `wait(seconds: float) -> bool`: pauses for the politeness delay (0 to `MAX_DELAY_SECONDS`); returns `True` at once if the run was cancelled
- **Public attributes:**
  - `is_cancelled: bool`: whether a stop was requested

### `CrawlPlan`

- **Kind:** dataclass
- **Inherits from:** nothing
- **File:** `scrapelab/core/crawl/crawl_plan.py`
- **Responsibility:** Holds the objects built for one run.
- **Works with:** `RobotsGate` (holds); `PageSource` (holds); `Extractor` (holds); `Paginator` (holds)
- **Public attributes:**
  - `robots: RobotsGate`: answers robots.txt questions for this run
  - `source: PageSource`: where this run's pages come from
  - `extractors: tuple[Extractor, ...]`: what is extracted from each page
  - `paginator: Paginator`: how the next page is found

### `JobPlanner`

- **Kind:** concrete class
- **Inherits from:** nothing
- **File:** `scrapelab/core/crawl/job_planner.py`
- **Responsibility:** Builds the policy, robots gate, page source, extractors and paginator a job asks for. Created with `JobPlanner(session, driver_factory, window_driver_factory)`: the first factory serves `FetchMode.BROWSER`, the second `FetchMode.BROWSER_WINDOW`.
- **Works with:** `ScrapeJob` (reads); `CrawlPlan` (creates); `UrlPolicy` (creates); `RobotsGate` (creates); `RobotsRuleFinder` (creates); `HttpPageSource` (creates); `BrowserPageSource` (creates); `FrameRecorder` (creates); `Extractor` (creates the ones the job asks for); `Paginator` (creates the one the job asks for); `DriverFactory` (passes on); `CancelFlag` (passes on)
- **Public methods:**
  - `plan(job: ScrapeJob, observer: CrawlObserver, cancel: CancelFlag) -> CrawlPlan`: raises `UrlNotAllowedError` when the start address (or a `{page}` pattern) is refused, and `ExtractionError` when a selector or the `{page}` pattern cannot be used
- **Notes:** a fetch mode the planner does not know raises `ValueError`; it never falls back to a browser.

### `DatasetMerger`

- **Kind:** concrete class
- **Inherits from:** nothing
- **File:** `scrapelab/core/crawl/dataset_merger.py`
- **Responsibility:** Joins the datasets of every page into one dataset per name, within the declared row, column and dataset limits.
- **Works with:** `Dataset` (merges)
- **Public methods:**
  - `add(datasets: tuple[Dataset, ...]) -> None`: appends a page's rows, uniting the columns of datasets with the same name; raises `DataLimitError` when a row, column or dataset limit would be passed, and nothing is added then; raises `ValueError`, a programming error and not a `ScraperError`, for datasets it cannot unite
  - `merged() -> tuple[Dataset, ...]`: everything added so far
- **Public attributes:**
  - `row_count: int`: rows across all datasets

### `SignInGate`

- **Kind:** concrete class
- **Inherits from:** nothing
- **File:** `scrapelab/core/crawl/sign_in_gate.py`
- **Responsibility:** Holds a run while the user signs in, and lets it go on when they say so. It is safe to use from two threads: the run waits on its own thread, and the window opens the gate from its own.
- **Works with:** `CancelFlag` (stops waiting on)
- **Public methods:**
  - `open() -> None`: the user says they are signed in; a wait under way ends at once, and a later one does not wait
  - `wait(cancel: CancelFlag, timeout_seconds: float) -> bool`: waits until the gate is opened and returns `True`, or returns `False` when the time is up; raises `RunCancelledError` when the user stops the run meanwhile and `ValueError` for a timeout that is not positive and finite
- **Public attributes:**
  - `is_open: bool`: whether the gate has been opened

### `ScrapeService`

- **Kind:** concrete class
- **Inherits from:** nothing
- **File:** `scrapelab/core/crawl/scrape_service.py`
- **Responsibility:** Runs one job as a loop of at most `max_pages` pages: robots check, fetch, extract, merge, wait, next page. robots.txt is asked about the first address before the page source is opened, so a refused address never starts a browser, and Stop is looked at before each extractor.
- **Works with:** `JobPlanner` (builds the run with); `CrawlObserver` (reports to); `CancelFlag` (stops on); `DatasetMerger` (creates one per run and collects with); `ScrapeResult` (returns)
- **Public methods:**
  - `run(job: ScrapeJob, observer: CrawlObserver, cancel: CancelFlag) -> ScrapeResult`: never raises; a failure ends the run with status `FAILED` and a message, except a page after the first that cannot be downloaded, which ends the listing with status `COMPLETED`. An error that is not a `ScraperError` is a fault in the program: the run still ends as `FAILED` with the rows gathered so far, and the error is written to Python's `logging` with its traceback, which the test suite turns into a failed test
- **Notes:** signing in. `run(job, observer, cancel, sign_in: SignInGate | None = None)`: when `job.sign_in_first` is set, a gate must be given (`ValueError` otherwise). After robots.txt has allowed the start address and the source is open, the service calls `PageSource.present()` for the start address, tells `CrawlObserver.sign_in_requested()`, and waits on the gate for at most `SIGN_IN_TIMEOUT_SECONDS`. Until the gate opens the application reads nothing from the browser and takes no picture of it, so what the user types is never seen. Stop ends the run as `CANCELLED`; when the time is up the run ends as `FAILED` with a message saying that nobody pressed Continue in time. After the gate opens, the run goes on as any other: the start address is fetched again, now signed in, under the same site rule, robots.txt and limits.

### `ConsoleApp`

- **Kind:** concrete class
- **Inherits from:** nothing
- **File:** `scrapelab/core/crawl/console_app.py`
- **Responsibility:** Runs an auto-detect job from the command line, over one page or several, and prints the robots verdict and a summary of each dataset. It checks the page count and the way to the next page before anything is requested, so a bad value ends with the bad-input exit code and not with a failed run.
- **Works with:** `ScrapeService` (runs the job with); `ConsoleObserver` (prints with); `CancelFlag` (creates one per run); `UrlPolicy`, `NextLinkPaginator`, `UrlPatternPaginator` (checks the next-page value with)
- **Public methods:**
  - `run(url: str, max_pages: int = CONSOLE_PAGES, next_page: str = NO_NEXT_PAGE) -> int`: returns the process exit code: 0 completed, 1 failed, 2 bad input, 3 blocked by robots.txt, 4 cancelled, 5 stopped at the page limit (the `EXIT_...` constants)

### `FileNamer`

- **Kind:** concrete class
- **Inherits from:** nothing
- **File:** `scrapelab/core/downloads/file_namer.py`
- **Responsibility:** Gives each downloaded file a safe name that is unique within one download: the last part of the address that finally answered, reduced to ASCII letters, digits, hyphens, underscores and dots, at most `FILE_NAME_MAX_CHARS` long, never starting or ending with a dot, with the extension of the address (one to eight letters or digits) or else one that fits the content type, or `bin`. A Windows device name gets an underscore in front (`_CON.png`), a name without a letter or digit becomes `file`, and a name already given, compared without regard to letter case, gets a number (`photo-2.png`).
- **Public methods:**
  - `name_for(url: str, content_type: str) -> str`: the name for this address; a second call with the same address gives a new name

### `FileFetcher`

- **Kind:** concrete class
- **Inherits from:** nothing
- **File:** `scrapelab/core/downloads/file_fetcher.py`
- **Responsibility:** Downloads one file to disk under the same rules as a page: the address and every redirect hop are checked by the policy and by robots.txt before they are requested, each hop is held to `FILE_TIMEOUT_SECONDS` and to Stop, and at most `MAX_FILE_BYTES` are written, counted after decoding so a small compressed answer cannot unpack into more. An answer that is an HTML page is refused with `NotAFileError`, because a page is scraped, not saved. The file is written under a temporary name and renamed when complete, so a stopped or failed download leaves nothing behind. On Windows a saved file is marked as coming from the Internet, the way a browser marks what it downloads, so Windows warns before a saved program or document is opened.
- **Works with:** `UrlPolicy` (checks every hop with); `RobotsGate` (asks before every hop); `RequestGuard` (holds each hop to its deadline and to Stop with); `GuardedAdapter` (installs on the session); `CancelFlag` (stops on); `FileNamer` (names the file with); `RequestFailureWording` (words failures with)
- **Public methods:**
  - `fetch(url: str, folder: Path, room_bytes: int | None = None) -> Path`: saves the file in the folder and returns its path; `room_bytes` is what is left of a limit on the whole download, and the smaller of it and `max_bytes` is the limit for this file; raises `UrlNotAllowedError` for an address or redirect outside the site, `RobotsDisallowedError` or `RobotsUnavailableError` when robots.txt refuses or cannot be read, `DataLimitError` when the file is too large, `NotAFileError` when the answer is a page, `FetchError` when it cannot be downloaded, `ExportError` when the folder is missing or the file cannot be written, and `RunCancelledError` when the user stopped meanwhile
- **Public attributes:**
  - `timeout_seconds: float`: longest time one request may take in all
  - `max_bytes: int`: most bytes one file may have

### `DownloadTally`

- **Kind:** concrete class
- **Inherits from:** nothing
- **File:** `scrapelab/core/downloads/download_tally.py`
- **Responsibility:** Keeps what one download has done so far: its folder, which rows hold which address, the saved files and the counts, so a download that ends early still reports everything.
- **Public methods:**
  - `use_folder(folder: Path) -> None`: sets the download's folder, once
  - `add_row(row: int, key: str) -> None`: notes the address a row holds
  - `save(key: str, path: Path, size: int) -> None`: counts a saved file and its bytes
  - `skip(count: int = 1) -> None`: counts addresses left alone
  - `fail() -> None`: counts an address that could not be downloaded
  - `mark_requested() -> None`: notes that a file was requested, so the next one waits first
  - `mark_cancelled() -> None`: notes that the user stopped the download
  - `cell(row: int) -> str`: the path of the row's saved file, or nothing
- **Public attributes:**
  - `folder: Path | None`: the download's folder, once made
  - `saved: int`, `skipped: int`, `failed: int`: the counts
  - `written_bytes: int`: bytes saved so far
  - `requested: bool`: whether a file was requested yet
  - `cancelled: bool`: whether the user stopped it

### `ElementPicker`

- **Kind:** concrete class
- **Inherits from:** nothing
- **File:** `scrapelab/core/pick/element_picker.py`
- **Responsibility:** Lets the user pick a part of a page that Chrome shows. `arm` sends the picking script (`pick_script.py`): the element under the pointer is outlined, and a click is taken by the script instead of the page, so no link is followed and no button pressed. The script climbs from the clicked element to the largest element around it that repeats as often as it does (the whole product card and not only its title), writes a short selector from tag and class names that matches all of those, and proposes the default fields from the first of them. Only the clicked element or its parent may start that climb: a part that stands alone on the page (a page title) is itself the item, with a selector that matches it alone. `poll` reads the answer back and checks every part of it before it becomes a `PickedPart`: types, lengths (`MAX_PICK_SELECTOR_CHARS`), number of fields (`MAX_PICK_FIELDS`), and that a `SelectorExtractor` accepts the selectors; an answer that fails is dropped and logged, never trusted, because it comes from the page.
- **Works with:** `PickedPart`, `FieldSpec` (builds); `SelectorExtractor` (checks the selectors with); Selenium's `WebDriver` (sends the script to)
- **Public methods:**
  - `arm(driver: WebDriver, page_url: str) -> None`: starts picking on the loaded page; raises `BrowserError` when the script cannot be sent
  - `poll(driver: WebDriver, page_url: str) -> PickedPart | None`: the part the user clicked, or `None` while they have not; arms the page again when it was reloaded meanwhile; raises `BrowserError` when the browser does not answer

### `PickService`

- **Kind:** concrete class
- **Inherits from:** nothing
- **File:** `scrapelab/core/pick/pick_service.py`
- **Responsibility:** Runs one pick from start to end. The address passes a `UrlPolicy` and the site's robots.txt (`RobotsGate`, verdict reported through `CrawlObserver.robots_checked`) before Chrome is started; a refused address is never loaded. Chrome then opens in its own window on a profile of its own, loads the page with the same checks as a run (the address it ended on must pass the policy and robots.txt), and the service waits, at most `timeout_seconds`, looking every `PICK_POLL_SECONDS`, until the user clicks a part, presses Stop, or closes the window. Chrome is quit in every case. Nothing of the page is kept besides the picked selectors.
- **Works with:** `DriverFactory` (starts Chrome with; must show a window); `ElementPicker` (arms and polls); `UrlPolicy`, `RobotsGate`, `RobotsRuleFinder` (creates per pick); `CrawlObserver` (reports the verdict and log lines to); `CancelFlag` (stops on); `PickedPart` (returns)
- **Public methods:**
  - `pick(url: str, observer: CrawlObserver, cancel: CancelFlag) -> PickedPart | None`: the part the user clicked, or `None` when nothing was picked (refused address, Stop, time up, window closed, browser failure). Never raises a `ScraperError`; the last log line says how it ended
- **Notes:** created as `PickService(session, driver_factory, timeout_seconds=PICK_TIMEOUT_SECONDS)`; raises `ValueError` for a factory that shows no window or a timeout out of range.

### `ImageAddress`

- **Kind:** concrete class
- **Inherits from:** nothing
- **File:** `scrapelab/core/extractors/image_address.py`
- **Responsibility:** Finds the web address of one image element, in this order: the usual lazy-loading attributes, `src`, the first address of its `srcset`, then the first `<source>` of its `<picture>`. `ImageExtractor` uses it for every image, and `SelectorExtractor` for a field that reads `src` from an `<img>`, so a picked product card gives its picture also when a script fills `src` in later.
- **Works with:** lxml elements (reads)
- **Public methods:**
  - `of(page_url: str, image: Any) -> str | None`: the absolute http or https address, or `None` when the image has none

### `DownloadSites`

- **Kind:** concrete class
- **Inherits from:** nothing
- **File:** `scrapelab/core/downloads/download_sites.py`
- **Responsibility:** Holds the sites one download may take files from, each held to its own rules: the home site (the site of the page the files were listed on) and, for pictures, at most `max_other_sites` other sites in the order their addresses are first checked. Another site is accepted only over https on port 443 and only under a host name with a dot in it, never a bare name or a numeric address, so a page cannot send the program to a machine of the user's own network. An address and each of its redirect hops stay on the site of the address, and that site's robots.txt is asked before anything is requested from it.
- **Works with:** `UrlPolicy`, `RobotsGate`, `RobotsRuleFinder`, `FileFetcher` (creates one of each per site, when first needed; `UrlPolicy.for_public_site` holds the rule for other sites); `FileNamer` (shared by every site's fetcher); `CancelFlag` (hands to the gates and fetchers)
- **Public methods:**
  - `check(url: str) -> str`: the address as the policy of its site normalises it; raises `UrlNotAllowedError` with the home site's refusal when no site of the download may be asked
  - `is_home(address: str) -> bool`: whether an accepted address is on the home site
  - `close(address: str) -> None`: takes nothing more from the site of the address (its robots.txt could not be read)
  - `is_closed(address: str) -> bool`: whether the site of the address was closed
  - `robots_for(address: str) -> RobotsGate`: the robots gate of the address's site; raises `ValueError` for a site that was never accepted
  - `fetcher_for(address: str) -> FileFetcher`: the fetcher of the address's site; raises `ValueError` for a site that was never accepted
- **Public attributes:**
  - `max_other_sites: int`: most sites besides the home site, from 0 to `MAX_PICTURE_SITES`

### `DownloadService`

- **Kind:** concrete class
- **Inherits from:** nothing
- **File:** `scrapelab/core/downloads/download_service.py`
- **Responsibility:** Saves the files behind one column of a dataset as a bounded loop: at most `MAX_DOWNLOAD_FILES` different addresses and `MAX_DOWNLOAD_BYTES` in all, a pause of `FILE_DELAY_SECONDS` between requested files, each address downloaded once however many rows hold it. The site is the one of the dataset's first page address; a file on another site is skipped and counted, like one robots.txt refuses, a page, and a file that is too large. The one exception is the pictures of an `Images` dataset: they may also come from at most `MAX_PICTURE_SITES` other sites over https, each with its own robots.txt asked first (`DownloadSites`), because pages usually keep their pictures on a separate image server; when the robots.txt of such a site cannot be read, its pictures are skipped and the download goes on. Each download gets its own new folder under `root`, named after the dataset and the time (`Images_2026-12-08_14-30-05`), and a folder in which nothing was saved is removed again. A relative address in a cell is read against its row's page address. An unexpected error ends the download with what was saved so far and is written to Python's `logging`. The limits can be passed smaller than the declared ones, never larger, which is how the tests reach them quickly.
- **Works with:** `DownloadSites` (creates one per download; it checks every address and gives the robots gate and the fetcher of each site); `DownloadTally` (creates one per download and counts in); `FileNamer` (creates one per download); `ExportFolder` (keeps the folder inside `root` with); `CrawlObserver` (reports progress and log lines to); `CancelFlag` (stops on); `Dataset` (reads); `DownloadResult` (returns)
- **Public methods:**
  - `address_columns(dataset: Dataset) -> tuple[str, ...]`: the columns, other than the page address, in which at least one cell is an http or https address
  - `run(dataset: Dataset, column: str, observer: CrawlObserver, cancel: CancelFlag) -> DownloadResult`: never raises a `ScraperError`; raises `ValueError` when the dataset has no such column or it is the page address. When Stop or an unreadable robots.txt ends the download, the addresses not reached are not counted; when the limit on all bytes ends it, the file that would pass it and every address after it are counted as skipped
- **Public attributes:**
  - `root: Path`: folder every download stays inside

### `JobCodec`

- **Kind:** concrete class
- **Inherits from:** nothing
- **File:** `scrapelab/core/storage/job_codec.py`
- **Responsibility:** Converts a job to and from plain JSON-ready values.
- **Works with:** `ScrapeJob` (converts)
- **Public methods:**
  - `encode(job: ScrapeJob) -> dict[str, object]`: values that `json` can write
  - `decode(data: Mapping[str, object]) -> ScrapeJob`: raises `StorageError` when a value is missing or wrong
- **Notes:** `sign_in_first` is written with the job; a saved job without it, from an earlier version, reads as `False`.

### `RecipeStore`

- **Kind:** concrete class
- **Inherits from:** nothing
- **File:** `scrapelab/core/storage/recipe_store.py`
- **Responsibility:** Saves and loads recipes as JSON files in one folder.
- **Works with:** `JobCodec` (converts jobs with); `Recipe` (stores)
- **Public methods:**
  - `save(recipe: Recipe) -> Path`: writes the recipe and returns its file
  - `load(name: str) -> Recipe`: raises `StorageError` when the file is missing or damaged
  - `names() -> tuple[str, ...]`: saved recipe names, sorted, at most `MAX_RECIPES`
  - `delete(name: str) -> None`: removes one recipe

### `HistoryStore`

- **Kind:** concrete class
- **Inherits from:** nothing
- **File:** `scrapelab/core/storage/history_store.py`
- **Responsibility:** Keeps the last `MAX_HISTORY_RECORDS` runs in one JSON file.
- **Works with:** `RunRecord` (stores)
- **Public methods:**
  - `add(record: RunRecord) -> None`: appends a run, dropping the oldest past the limit
  - `records() -> tuple[RunRecord, ...]`: newest first
  - `clear() -> None`: forgets every run

### `RunSignals`

- **Kind:** concrete class
- **Inherits from:** `QObject`
- **File:** `scrapelab/ui/run/run_signals.py`
- **Responsibility:** Declares the Qt signals a run emits, so they arrive on the window's thread.
- **Public attributes:**
  - `log_added: Signal(object)`: a `LogEntry`
  - `progress_changed: Signal(int, int)`: page number and page limit
  - `robots_checked: Signal(object)`: a `RobotsVerdict`
  - `frame_captured: Signal(object)`: a `PreviewFrame`
  - `page_scraped: Signal(object, object)`: a `FetchedPage` and its datasets
  - `run_completed: Signal(object)`: the `ScrapeResult`
  - `run_failed: Signal(str)`: an unexpected error, as text
  - `download_completed: Signal(object)`: the `DownloadResult`
  - `sign_in_requested: Signal(str)`: the run waits for the user to sign in on this address
  - `pick_completed: Signal(object)`: the end of a pick, with the `PickedPart` the user clicked, or `None` when nothing was picked

### `SignalObserver`

- **Kind:** concrete class
- **Inherits from:** `CrawlObserver`
- **File:** `scrapelab/ui/run/signal_observer.py`
- **Responsibility:** Turns each report from the crawl into the matching Qt signal.
- **Works with:** `RunSignals` (emits through)

### `PickRunner`

- **Kind:** concrete class
- **Inherits from:** `QThread`
- **File:** `scrapelab/ui/run/pick_runner.py`
- **Responsibility:** Runs one pick on a worker thread, like `DownloadRunner` runs one download, and reports the outcome through `RunSignals.pick_completed` (a `PickedPart`, or `None` when nothing was picked) or `RunSignals.run_failed` for an unexpected error.
- **Works with:** `PickService` (runs); `SignalObserver` (hands to the service); `RunSignals` (emits through); `CancelFlag` (creates per pick)
- **Public methods:**
  - `start_pick(url: str) -> None`: starts the pick on the worker thread and returns at once, with a fresh `CancelFlag`; raises `ValueError` for a blank address and `RuntimeError` while a pick is under way or the previous pick's thread does not end within `RUNNER_STOP_TIMEOUT_SECONDS`
  - `stop() -> None`: asks the pick to stop waiting for the click; it then ends with `None`. Does nothing when no pick is going
  - `run() -> None`: Qt's thread body; emits `pick_completed`, or `run_failed` for an unexpected error
- **Notes:** created as `PickRunner(service: PickService, observer: SignalObserver, signals: RunSignals, parent=None)`. It is reusable: once a pick has ended, `start_pick()` starts the next one on the same object.

### `DownloadRunner`

- **Kind:** concrete class
- **Inherits from:** `QThread`
- **File:** `scrapelab/ui/run/download_runner.py`
- **Responsibility:** Runs one file download at a time off the window's thread, the way `ScrapeRunner` runs a job, and announces its end through `RunSignals`.
- **Works with:** `DownloadService` (runs); `SignalObserver` (passes to the service); `RunSignals` (emits the end of the download on); `CancelFlag` (creates one per download)
- **Public methods:**
  - `start_download(dataset: Dataset, column: str) -> None`: starts saving the files of that column; raises `RuntimeError` when a download is already going and `ValueError` when the dataset has no such column
  - `stop() -> None`: asks the download to stop
  - `run() -> None`: the thread's work; emits `download_completed`, or `run_failed` for an unexpected error

### `ScrapeRunner`

- **Kind:** concrete class
- **Inherits from:** `QThread`
- **File:** `scrapelab/ui/run/scrape_runner.py`
- **Responsibility:** Runs one job at a time on a worker thread so the window stays responsive.
- **Works with:** `ScrapeService` (runs the job with); `SignalObserver` (reports through); `CancelFlag` (stops with); `RunSignals` (announces the result on)
- **Public methods:**
  - `start_job(job: ScrapeJob) -> None`: starts the thread; raises `RunInProgressError` when a run is still going
  - `stop() -> None`: asks the current run to stop
  - `run() -> None`: the thread body, called by Qt
  - `continue_after_sign_in() -> None`: opens the gate of the run that is waiting for the user to sign in; does nothing when no run is waiting
- **Notes:** it creates one `SignInGate` for each run and passes it to `ScrapeService.run()`.

### `ThumbnailCache`

- **Kind:** concrete class
- **Inherits from:** nothing
- **File:** `scrapelab/ui/panels/thumbnail_cache.py`
- **Responsibility:** Makes and keeps the small pictures shown in tables. Only a file inside its root folder (the downloads folder) is read, only when its name ends in a raster picture type (`png`, `jpg`, `jpeg`, `gif`, `webp`, `bmp`), and only when its declared size is at most `MAX_THUMBNAIL_SOURCE_PIXELS`; it is decoded straight to `THUMBNAIL_HEIGHT`, never at full size, and at most `MAX_THUMBNAILS` are kept. Anything else, and a file that cannot be read as a picture, gives no picture and is remembered as such, so it is not tried again.
- **Public methods:**
  - `may_be_picture(path_text: str) -> bool`: whether a cell's text has the form of a saved picture's path (written under the root, a raster picture name, at most `MAX_PATH_TEXT_CHARS` long); nothing is read from the disk, so a table can ask it for every cell
  - `pixmap_for(path_text: str) -> QPixmap | None`: the small picture for a cell's text, or `None` when the text is not the path of a readable picture inside the root
  - `clear() -> None`: forgets every picture
- **Notes:** each picture type is read by Qt's reader for that type, never one guessed from the content, so a file that only claims to be a picture is not parsed as something else and SVG is never read. A picture wider than `THUMBNAIL_MAX_WIDTH` at full height is fitted inside that width instead. Qt scales JPEG while decoding; PNG, WebP, GIF and BMP are decoded and then scaled, which the pixel limit bounds. Texts that gave no picture are remembered, at most `MAX_UNREADABLE_PATHS`.

### `DatasetTableModel`

- **Kind:** concrete class
- **Inherits from:** `QAbstractTableModel`
- **File:** `scrapelab/ui/panels/dataset_table_model.py`
- **Responsibility:** Presents one dataset to a Qt table view. A cell that holds the path of a saved picture is shown as that picture, small, with the file's name beside it and the full path as its tooltip; the dataset itself, and so every export, keeps the path.
- **Works with:** `Dataset` (shows); `ThumbnailCache` (gets the small pictures from)
- **Public methods:**
  - `set_dataset(dataset: Dataset) -> None`: replaces what the table shows
  - `rowCount(parent: ModelIndex = ROOT_INDEX) -> int`: number of rows
  - `columnCount(parent: ModelIndex = ROOT_INDEX) -> int`: number of columns
  - `data(index: ModelIndex, role: int = DISPLAY_ROLE) -> object`: the text of one cell, and for the decoration role the small picture of a cell that holds a saved picture
  - `picture_columns() -> tuple[int, ...]`: the columns in which at least one cell has the form of a saved picture's path (`ThumbnailCache.may_be_picture`), decided once when the dataset is set and without reading any file, so the view can give them room
- **Notes:** `DatasetTableModel(thumbnails: ThumbnailCache, parent=None)`
  - `headerData(section: int, orientation: Qt.Orientation, role: int = DISPLAY_ROLE) -> object`: column names and row numbers

### `UrlBar`

- **Kind:** concrete class
- **Inherits from:** `QWidget`
- **File:** `scrapelab/ui/panels/url_bar.py`
- **Responsibility:** Holds the page address field, the Analyse button and the robots.txt chip.
- **Works with:** `RobotsVerdict` (shows)
- **Public methods:**
  - `url() -> str`: the address as typed, trimmed
  - `set_url(url: str) -> None`: fills the address field
  - `show_verdict(verdict: RobotsVerdict) -> None`: colours and words the robots.txt chip
  - `clear_verdict() -> None`: hides the chip
  - `completed(address: str) -> str`: the address with `https://` put in front when it has no scheme; raises `ValueError`, with a sentence for the user, for a blank or overlong address or a scheme other than http and https (static method)
  - `set_running(running: bool) -> None`: turns Analyse and the Enter key off while a run is going
  - `focus_address() -> None`: puts the cursor in the address field with its text selected
- **Public attributes:**
  - `analyse_requested: Signal(str)`: the user asked to analyse this address, which may be blank; nothing is sent while a run is going

### `SelectorFieldsEditor`

- **Kind:** concrete class
- **Inherits from:** `QWidget`
- **File:** `scrapelab/ui/panels/selector_fields_editor.py`
- **Responsibility:** Lets the user edit the list of field names and selectors. Rows are as tall as the theme's text fields, and selector and attribute cells are shown and edited in the theme's monospace font. A cell's text stays on one line, shortened with "…" when the column is too narrow, and its tooltip holds the whole text.
- **Works with:** `FieldSpec` (edits); `ThemeManager` (takes the monospace font families from)
- **Public methods:**
  - `fields() -> tuple[FieldSpec, ...]`: the rows that have a name and a selector
  - `set_fields(fields: tuple[FieldSpec, ...]) -> None`: replaces the rows

### `SetupPanel`

- **Kind:** concrete class
- **Inherits from:** `QWidget`
- **File:** `scrapelab/ui/panels/setup_panel.py`
- **Responsibility:** Holds the left side of the workspace: what to extract, crawl options, how pages are loaded, Run and Stop. "How to load pages" is a clearly visible choice of three: "Chrome, shown here" (the default: the page appears in the Live preview while it loads), "Chrome, in its own window" and "Fast, no browser", each with one line saying what it means. A tick "Show the pictures", on by default, says whether the images a run finds are fetched and shown in the Images table. The choice is a combo box with the meaning of the current choice in a line under it. In "My selectors", the button "Pick on the page" under the item selector asks for a pick, and the part the user clicked in Chrome's window then fills in the item selector and the fields.
- **Works with:** `SelectorFieldsEditor` (contains); `ScrapeJob` (builds and shows); `PickedPart` (shows); `BoundedSpinBox`, `BoundedDoubleSpinBox` (takes the page limit and the delay with); `ElidedLabel` (describes each kind in)
- **Public methods:**
  - `job(start_url: str) -> ScrapeJob`: the job the controls describe; raises `ValueError` with a message for the user
  - `set_job(job: ScrapeJob) -> None`: sets every control from a job
  - `set_picked(part: PickedPart) -> None`: switches to "My selectors", puts the part's item selector in its field and replaces the fields table with the part's fields; the crawl and loading options stay as they are. Raises `ValueError` when the part has more fields than the editor holds
  - `set_running(running: bool) -> None`: enables Run or Stop; "Pick on the page" is disabled with the other settings while something runs
  - `fetch_mode() -> FetchMode`: how the user chose to load pages; Analyse uses it too
  - `shows_pictures() -> bool`: whether the pictures a run finds are to be fetched and shown
- **Public attributes:**
  - `run_requested: Signal()`: the user pressed Run
  - `stop_requested: Signal()`: the user pressed Stop
  - `pick_requested: Signal()`: the user pressed "Pick on the page"
- **Notes:** a tick "Sign in first" under the page-loading choice, off at the start, with the line "Chrome opens the page and waits while you sign in yourself." Ticking it chooses "Chrome, in its own window", the only way it works, and choosing another way unticks it. It becomes `ScrapeJob.sign_in_first`, so a recipe keeps it.

### `PreviewPanel`

- **Kind:** concrete class
- **Inherits from:** `QWidget`
- **File:** `scrapelab/ui/panels/preview_panel.py`
- **Responsibility:** Shows the live preview: the newest picture of the hidden browser, a strip with the last picture of each of the last `MAX_PREVIEW_PAGES` pages, and the retrieved HTML.
- **Works with:** `PreviewFrame` (shows); `FetchedPage` (shows the HTML of)
- **Public methods:**
  - `show_frame(frame: PreviewFrame) -> None`: displays a picture as soon as it arrives
  - `show_page(page: FetchedPage) -> None`: fills the HTML view, cut at `MAX_HTML_PREVIEW_CHARS`
  - `end_run() -> None`: takes the "Live" badge away when a run ends, however it ends; the last picture, the strip and the HTML stay until the next `clear()`
  - `clear() -> None`: empties the panel before a run
  - `show_sign_in(url: str) -> None`: shows, in place of the picture, that the run is waiting for the user to sign in in the Chrome window, with a Continue button; `clear()`, `end_run()` and the first picture take it away
  - `show_picking(url: str) -> None`: brings the Picture view to the front and shows, in place of the picture and without a button, that the user is to click the part they want in Chrome's window, with the page's address in the toolbar; `end_run()` and `clear()` take it away
- **Notes:** `continue_requested: Signal()` is emitted when the user presses Continue on the sign-in message. The message says: sign in in the Chrome window, then press Continue; the application does not see or keep what you type there; nothing of the session is kept after the run; reading pages behind a sign-in is subject to that site's terms, so use it for your own account.

### `ResultsPanel`

- **Kind:** concrete class
- **Inherits from:** `QWidget`
- **File:** `scrapelab/ui/panels/results_panel.py`
- **Responsibility:** Holds the right side of the workspace: the live preview tab first, then one tab per dataset (or one tab for the empty state or the refusal), the export buttons, which work only when there is data and no run is going, and the refusal message with its two buttons, "View robots.txt" and "Enter another address". Dataset tables show no row numbers. A table with saved pictures shows them: the picture column is moved to the front and its rows are made tall enough.
- **Works with:** `DatasetTableModel` (fills tables with); `PreviewPanel` (contains); `Dataset` (shows); `RobotsVerdict` (explains)
- **Public methods:**
  - `show_datasets(datasets: tuple[Dataset, ...]) -> None`: rebuilds the dataset tabs
  - `show_refusal(verdict: RobotsVerdict) -> None`: explains that robots.txt blocks the address and shows the rule
  - `datasets() -> tuple[Dataset, ...]`: what is currently shown, for export
  - `set_running(running: bool) -> None`: turns the export buttons and "Save files" off while a run or a download is going
  - `current_dataset() -> Dataset | None`: the dataset of the tab in view
  - `set_download_columns(columns: tuple[str, ...]) -> None`: says which columns of the dataset in view hold addresses; "Save files" works only when there is one, the dataset has rows and nothing is running; raises `ValueError` for a column the dataset does not have. The panel forgets the columns whenever the tab in view changes
  - `replace_dataset(dataset: Dataset) -> None`: shows a dataset in place of the one with the same name, as after its `file` column was added; raises `ValueError` when no dataset of that name is shown
  - `open_robots_txt() -> None`: opens the robots.txt of the refused address in the user's web browser
  - `open_in_browser(address: str) -> bool`: hands an http or https address to the web browser and says whether it did; a test overrides it to record the address instead
  - `show_preview() -> None`: brings the Live preview tab into view
  - `select_dataset(name: str) -> None`: brings the tab of that dataset into view; raises `ValueError` when no dataset of that name is shown
  - `clear() -> None`: empties the panel
- **Public attributes:**
  - `export_requested: Signal(object)`: the `ExportFormat` the user chose
  - `new_address_requested: Signal()`: the user pressed "Enter another address" on the refusal
  - `download_requested: Signal()`: the user pressed "Save files" for the dataset shown
  - `current_dataset_changed: Signal()`: the dataset in view may have changed: another tab, new datasets, a replaced dataset, the empty state or the refusal
- **Notes:** `ResultsPanel(preview, thumbnails: ThumbnailCache, parent=None)`; `clear()` also empties the thumbnail cache. `DesktopApp` builds the cache on `DownloadService.root`.

### `ElidedLabel`

- **Kind:** concrete class
- **Inherits from:** `QLabel`
- **File:** `scrapelab/ui/panels/elided_label.py`
- **Responsibility:** Shows one line of text shortened with "…" to the room there is, keeps the whole text in its tooltip, and never asks its window to grow.
- **Public methods:**
  - `set_full_text(text: str) -> None`: sets the text to show and to keep in the tooltip
  - `sizeHint() -> QSize`: the size of the whole text
  - `minimumSizeHint() -> QSize`: no width at all, so a long text cannot widen the window
  - `resizeEvent(event: QResizeEvent) -> None`: shortens the text again for the new width
- **Public attributes:**
  - `full_text: str`: the whole text

### `BoundedSpinBox`

- **Kind:** concrete class
- **Inherits from:** `QSpinBox`
- **File:** `scrapelab/ui/panels/bounded_spin_box.py`
- **Responsibility:** A whole-number field that turns a typed number outside its range into the nearest allowed one, where Qt would drop the keystroke.
- **Public methods:**
  - `validate(text: str, position: int) -> object`: lets a number outside the range be typed
  - `fixup(text: str) -> str`: brings such a number to the nearest limit

### `BoundedDoubleSpinBox`

- **Kind:** concrete class
- **Inherits from:** `QDoubleSpinBox`
- **File:** `scrapelab/ui/panels/bounded_double_spin_box.py`
- **Responsibility:** The same as `BoundedSpinBox`, for a decimal number.
- **Public methods:**
  - `validate(text: str, position: int) -> object`: lets a number outside the range be typed
  - `fixup(text: str) -> str`: brings such a number to the nearest limit

### `LogPanel`

- **Kind:** concrete class
- **Inherits from:** `QWidget`
- **File:** `scrapelab/ui/panels/log_panel.py`
- **Responsibility:** Shows the activity log, keeping the last `MAX_LOG_LINES` lines.
- **Works with:** `LogEntry` (shows)
- **Public methods:**
  - `append(entry: LogEntry) -> None`: adds one line
  - `clear() -> None`: empties the log
- **Public attributes:**
  - `time_color: Property(QColor)`: colour of the time stamp, set by the theme's style sheet
  - `info_color: Property(QColor)`: colour of INFO lines
  - `warning_color: Property(QColor)`: colour of WARNING lines
  - `error_color: Property(QColor)`: colour of ERROR lines

### `RunStatusBar`

- **Kind:** concrete class
- **Inherits from:** `QStatusBar`
- **File:** `scrapelab/ui/panels/run_status_bar.py`
- **Responsibility:** Shows the state of the run: status word, progress bar, row count, and a note that is shortened to the room there is.
- **Works with:** `ScrapeResult` (summarises); `DownloadResult` (summarises); `ElidedLabel` (shows the note in)
- **Public methods:**
  - `show_progress(page_number: int, max_pages: int) -> None`: updates the bar and "Page n of m"
  - `show_rows(row_count: int) -> None`: updates the row count
  - `show_result(result: ScrapeResult) -> None`: shows how the run ended
  - `show_starting() -> None`: says "Starting…" between Run being pressed and the first report
  - `show_saving() -> None`: says "Saving files" before the first file is reported, keeping the row count
  - `show_file_progress(file_number: int, file_count: int) -> None`: says "Saving files" with the bar and "File n of m"
  - `show_download_result(result: DownloadResult) -> None`: shows how saving the files ended ("Files saved", "Stopped" or "No files saved"), the number of files saved, and the result's message with the folder in the note
  - `show_download_failed(message: str) -> None`: says "Failed" after an unexpected error while files were saved
  - `show_idle() -> None`: resets to "Ready"
  - `show_picking() -> None`: says "Waiting for you to pick a part of the page", with the page, the progress bar and the row count hidden and the note emptied

### `RecipeDialog`

- **Kind:** concrete class
- **Inherits from:** `QDialog`
- **File:** `scrapelab/ui/dialogs/recipe_dialog.py`
- **Responsibility:** Lets the user pick a saved recipe to open or delete.
- **Works with:** `RecipeStore` (lists and loads with)
- **Public methods:**
  - `chosen() -> Recipe | None`: the recipe to open, or `None` when the dialog was cancelled

### `HistoryDialog`

- **Kind:** concrete class
- **Inherits from:** `QDialog`
- **File:** `scrapelab/ui/dialogs/history_dialog.py`
- **Responsibility:** Lists past runs, newest first.
- **Works with:** `HistoryStore` (reads)

### `UserDialogs`

- **Kind:** concrete class
- **Inherits from:** nothing
- **File:** `scrapelab/ui/dialogs/user_dialogs.py`
- **Responsibility:** Asks the user the questions the controller needs answered, and opens the work folder in the file manager, so the controller never opens a dialog itself and can be tested with a stand-in.
- **Works with:** `RecipeDialog` (shows); `HistoryDialog` (shows); `RecipeStore` (passes on); `HistoryStore` (passes on); `ExportFormat` (names the file type by)
- **Public methods:**
  - `choose_download_column(columns: tuple[str, ...]) -> str | None`: asks which column's files to save when a dataset has several address columns, in a small list dialog titled "Save files"; `None` when the user cancels
  - `ask_export_path(export_format: ExportFormat, folder: Path) -> Path | None`: asks where to save an export, starting in the export folder; `None` when cancelled
  - `ask_recipe_name(suggestion: str) -> str | None`: asks for a recipe name; `None` when cancelled
  - `choose_recipe() -> Recipe | None`: shows the recipe dialog and returns the recipe to open
  - `show_history() -> None`: shows the history dialog
  - `open_folder(folder: Path) -> None`: opens a folder in the system's file manager, such as Explorer, making it first when it does not exist yet; tells the user in a message box when it cannot be made or the file manager does not open
  - `show_message(title: str, text: str) -> None`: tells the user something went wrong, in plain words

### `Theme`

- **Kind:** enum
- **Inherits from:** nothing
- **File:** `scrapelab/ui/app/theme.py`
- **Responsibility:** Names the window's colour theme.
- **Members:** `LIGHT`, `DARK`

### `ThemeManager`

- **Kind:** concrete class
- **Inherits from:** nothing
- **File:** `scrapelab/ui/app/theme_manager.py`
- **Responsibility:** Applies the Fusion style, the application font, and the light or dark palette and style sheet to the application. Its docstring lists the `role` and `tone` properties widgets are styled by.
- **Works with:** `Theme` (applies)
- **Public methods:**
  - `apply(theme: Theme) -> None`: switches the whole application
  - `toggle() -> Theme`: switches to the other theme and returns it
- **Public attributes:**
  - `theme: Theme`: the theme now applied

### `MainWindow`

- **Kind:** concrete class
- **Inherits from:** `QMainWindow`
- **File:** `scrapelab/ui/app/main_window.py`
- **Responsibility:** Lays out the workspace: header buttons (Open recipe, Save recipe, History, Work folder and the theme button), address bar, setup panel, results panel, activity log and status bar.
- **Works with:** `UrlBar` (contains); `SetupPanel` (contains); `ResultsPanel` (contains); `LogPanel` (contains); `RunStatusBar` (contains)
- **Public methods:**
  - `set_recipe_name(name: str, edited: bool = False) -> None`: shows the open recipe's name in the header, followed by "(edited)" when the settings no longer match it
  - `closeEvent(event: QCloseEvent) -> None`: announces that the window is closing
- **Public attributes:**
  - `open_recipe_requested: Signal()`: the user pressed Open recipe
  - `save_recipe_requested: Signal()`: the user pressed Save recipe
  - `history_requested: Signal()`: the user pressed History
  - `work_folder_requested: Signal()`: the user pressed Work folder
  - `theme_toggle_requested: Signal()`: the user pressed the theme button
  - `closing: Signal()`: the window is about to close

### `WorkspaceController`

- **Kind:** concrete class
- **Inherits from:** `QObject`
- **File:** `scrapelab/ui/app/workspace_controller.py`
- **Responsibility:** Connects the window's requests to the runner, the stores and the exporters, and the run's signals back to the panels. It completes an address typed without a scheme, refuses a blank or unusable one before anything starts, switches the panels between running and idle together, and shows the refusal view when a blocked run has no data. It also starts and stops a pick ("Pick on the page"), fills "My selectors" with the picked part, and opens the work folder from the header's Work folder button.
- **Works with:** `MainWindow` (listens to); `UrlBar` (reads and updates); `SetupPanel` (reads and updates); `ResultsPanel` (updates); `PreviewPanel` (updates); `LogPanel` (updates); `RunStatusBar` (updates); `ScrapeRunner` (starts and stops); `RunSignals` (listens to); `UserDialogs` (asks the user through); `ExportService` (exports with); `DownloadService` (asks which columns hold addresses); `DownloadRunner` (starts and stops); `PickRunner` (starts and stops); `PickedPart` (hands to the setup panel); `RecipeStore` (saves with); `HistoryStore` (records runs in); `ThemeManager` (switches theme with)
- **Public methods:**
  - `analyse(url: str) -> None`: runs a one-page auto-detect job on the address, loaded the way the setup panel says (`SetupPanel.fetch_mode()`)
  - `run() -> None`: runs the job the setup panel describes
  - `pick() -> None`: completes the address bar's address with `https://` when it has no scheme and starts `PickRunner` on it; while the pick waits, the panels are in their running state, the Live preview shows the picking message (`PreviewPanel.show_picking()`) and the status bar says so (`RunStatusBar.show_picking()`). A blank address, another scheme, and a start while a run, a download or another pick is going start nothing and are told in the status bar and the log
  - `open_work_folder() -> None`: opens the work folder in the system's file manager (`UserDialogs.open_folder()`)
  - `stop() -> None`: asks the current run, download or pick to stop
  - `export(export_format: ExportFormat) -> None`: asks where to save, then exports what the results panel shows
  - `open_recipe() -> None`: shows the recipe dialog and loads the choice into the panels
  - `save_recipe() -> None`: asks for a name and saves the current settings
  - `download_files() -> None`: saves the files of the dataset in view, asking which column when there are several; while it runs the panels are in their running state and Stop stops it; at the end the results show the new `file` column. It refuses, with a line in the log and the status bar, when no table with rows is in view, the table has no address column, or a run or a download is going; a run is refused the same way while files are being saved. A download is not written to the history and leaves the recipe name alone
  - `show_history() -> None`: shows the history dialog
  - `toggle_theme() -> None`: switches between light and dark
  - `shutdown() -> None`: hides the window at once, then stops the run, the download and the pick and waits for their threads, for at most `RUNNER_STOP_TIMEOUT_SECONDS`; the thread is never forced to end
- **Notes:** when a run starts in one of the Chrome modes, the controller brings the Live preview into view (`ResultsPanel.show_preview()`); when it ends with data and the preview is still in view, the first table (a table the user opened meanwhile stays in view). When Chrome cannot be started, the message names the remedy: choose "Fast, no browser", or install Google Chrome.
- **Notes:** when a run ends as completed or at the page limit, `SetupPanel.shows_pictures()` is on and the result has an Images table with rows, the controller starts `DownloadRunner` for its `src` column by itself, as if the user had pressed "Save files" on it: same rules, same limits, same folder, Stop works. It does not do so after Stop, a refusal or a failure. The run's history record is written first, and when the pictures are in, the Images tab comes into view.
- **Notes:** signing in. On `RunSignals.sign_in_requested` the controller shows the sign-in message in the Live preview, brings it into view, and says "Waiting for you to sign in" in the status bar and the log. Continue calls `ScrapeRunner.continue_after_sign_in()`; Stop and closing the window work as during any run. Analyse uses the tick too. The pictures and files of a signed-in run are fetched outside Chrome, without the session, so those behind the sign-in are reported as not saved.
- **Notes:** picking. On `RunSignals.pick_completed` with a `PickedPart`, the controller ends the running state, calls `SetupPanel.set_picked()` and writes one log line saying how many parts of the page match; with `None` it only ends the running state, since the pick's own last log line says why nothing was picked. A `run_failed` during a pick is shown in a message box, and nothing is filled in. A pick is not a run: it is not written to the history.
- **Notes:** created with, besides the panels, runners, services and stores, `pick_runner: PickRunner` and `work_folder: Path`; the first line of the activity log names the work folder and says that pictures and files go in its `downloads` folder and exports in its `exports` folder.

### `DesktopApp`

- **Kind:** concrete class
- **Inherits from:** nothing
- **File:** `scrapelab/ui/app/desktop_app.py`
- **Responsibility:** Builds the Qt application, the window with its panels, the scrape, download and pick runners and the controller, then runs the event loop.
- **Works with:** `MainWindow` (creates); `WorkspaceController` (creates); `ScrapeRunner` (creates); `ThemeManager` (creates); `UserDialogs` (creates); `DownloadRunner` (creates); `PickRunner` (creates); `ScrapeService` (passes on); `ExportService` (passes on); `DownloadService` (passes on); `PickService` (passes on); `RecipeStore` (passes on); `HistoryStore` (passes on)
- **Public methods:**
  - `run() -> int`: shows the window and returns the process exit code
- **Notes:** created as `DesktopApp(service, exports, recipes, history, downloads, picks: PickService, work_folder: Path)`. `picks` runs each pick on the pick runner's worker thread; `work_folder` is the folder the stores, the exports and the downloads live in, named in the activity log and opened by the header's Work folder button.

### `WorkFolder`

- **Kind:** dataclass
- **Inherits from:** nothing
- **File:** `scrapelab/ui/app/work_folder.py`
- **Responsibility:** Names the one folder that holds everything the application keeps: recipes, the run history, exports and the files a run saves, the pictures among them. It is chosen from `--work-dir PATH`, else the environment variable `SCRAPELAB_WORK` (`WORK_FOLDER_VARIABLE`), else a default, and made at start.
- **Public attributes:**
  - `root: Path`: absolute path of the work folder; a relative path raises `ValueError`
  - `recipes: Path`: the `recipes` folder inside it (property)
  - `history_file: Path`: the `history.json` file inside it (property)
  - `exports: Path`: the `exports` folder inside it (property)
  - `downloads: Path`: the `downloads` folder inside it, where saved files and pictures go (property)
- **Public methods:**
  - `choose(argument: str | None, environment: Mapping[str, str], default: Path) -> WorkFolder`: the folder named by `--work-dir`, else by `SCRAPELAB_WORK` in `environment`, else `default`; a blank value counts as not given, `~` is expanded and the path made absolute; nothing is created (class method)
  - `create() -> None`: makes the folder with its parents when it does not exist yet; raises `ValueError` with a sentence for the user when the path is an existing file or the folder cannot be made
- **Notes:** frozen. `main.py` uses `~/scrapelab` as the default. Nothing is written inside the folder until a recipe, a run record, an export or a downloaded file is saved.

## Data flow

1. `main()` chooses the work folder (`WorkFolder.choose()`: `--work-dir PATH`, else `SCRAPELAB_WORK`, else `~/scrapelab`) and makes it, then creates one `requests.Session`, two `ChromeDriverFactory` objects (hidden Chrome, and Chrome in its own window), a `JobPlanner`, a `ScrapeService`, an `ExportService` with its four exporters, a `JobCodec`, a `RecipeStore` and a `HistoryStore`, then starts `ConsoleApp` with a `ConsoleObserver` (with `--headless URL`, and optionally `--max-pages N` and `--next SELECTOR_OR_PATTERN`) or `DesktopApp`, which also gets a `PickService` and the work folder.
2. In the window, the user types an address and presses Analyse or Run. `WorkspaceController` asks `SetupPanel.job()` for a `ScrapeJob` and hands it to `ScrapeRunner.start_job()`, which runs `ScrapeService.run()` on a worker thread.
3. `ScrapeService` asks `JobPlanner.plan()` for a `CrawlPlan`. The planner creates a `UrlPolicy` for the start address, and the address is refused here if it is not plain http or https, or if its path is written with a backslash or an encoded slash.
4. When the job says to sign in first, the service shows the start address in the Chrome window (`PageSource.present()`), reports `CrawlObserver.sign_in_requested()` and waits on the run's `SignInGate` until the user presses Continue, Stop, or `SIGN_IN_TIMEOUT_SECONDS` pass; meanwhile nothing is read and no picture is taken. robots.txt is asked about the start address before the window opens. Before each page, `RobotsGate.check()` answers for that address. A blocked address ends the run with status `BLOCKED`; nothing is requested from the page, and the verdict with its rule goes to `CrawlObserver.robots_checked()`. The same question is asked for every redirect: `HttpPageSource` asks before it requests each hop, and `BrowserPageSource` asks about the address the page ended on before its HTML is read. A refused redirect raises `RobotsDisallowedError`, which ends the run with status `BLOCKED` in the same way.
5. `PageSource.fetch()` downloads the page. With `BrowserPageSource`, `FrameRecorder.capture()` takes a picture every `PREVIEW_FRAME_INTERVAL_SECONDS` while the page loads, then `FrameRecorder.scan()` takes one at each scroll step and one with the matched elements outlined. Each `PreviewFrame` goes to `CrawlObserver.frame_captured()` at once, so the window shows the page live. The HTML is read after `scan()` has removed the outline, and the address is checked again. In Chrome mode the browser follows redirects by itself and loads the page's own scripts, images and fonts from wherever the page asks, like any browser: a redirect to another site is noticed at the next loading step, before a picture is taken, and its HTML is never read, but the request to it has been made. A page that moves itself with JavaScript in the instant between the address check and the picture can still appear in one picture; its HTML is never read either. robots.txt is asked about the address the page ended on when it differs from the one requested; a refused page may already have shown loading pictures, but it is never scrolled and its HTML is never read. Loading stops after `PAGE_LOAD_TIMEOUT_SECONDS` or when the user presses Stop (`RunCancelledError`, status `CANCELLED`), which is answered within about `LOADING_STEP_TIMEOUT_SECONDS`.
6. Each `Extractor.extract()` turns the page into datasets, `DatasetMerger.add()` joins them to earlier pages, and `CrawlObserver.page_done()` reports the page.
7. `Paginator.next_url()` gives the next address. The run ends with status `COMPLETED` when it returns `None` or an address already scraped in this run, or when a page after the first fails with `FetchError` (the usual end of a `{page}` pattern); with `PAGE_LIMIT` when `max_pages` pages were scraped and a next address was still there; with `CANCELLED` when `CancelFlag` was cancelled; and with `FAILED` for any other error, also on a later page. Between pages `CancelFlag.wait()` holds the politeness delay.
8. `PageSource.close()` runs whenever `open()` did; a source that was never opened, because robots.txt refused the first address, is not closed. `ScrapeService.run()` returns a `ScrapeResult`.
9. `SignalObserver` turns every report into a signal on `RunSignals`; `WorkspaceController` passes them to `LogPanel`, `RunStatusBar`, `UrlBar`, `PreviewPanel` and `ResultsPanel`, and adds a `RunRecord` to `HistoryStore`.
10. When the user presses an export button, `UserDialogs.ask_export_path()` asks where to save, and `ExportService.export()` writes the datasets with the matching `Exporter` and returns the files created.
11. When a run ends well with an Images table and "Show the pictures" is on, or when the user presses "Save files", `WorkspaceController.download_files()` takes the dataset in view and its address column (`DownloadService.address_columns()`, and `UserDialogs.choose_download_column()` when there are several) and starts `DownloadRunner`. `DownloadService.run()` makes a new folder under the work folder's `downloads` folder, then for each different address in the column: `UrlPolicy` keeps it to the site of the dataset's first page, `RobotsGate` is asked, `FileFetcher.fetch()` saves the file, and the service waits `FILE_DELAY_SECONDS`. Another site, a refusal by robots.txt, a page, a file over `MAX_FILE_BYTES` and a failed download are counted and logged, and the loop goes on; Stop, `MAX_DOWNLOAD_FILES` and `MAX_DOWNLOAD_BYTES` end it. The `DownloadResult` carries the dataset with its new `file` column, which the results panel shows and every export then includes. A download is not a run: it is not written to the history.
12. When the user presses "Pick on the page" in "My selectors", `SetupPanel` emits `pick_requested` and `WorkspaceController.pick()` completes the address bar's address and hands it to `PickRunner.start_pick()`; the Live preview and the status bar say that the program waits for the user's pick. On the worker thread `PickService.pick()` checks the address with `UrlPolicy` and robots.txt, opens it in Chrome's own window, and `ElementPicker` arms the page: the element under the pointer is outlined, and the click is taken by the script, so nothing on the page is followed or pressed. The clicked part comes back, checked, as a `PickedPart`, and Chrome is quit. `PickRunner` emits `RunSignals.pick_completed`; the controller calls `SetupPanel.set_picked()`, which fills in the item selector and the default fields, and logs how many parts of the page match. The user then presses Run, which goes on from step 2. Stop, closing the Chrome window or `PICK_TIMEOUT_SECONDS` end the pick with `None`, and nothing is filled in.

## Declared limits

| Constant | Value | Declared in | Why this value |
| --- | --- | --- | --- |
| `USER_AGENT` | `"scrapelab-educational/1.0"` | `scrapelab/core/limits.py` | Says honestly what is making the requests; also the name looked up in robots.txt. |
| `MAX_PAGES` | 50 | `scrapelab/core/limits.py` | Enough for a course exercise, small enough that no site notices the load. |
| `DEFAULT_DELAY_SECONDS` | 2.0 | `scrapelab/core/limits.py` | A polite default pause between pages. |
| `MIN_DELAY_SECONDS` | 1.0 | `scrapelab/core/limits.py` | The user may not go faster than one page a second. |
| `MAX_DELAY_SECONDS` | 60.0 | `scrapelab/core/limits.py` | Keeps a typing mistake from stalling a run for hours. |
| `REQUEST_TIMEOUT_SECONDS` | 15.0 | `scrapelab/core/limits.py` | Longest one HTTP request may take from sending it to the last byte of the answer, robots.txt included; each redirect hop gets its own. Stop is noticed between two pieces of an answer; a server that sends nothing at all is waited for up to this limit. |
| `PAGE_LOAD_TIMEOUT_SECONDS` | 30.0 | `scrapelab/core/limits.py` | Longest wait for Chrome to load one page, measured on a clock; also Chrome's script timeout once the page is loaded. |
| `LOADING_STEP_TIMEOUT_SECONDS` | 1.0 | `scrapelab/core/sources/browser_page_source.py` | Chrome's script timeout while a page loads. Until the server answers, Chrome answers no question about the page; this keeps one loading step, and so the answer to Stop, to about a second. |
| `PREVIEW_FRAME_INTERVAL_SECONDS` | 0.3 | `scrapelab/core/limits.py` | Pause between live pictures: about three a second, smooth enough to follow without slowing the page. |
| `MAX_LOADING_FRAMES` | 100 | `scrapelab/core/limits.py` | Most pictures taken while one page loads. At 0.3 s apart that is 30 s of pauses; taking the pictures costs time too, so the clock limit `PAGE_LOAD_TIMEOUT_SECONDS` usually ends the wait first. |
| `MAX_REDIRECTS` | 5 | `scrapelab/core/limits.py` | Redirect chains longer than this are loops or traps. |
| `MAX_RESPONSE_BYTES` | 5 000 000 | `scrapelab/core/limits.py` | A page of HTML is far smaller; anything bigger is not a page. |
| `MAX_URL_LENGTH` | 2 000 | `scrapelab/core/limits.py` | The practical limit browsers and servers agree on. |
| `MAX_FIELDS` | 20 | `scrapelab/core/limits.py` | More fields than fit on screen in the editor and the table. |
| `MAX_ROWS_PER_DATASET` | 50 000 | `scrapelab/core/limits.py` | Keeps memory and the table view responsive. |
| `MAX_DATASETS` | 40 | `scrapelab/core/limits.py` | One tab each; more cannot be navigated. |
| `MAX_JSON_LD_NODES` | 5 000 | `scrapelab/core/limits.py` | Bounds the walk through nested JSON-LD without recursion. |
| `MAX_LOG_LINES` | 2 000 | `scrapelab/core/limits.py` | The log panel keeps the latest lines only. |
| `PREVIEW_WINDOW_WIDTH` | 1 280 | `scrapelab/core/limits.py` | Width of the hidden Chrome window, so pictures look like a desktop page. |
| `PREVIEW_WINDOW_HEIGHT` | 800 | `scrapelab/core/limits.py` | Height of the hidden Chrome window and of one scroll step. |
| `MAX_SCROLL_STEPS` | 20 | `scrapelab/core/limits.py` | Pictures taken while scrolling one page; bounds time and memory per page, and is deep enough for pictures a script loads as they come into view. |
| `MAX_PICTURE_SOURCES` | 10 | `scrapelab/core/limits.py` | Elements looked at around an image for the `<source>` of its `<picture>`. |
| `MAX_IMAGE_HEADINGS` | 5 000 | `scrapelab/core/limits.py` | Headings of one page that take part in naming its images. |
| `MAX_HEADING_REACH` | 6 | `scrapelab/core/limits.py` | Levels looked up from an image for the block that holds its heading. |
| `MAX_BLOCK_HEADINGS` | 3 | `scrapelab/core/limits.py` | Most headings a block may hold and still count as one item; more gives an empty `heading` cell. |
| `MAX_IMAGE_HEADING_STEPS` | 100 | `scrapelab/core/limits.py` | Steps taken inside one heading to read its text for the `heading` cell, a step being the start or the end of an element; keeps nested headings cheap. |
| `MAX_IMAGE_HEADING_CHARS` | 300 | `scrapelab/core/limits.py` | Characters kept of one heading in the `heading` cell. |
| `MAX_PICTURE_SITES` | 8 | `scrapelab/core/limits.py` | Other sites one download of pictures may take them from; bounds the robots.txt files read. |
| `SCROLL_PAUSE_SECONDS` | 0.4 | `scrapelab/core/limits.py` | Lets lazy content appear after each scroll step. |
| `MAX_HIGHLIGHTED_ELEMENTS` | 500 | `scrapelab/core/limits.py` | Elements outlined in one picture. |
| `MAX_SCREENSHOT_BYTES` | 4 000 000 | `scrapelab/core/limits.py` | A larger picture is skipped instead of sent to the window. |
| `MAX_HTML_PREVIEW_CHARS` | 200 000 | `scrapelab/core/limits.py` | Length of HTML shown in the preview's HTML view. |
| `MAX_PREVIEW_PAGES` | 12 | `scrapelab/core/limits.py` | Pages kept in the preview strip; older pictures are dropped. |
| `MAX_RECIPES` | 200 | `scrapelab/core/limits.py` | Recipes listed in the dialog. |
| `MAX_HISTORY_RECORDS` | 500 | `scrapelab/core/limits.py` | Runs kept in the history file. |
| `RUNNER_STOP_TIMEOUT_SECONDS` | 45.0 | `scrapelab/core/limits.py` | Longest the window waits for a run to stop when closing, and longest `start_job` waits for the thread of a run that has already ended. A stop is noticed within one loading step or one read, so this is a safety margin, not the usual wait. |
| `DRIVER_COMMAND_TIMEOUT_SECONDS` | 15.0 | `scrapelab/core/limits.py` | Longest one command to the browser driver may take; it is sent once, and after one failure the browser is given up. Ordinary commands take well under a second, so this is how long a page with busy JavaScript can hold a run or delay Stop. Starting the browser is the exception: Selenium gives that first command 120 s and offers no way to change it for Chrome. |
| `MAX_DOWNLOAD_FILES` | 200 | `scrapelab/core/limits.py` | Files one download may save; the rest are skipped and counted. |
| `MAX_FILE_BYTES` | 20 000 000 | `scrapelab/core/limits.py` | Largest single file saved; a larger one is skipped. |
| `MAX_DOWNLOAD_BYTES` | 500 000 000 | `scrapelab/core/limits.py` | Most bytes one download may write in all. |
| `FILE_DELAY_SECONDS` | 0.5 | `scrapelab/core/limits.py` | Pause between two files. Shorter than between pages, because a browser showing the page would fetch them all at once. |
| `FILE_TIMEOUT_SECONDS` | 60.0 | `scrapelab/core/limits.py` | Longest one file request may take from sending it to its last byte; each redirect hop gets its own. |
| `FILE_NAME_MAX_CHARS` | 80 | `scrapelab/core/limits.py` | Longest file name given to a downloaded file. |
| `MAX_TABLES_PER_PAGE` | 200 | `scrapelab/core/limits.py` | Tables one page may hold, nested ones included; counted before any is read. |
| `MAX_TABLE_CELLS_PER_PAGE` | 1 000 000 | `scrapelab/core/limits.py` | Table cells read on one page. |
| `MAX_TABLE_DEPTH` | 10 | `scrapelab/core/limits.py` | How deep tables inside tables are followed. |
| `WATCH_STEP_SECONDS` | 0.05 | `scrapelab/core/sources/request_guard.py` | How often the guard of a request looks at the clock and at Stop. |
| `WATCHER_JOIN_SECONDS` | 1.0 | `scrapelab/core/sources/request_guard.py` | Longest wait for the guard's watcher thread to end after its request. |
| `TASKKILL_TIMEOUT_SECONDS` | 10.0 | `scrapelab/core/sources/guarded_chrome.py` | Longest wait for a given-up browser's processes to end. |
| `MAX_CAUSE_DEPTH` | 12 | `scrapelab/core/sources/request_failure_wording.py` | How far the chain of causes behind a failed request is followed. |
| `MAX_COLUMNS_PER_DATASET` | 500 | `scrapelab/core/limits.py` | Columns one dataset may have, the page-address column included, on one page and united across pages; a wider table is not a table of data. |
| `THUMBNAIL_HEIGHT` | 64 | `scrapelab/ui/panels/thumbnail_cache.py` | Height in pixels of a picture shown in a table; large enough to recognise, small enough for many rows. |
| `MAX_THUMBNAILS` | 200 | `scrapelab/ui/panels/thumbnail_cache.py` | Small pictures kept; equal to `MAX_DOWNLOAD_FILES`, the most one download can save. |
| `MAX_THUMBNAIL_SOURCE_PIXELS` | 40 000 000 | `scrapelab/ui/panels/thumbnail_cache.py` | Largest picture, in pixels, that is decoded for a thumbnail; a file that declares more is shown as a name only. |
| `THUMBNAIL_MAX_WIDTH` | 128 | `scrapelab/ui/panels/thumbnail_cache.py` | Widest a picture in a table may be; a wider one is fitted inside it. |
| `MAX_UNREADABLE_PATHS` | 2 000 | `scrapelab/ui/panels/thumbnail_cache.py` | Texts remembered as giving no picture, so they are not tried again. |
| `MAX_PATH_TEXT_CHARS` | 4 096 | `scrapelab/ui/panels/thumbnail_cache.py` | Longest cell text looked at as a possible picture path. |
| `MAX_ITEM_DEPTH` | 10 | `scrapelab/core/limits.py` | Records read inside other records; deeper ones are skipped. |
| `MAX_NESTED_ITEM_NODES` | 10 000 000 | `scrapelab/core/limits.py` | Elements looked at while reading the fields of nested records on one page; about eight passes over the largest page. |
| `MAX_RECORD_TEXT_CHARS` | 100 000 000 | `scrapelab/core/limits.py` | Characters read for one page's records: `MAX_FIELDS` times `MAX_RESPONSE_BYTES`. |
| `MAX_HEADING_DEPTH` | 6 | `scrapelab/core/limits.py` | Headings listed inside other headings; nested headings are broken markup or a trap. |
| `MAX_LINK_DEPTH` | 6 | `scrapelab/core/limits.py` | Links listed inside other links. |
| `MAX_JSON_LD_BLOCKS` | 1 000 | `scrapelab/core/limits.py` | JSON-LD blocks read on one page. |
| `MAX_ANCESTOR_STEPS` | 5 000 000 | `scrapelab/core/extractors/extractor.py` | Steps climbed from matched elements to their ancestors on one page; equal to `MAX_RESPONSE_BYTES`, so no page within the size limit reaches it. |
| `FOLDER_NAME_MAX_CHARS` | 40 | `scrapelab/core/downloads/download_service.py` | Length of the dataset name used in a download folder's name. |
| `MAX_FOLDER_ATTEMPTS` | 100 | `scrapelab/core/downloads/download_service.py` | Numbered folder names tried when one is taken. |
| `MAX_NAMES` | 200 | `scrapelab/core/downloads/file_namer.py` | Names one download gives; equal to `MAX_DOWNLOAD_FILES`. |
| `PICK_TIMEOUT_SECONDS` | 300.0 | `scrapelab/core/limits.py` | Longest a pick waits for the user's click; a forgotten Chrome window does not stay open for ever. |
| `PICK_POLL_SECONDS` | 0.3 | `scrapelab/core/limits.py` | Pause between two looks at whether the user has clicked. |
| `MAX_PICK_FIELDS` | 8 | `scrapelab/core/limits.py` | Default fields proposed for a picked part. |
| `MAX_PICK_SELECTOR_CHARS` | 500 | `scrapelab/core/limits.py` | Longest selector accepted from the picking script. |
| `SIGN_IN_TIMEOUT_SECONDS` | 600.0 | `scrapelab/core/limits.py` | Longest a run waits for the user to sign in; ten minutes is enough for a password and a second factor, and a forgotten window does not hold the application for ever. |
| `PROFILE_REMOVE_ATTEMPTS` | 5 | `scrapelab/core/sources/browser_profile.py` | Tries to remove a closed browser's profile folder, a short pause apart. |
| `CONSOLE_PAGES` | 1 | `scrapelab/core/crawl/console_app.py` | Pages a command-line run scrapes unless `--max-pages` says otherwise. |
| `FILE_NAME_PART_MAX_CHARS` | 64 | `scrapelab/core/exporters/csv_exporter.py` | Length of the dataset name used inside a CSV file name. |
| `IDENTIFIER_MAX_CHARS` | 64 | `scrapelab/core/exporters/sqlite_exporter.py` | Length of a cleaned SQLite table or column name. |
| `SHEET_NAME_MAX_CHARS` | 31 | `scrapelab/core/exporters/xlsx_exporter.py` | Excel's own limit for a sheet name. |
| `CELL_MAX_CHARS` | 32 767 | `scrapelab/core/exporters/xlsx_exporter.py` | Excel's own limit for the text of one cell. |
| `CHARSET_SNIFF_BYTES` | 1 024 | `scrapelab/core/sources/http_page_source.py` | Start of a page searched for a `<meta charset>` declaration. |
| `SHOWN_URL_CHARS` | 120 | `scrapelab/core/policy/url_policy.py` | Length of an address quoted in an error message. |
| `MAX_ROBOTS_BYTES` | 512 000 | `scrapelab/core/policy/robots_gate.py` | The 500 KiB of robots.txt that RFC 9309 asks a reader to accept; the rest is ignored. |
| `MAX_ROBOTS_LINES` | 100 000 | `scrapelab/core/policy/robots_rule_finder.py` | Lines searched for the rule to show; bounds the search. |
| `READ_CHUNK_BYTES` | 65 536 | `scrapelab/core/policy/robots_gate.py`, `scrapelab/core/sources/http_page_source.py`, `scrapelab/core/downloads/file_fetcher.py` | Size of one read while counting a response against its limit. |
| `MAX_RECIPE_FILE_BYTES` | 1 000 000 | `scrapelab/core/storage/recipe_store.py` | Largest recipe file read or written; a saved job is a few kilobytes. |
| `MAX_FOLDER_ENTRIES` | 2 000 | `scrapelab/core/storage/recipe_store.py` | Entries scanned in the recipe folder; more is refused instead of listed without end. |
| `MAX_HISTORY_FILE_BYTES` | 8 000 000 | `scrapelab/core/storage/history_store.py` | Largest history file read or written; 500 runs with long addresses fit. |

## How to run

The project is its own repository with its own `uv` environment. Create the environment once with `uv sync`, then run every command from the project folder.

```sh
uv sync
uv run python main.py
uv run python main.py --headless https://books.toscrape.com/
uv run python main.py --headless https://books.toscrape.com/ --max-pages 3 --next "li.next a"
uv run python main.py --work-dir ~/scrapelab-demo
uv run pytest
uv run python .claude/skills/coding-standards/scripts/check_style.py .
uv run python .claude/skills/coding-standards/scripts/build_diagram.py . --title "Web Scraper Class Diagram"
```

`main.py` opens the window; with `--headless URL` it scrapes in the terminal instead, where `--max-pages N` and `--next SELECTOR_OR_PATTERN` let it follow several pages. Tests marked `browser` start a real headless Chrome; `uv run pytest -m "not browser"` leaves them out. The last command redraws `docs/diagrams/` and rewrites the generated blocks of this document.

Everything the application writes goes into one work folder (`WorkFolder`): `recipes/`, `history.json`, `exports/` and `downloads/`. It is `~/scrapelab` unless `--work-dir PATH` names another folder or, without that option, the environment variable `SCRAPELAB_WORK` does. The header's Work folder button opens it in the file manager.

## Docker

The `docker/` folder holds no application code. It builds a small image, `webscraper-sqlite`, that shows the newest SQLite export in the work folder's `exports` folder in the browser, read-only, at <http://127.0.0.1:8765/>. Docker Desktop must be running. From inside the `docker` folder:

```sh
docker compose up -d --build --wait
docker compose down
```

The first command builds and starts it, the second stops it. It reads `~/scrapelab` unless `SCRAPELAB_WORK` names another work folder. [`docker/README.md`](../docker/README.md) says how to open a particular export and what the viewer does not do.

## How to build the Windows application

The two files in `packaging/` hold no application code. They turn the project into something that runs without Python installed.

```sh
uv run pyinstaller packaging/web_scraper.spec --noconfirm
"%LOCALAPPDATA%\Programs\Inno Setup 6\ISCC.exe" packaging\web_scraper.iss
```

| File | Purpose |
| --- | --- |
| `packaging/web_scraper.spec` | Tells PyInstaller to build `dist/WebScraper/`: `WebScraper.exe`, started without a console window, with its libraries beside it. The folder is the portable version. Files for other systems, Qt's interface translations and the software OpenGL fallback are left out. |
| `packaging/web_scraper.iss` | Tells Inno Setup 6 to wrap that folder into `dist/WebScraper-Setup.exe`, which installs for the current user without administrator rights and adds a Start menu entry and an uninstaller. |
| `packaging/web_scraper.ico` | The application icon: the header's symbol on the light theme's accent colour. |

`build/` and `dist/` are not kept in the repository. Google Chrome is not bundled; it is needed only for JavaScript pages and the live preview. The built application keeps its data in the same place as the source version, the work folder (`scrapelab` in the user's home folder unless `SCRAPELAB_WORK` names another), and uninstalling leaves that folder alone.

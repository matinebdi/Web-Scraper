from typing import Final

USER_AGENT: Final[str] = "scrapelab-educational/1.0"

MAX_PAGES: Final[int] = 50
DEFAULT_DELAY_SECONDS: Final[float] = 2.0
MIN_DELAY_SECONDS: Final[float] = 1.0
MAX_DELAY_SECONDS: Final[float] = 60.0

REQUEST_TIMEOUT_SECONDS: Final[float] = 15.0
PAGE_LOAD_TIMEOUT_SECONDS: Final[float] = 30.0
# Ordinary browser commands take well under a second; a hung one must not hold the run longer.
DRIVER_COMMAND_TIMEOUT_SECONDS: Final[float] = 15.0
MAX_REDIRECTS: Final[int] = 5
MAX_RESPONSE_BYTES: Final[int] = 5_000_000
MAX_URL_LENGTH: Final[int] = 2_000

MAX_FIELDS: Final[int] = 20
MAX_ROWS_PER_DATASET: Final[int] = 50_000
MAX_COLUMNS_PER_DATASET: Final[int] = 500
MAX_DATASETS: Final[int] = 40
# Tables on one page, nested ones included; a page with more is layout or a trap, not data.
MAX_TABLES_PER_PAGE: Final[int] = 200
# Cells read from one page's tables; bounds the time one page's tables take to read.
MAX_TABLE_CELLS_PER_PAGE: Final[int] = 1_000_000
# Tables read inside other tables; deeper ones are page layout, and nesting is a cheap trap.
MAX_TABLE_DEPTH: Final[int] = 10
# Records read inside other records; each level reads the inner part of the page again.
MAX_ITEM_DEPTH: Final[int] = 10
# Nodes the fields of records nested in other records may search on one page, each nested
# record counted once per field: about eight passes over the largest page.
MAX_NESTED_ITEM_NODES: Final[int] = 10_000_000
# Characters read for one page's records: every field of every record reading the whole page.
MAX_RECORD_TEXT_CHARS: Final[int] = MAX_FIELDS * MAX_RESPONSE_BYTES
# Headings listed inside other headings; nested headings are broken markup or a trap.
MAX_HEADING_DEPTH: Final[int] = 6
# Links listed inside other links; nested links are broken markup or a trap.
MAX_LINK_DEPTH: Final[int] = 6
MAX_JSON_LD_NODES: Final[int] = 5_000
# JSON-LD blocks read on one page; a page describes itself in a handful.
MAX_JSON_LD_BLOCKS: Final[int] = 1_000
MAX_LOG_LINES: Final[int] = 2_000

PREVIEW_WINDOW_WIDTH: Final[int] = 1_280
PREVIEW_WINDOW_HEIGHT: Final[int] = 800
PREVIEW_FRAME_INTERVAL_SECONDS: Final[float] = 0.3
MAX_LOADING_FRAMES: Final[int] = 100
MAX_SCROLL_STEPS: Final[int] = 6
SCROLL_PAUSE_SECONDS: Final[float] = 0.4
MAX_HIGHLIGHTED_ELEMENTS: Final[int] = 500
MAX_SCREENSHOT_BYTES: Final[int] = 4_000_000
MAX_HTML_PREVIEW_CHARS: Final[int] = 200_000
MAX_PREVIEW_PAGES: Final[int] = 12

MAX_RECIPES: Final[int] = 200
MAX_HISTORY_RECORDS: Final[int] = 500

MAX_DOWNLOAD_FILES: Final[int] = 200
MAX_FILE_BYTES: Final[int] = 20_000_000
MAX_DOWNLOAD_BYTES: Final[int] = 500_000_000
FILE_DELAY_SECONDS: Final[float] = 0.5
FILE_TIMEOUT_SECONDS: Final[float] = 60.0
FILE_NAME_MAX_CHARS: Final[int] = 80

RUNNER_STOP_TIMEOUT_SECONDS: Final[float] = 45.0

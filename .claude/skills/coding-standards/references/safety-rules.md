# NASA Power of Ten, in Python, at the declarative level

The original ten rules were written by Gerard Holzmann at NASA's Jet Propulsion Laboratory for C code that cannot be patched once it has left the ground. Their aim is code that can be checked by reading it and by tools. This file translates each rule to Python and shows the declaration that carries it.

"Declarative level" is the thread through all ten: a safety property should be stated once, in a declaration, at the place a reader looks first. A page limit that is a `Final` constant at the top of a file can be reviewed, documented in `docs/structure.md` and checked. A page limit that is "the site only has ten pages" is a hope.

## Contents

- [Rule 1: Simple control flow](#rule-1-simple-control-flow)
- [Rule 2: Every loop has a fixed upper bound](#rule-2-every-loop-has-a-fixed-upper-bound)
- [Rule 3: No allocation surprises after start-up](#rule-3-no-allocation-surprises-after-start-up)
- [Rule 4: Functions fit on one page](#rule-4-functions-fit-on-one-page)
- [Rule 5: Check what must be true](#rule-5-check-what-must-be-true)
- [Rule 6: Smallest possible scope](#rule-6-smallest-possible-scope)
- [Rule 7: Check every result](#rule-7-check-every-result)
- [Rule 8: No code that rewrites code](#rule-8-no-code-that-rewrites-code)
- [Rule 9: Limit indirection](#rule-9-limit-indirection)
- [Rule 10: Zero warnings](#rule-10-zero-warnings)
- [Security declarations](#security-declarations)
- [Checker codes](#checker-codes)

## Rule 1: Simple control flow

**Why.** Recursion has no visible bound on depth, and deeply nested branches hide which conditions hold on a given line. Flat code can be followed with a finger.

**In Python.** No recursion, direct or through another method. At most three control blocks (`if`, `for`, `while`, `try`, `match`) nested inside each other in one function; `elif` does not add a level. Exceptions report errors and are not used to steer normal flow.

```python
# before: depth is whatever the site decides
def crawl(self, url: str) -> None:
    for link in self._links(url):
        self.crawl(link)

# after: an explicit queue and a declared budget
def crawl(self, start_url: str) -> None:
    pending: deque[str] = deque([start_url])
    for _ in range(MAX_PAGES):
        if not pending:
            return
        pending.extend(self._links(pending.popleft()))
    raise PageLimitError(f"crawl exceeded {MAX_PAGES} pages")
```

When nesting grows past three levels, move the inner block into a private method with a name that says what it does.

## Rule 2: Every loop has a fixed upper bound

**Why.** A scraper that follows "next" links forever is the Python version of a runaway loop. A reader must be able to say how many times a loop can run, at most, without knowing anything about the website.

**In Python.** Iterate over a finite collection or over `range(DECLARED_LIMIT)`. No `while True`. Retries, pages, redirects, items and seconds each get a `Final` constant. Decide what reaching the bound means and write it down: usually an exception, sometimes a logged stop. Never silence.

```python
MAX_RETRIES: Final[int] = 3
REQUEST_TIMEOUT_SECONDS: Final[float] = 10.0

for attempt in range(1, MAX_RETRIES + 1):
    try:
        return self._session.get(url, timeout=REQUEST_TIMEOUT_SECONDS)
    except requests.ConnectionError as error:
        LOGGER.warning("attempt %d of %d failed: %s", attempt, MAX_RETRIES, error)
raise FetchError(f"{url} failed {MAX_RETRIES} times")
```

Time is a loop too: every network call, browser wait and subprocess gets an explicit timeout. In Selenium, use `WebDriverWait(driver, WAIT_TIMEOUT_SECONDS)` and `set_page_load_timeout`, never an unbounded poll or a bare `time.sleep` in a loop.

## Rule 3: No allocation surprises after start-up

**Why.** The original rule bans `malloc` after initialisation so memory use is predictable. Python allocates constantly, so the translation is about shape: an object's attributes, and the size of what it collects, are fixed and visible up front.

**In Python.**

- Assign every attribute in `__init__`. Never create one later in another method, and never from outside the object.
- Use `@dataclass(frozen=True, slots=True)` for data. `slots` makes adding an undeclared attribute an error; `frozen` makes changing one an error.
- Mark attributes that are set once with `Final`.
- A collection that grows with the input gets a declared maximum, checked where it grows.
- Prefer tuples and frozensets for anything handed to another object.

```python
MAX_ITEMS: Final[int] = 10_000

if len(self._items) >= MAX_ITEMS:
    raise ItemLimitError(f"more than {MAX_ITEMS} items collected")
self._items.append(item)
```

## Rule 4: Functions fit on one page

**Why.** A function that fits on a page can be understood as one unit and tested as one unit.

**In Python.** No function or method longer than 60 lines, counted from `def` to its last line, not counting the docstring. In practice most methods here should be far shorter. A method that needs section comments ("# parse header", "# parse rows") is several methods.

## Rule 5: Check what must be true

**Why.** The original asks for at least two assertions per function, so that a wrong assumption fails loudly at the place it is made instead of corrupting data three steps later.

**In Python.** There are two tools and they are not interchangeable:

- `if ...: raise ...` for anything that crosses a boundary: constructor arguments, public method parameters, values parsed from HTML, values read from files or the environment. These checks must survive in production.
- `assert` for internal invariants that can only break through a programming mistake. `python -O` strips `assert`, so it must never guard against bad input.

Put a dataclass's invariants in `__post_init__` so no invalid instance can exist. Aim for about two checks in each non-trivial method, but never pad: a check that cannot fail is noise, and noise hides the checks that matter.

```python
def __post_init__(self) -> None:
    """Reject prices that cannot be real."""
    if self.price < 0:
        raise ValueError(f"price must not be negative, got {self.price}")
    if self.currency not in SUPPORTED_CURRENCIES:
        raise ValueError(f"unsupported currency: {self.currency!r}")
```

## Rule 6: Smallest possible scope

**Why.** The fewer places that can touch a value, the fewer places a wrong value can come from.

**In Python.**

- Module level holds imports, classes, `main()`, and constants declared as `UPPER_CASE: Final[...]`. Nothing mutable.
- No `global`, no `nonlocal`, no nested functions. State belongs to an instance.
- Attributes are private (`_name`) unless a caller needs them.
- Create a variable next to its first use, not at the top of the method.

```python
# before
results = []
def scrape(url):
    global results
    results.append(parse(get(url)))

# after: the list belongs to one run of one object
class QuoteScraper:
    def run(self, start_url: str) -> int:
        quotes: list[Quote] = []
        ...
```

A logger is the one object commonly kept at module level; declare it like any other constant: `LOGGER: Final[logging.Logger] = logging.getLogger(__name__)`.

## Rule 7: Check every result

**Why.** Most scraper bugs are an unchecked result: a selector that found nothing, a response that was an error page, an exception that was swallowed.

**In Python.**

- Never ignore a return value. If a value really is not needed, that is a sign the call has a side effect that deserves its own method name.
- `soup.select_one()`, `soup.find()`, `dict.get()` and `re.match()` return `None` when nothing matches. Test for it and raise a project error that names what was missing.
- Call `response.raise_for_status()` or check `response.ok`.
- No bare `except:`. No `except SomeError: pass`. Catch the specific exception and either handle it or re-raise it as a project error with `raise ... from error` so the cause is kept.
- Validate parameters at the top of every public method (this is the caller's half of the same rule).

```python
price_tag = block.select_one("p.price_color")
if price_tag is None:
    raise ParseError("product block has no price")
```

## Rule 8: No code that rewrites code

**Why.** The original restricts the C preprocessor because it lets the text a reader sees differ from the code that runs. Python's equivalents are its dynamic features.

**In Python.** Do not use `eval`, `exec`, `compile`, `__import__`, `setattr`, `delattr`, `globals()`, `locals()` or `vars()`. No star imports. No monkey-patching, no metaclasses, no custom decorators that change what a method does. Imports go at the top of the file, unconditionally (an `if TYPE_CHECKING:` block is fine). Reading an attribute by name with `getattr(obj, name)` is the same problem in a milder form: prefer an explicit `match` or a dictionary declared as a constant.

```python
# before
handler = getattr(self, f"_parse_{kind}")

# after
PARSERS: Final[Mapping[PageKind, type[PageParser]]] = MappingProxyType({
    PageKind.LISTING: ListingParser,
    PageKind.DETAIL: DetailParser,
})
```

## Rule 9: Limit indirection

**Why.** The original limits pointers to one level of dereference and bans function pointers, because each hop makes it harder to know what is actually being called.

**In Python.**

- One dot into a collaborator: `self._parser.parse(html)`. Reaching through it (`self._scraper.parser.soup.find(...)`) ties this class to the insides of two others. Ask the collaborator for what you need instead.
- Behaviour that varies is a subclass of a declared abstract base class, passed in through `__init__` and typed as the base. Do not pass bare functions or lambdas around as configuration, and do not store them in attributes; a `key=` lambda in a `sorted()` call is fine.
- Keep inheritance shallow: a base class and its concrete subclasses. Prefer giving a class a collaborator over giving it a parent.

## Rule 10: Zero warnings

**Why.** Warnings that are tolerated stop being read, and then the one that matters is missed.

**In Python.**

- Annotate every parameter and every return value, including `-> None`.
- Run `scripts/check_style.py` on everything you touched and fix every finding.
- If `ruff` and `mypy` are set up, they pass clean as well (`references/tooling.md`).
- A `# noqa` or `# type: ignore` needs the specific code and a reason on the same line. Prefer fixing the code.

## Security declarations

Declared allow-lists and switches that stay on:

```python
ALLOWED_HOSTS: Final[frozenset[str]] = frozenset({"books.toscrape.com"})
USER_AGENT: Final[str] = "project-final-scraper/1.0"
REQUEST_DELAY_SECONDS: Final[float] = 1.0
OUTPUT_DIRECTORY: Final[Path] = Path("output")
```

- Check the host of every URL against `ALLOWED_HOSTS` before requesting it. Links scraped from a page are outside input.
- When the user supplies the address there is no fixed list to declare. Declare the policy instead, as one class (`UrlPolicy` in the desktop application): `ALLOWED_SCHEMES` is http and https, an address with credentials is refused, `MAX_URL_LENGTH` bounds its length, and the only host a run may contact is the host of its start address. Every link taken from a page and every redirect hop goes through the same check, so a public page can never lead the program to another site or to a local address.
- Read secrets from environment variables in `main()` and pass them in. Fail with a clear error if one is missing. Never log them.
- Leave certificate checking on (`verify=False` is not allowed). Do not run shell commands with `shell=True`. Do not `pickle.load` anything that came from outside.
- Resolve an output path and confirm it is inside the declared output folder before writing to it.
- Respect `robots.txt` and keep a declared delay between requests.

## Checker codes

| Code | Meaning |
| --- | --- |
| `DOC001` | File starts with a module docstring |
| `DOC002` | File starts with a comment banner |
| `DOC003` | Class without a docstring |
| `DOC004` | Function or method without a docstring |
| `DOC005` | Summary is not one line ending in a period, or no blank line after it |
| `DOC006` | `Args:` section missing a parameter |
| `DOC007` | `Returns:` or `Yields:` section missing |
| `DOC008` | `Raises:` section missing |
| `DOC009` | `Attributes:` section missing a public attribute |
| `OOP001` | Module-level function other than `main()` |
| `OOP002` | Function nested inside another function |
| `OOP003` | Executable code at module level |
| `OOP004` | Module-level name that is not an `UPPER_CASE` `Final` constant |
| `TYP001` | Parameter without a type annotation |
| `TYP002` | Return type not declared |
| `SAFE001` | Recursion (rule 1) |
| `SAFE002` | Unbounded loop such as `while True` (rule 2) |
| `SAFE003` | Function longer than 60 lines (rule 4) |
| `SAFE004` | More than 3 nested control blocks (rule 1) |
| `SAFE005` | `global` or `nonlocal` (rule 6) |
| `SAFE006` | `eval`, `exec`, `setattr` and similar (rule 8) |
| `SAFE007` | Star import (rule 8) |
| `SAFE008` | Import that is not at the top of the file (rule 8) |
| `SAFE009` | Bare `except`, or an exception that is swallowed (rule 7) |
| `SAFE010` | Mutable default argument (rule 6) |
| `SAFE011` | HTTP call without `timeout=` (rule 2) |
| `SAFE012` | `verify=False` or `shell=True` (security) |
| `PARSE` | The file could not be read or is not valid Python |

The checker reads syntax only. Rules 3, 5, 7 and 9 are only partly visible to it, so they depend on you reading your own code.

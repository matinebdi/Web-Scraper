---
name: coding-standards
description: How Python code is designed, documented and written in project-final. Design comes first - docs/structure.md updated and class diagrams drawn into the local docs/diagrams folder before any code is written - then object-oriented code with no docstring at the top of files, Google-style docstrings on everything, and NASA Power of Ten safety expressed through declarations (types, Final limits, frozen dataclasses, bounded loops, timeouts). Use this skill whenever you plan, create, edit, refactor, fix or review any Python code in project-final - a new scraper, a new class, one extra method, a bug fix, or a question like "how should I structure this" - even when the user does not mention style, documentation or diagrams.
---

# Coding standards for project-final

Four commitments shape every piece of Python in this project:

1. **Design is documented before it is built.** The structure document is updated and the class diagrams are redrawn in `docs/diagrams/`, then the code follows.
2. **Object-oriented.** Behaviour lives in classes with one job each.
3. **Everything is documented**, in Google style, except that files never open with a docstring.
4. **NASA-style safety, stated in declarations.** Limits, types and invariants are written where a reader and a tool can see them, not implied by how the code happens to run.

The reason behind all four is the same: someone opening this project cold should be able to see what exists, why, and what can go wrong, without running anything.

## Order of work

Follow this order for every implementation, however small. Skipping ahead to the code is the one thing this skill exists to prevent.

1. **Read the current state.** Open `docs/structure.md` (if it exists) and the code around the change.
2. **Design from the base classes down.** Decide the abstract bases first, then the concrete classes, then who builds them in `main()`.
3. **Update `docs/structure.md`** so it describes the design you are about to build.
4. **Redraw the diagrams** in `docs/diagrams/` from that document (see below) and tell the user where they are.
5. **Implement** to the rules in this file.
6. **Verify** with the bundled checker until it reports 0 violations.
7. **Reconcile.** If the code ended up different from the design, update the structure document and redraw the diagrams so all three agree, and say what changed. Redraw in any case, so classes that now exist lose their dashed border.

Steps 3 and 4 do not wait for approval unless the user asked to review the design first: share the link, then carry on.

A change that leaves the structure untouched (a fix inside one method body) still starts at step 1. Confirm the documents still describe the code, correct any sentence the fix makes untrue, and redraw the diagrams only if a box, a signature or a relationship changes.

## Design documentation

Read `references/design-docs.md` before the first design step of a session. In short:

**The structure document.** `docs/structure.md`, written in Markdown from `assets/structure-template.md`. It holds the folder tree, one entry per file and per class (kind, base, responsibility, collaborators, public methods with signatures, public attributes), the data flow from `main()` to the output, and a table of every declared limit. Because files have no docstring of their own, this document is where the purpose of each file is explained. Write it first: the diagrams are drawn from it.

**The diagrams.** Local files in `docs/diagrams/`, never artifacts: the user wants diagrams kept in the project's folders. `scripts/build_diagram.py` draws them from the "Classes" section of the structure document: one figure per package, starting at the base classes (abstract classes, the base exception) with their subclasses beside them, down to the classes `main()` builds, so the whole Python code is on the page. Each box shows the class name, its kind, its public methods with signatures, its public attributes and what it works with. Whatever this implementation adds or changes is marked in one accent colour, and a class keeps a dashed border until it exists in the code. The script writes `index.html` (the whole design on one page, for a browser) and one `.svg` per figure, and embeds the figures in the structure document.

The design step is never skipped, however small the change.

## Object-oriented structure

- **A module holds imports, `Final` constants, classes, and at most `main()`.** No other module-level functions, no loose statements. Loose functions and import-time side effects are exactly the things a class diagram cannot show.
- **One class per file**, file named after the class in snake_case (`HttpPageSource` in `http_page_source.py`). Small families that are always read together may share a file: the exception hierarchy in `errors.py`, the data classes in `models.py`.
- **One responsibility per class.** Fetching, parsing, storing and orchestrating are four classes, not one. If a class description needs "and", split it.
- **Base classes define the seams.** Where an implementation could vary (where pages come from, where results go), declare an abstract base class with `ABC` and `@abstractmethod`, and let concrete classes inherit from it. Collaborators are typed as the base class.
- **Dependencies arrive through `__init__`.** A class never builds its own collaborators or reaches for module state. `main()` is the single place where objects are created and wired together, which is also what makes the classes testable.
- **Data is a frozen dataclass**: `@dataclass(frozen=True, slots=True)` with invariants checked in `__post_init__`. Closed sets of values are an `Enum`.
- **Internal state is private** (`self._session`), exposed through a `@property` only when callers need it. Assign every attribute in `__init__` and mark the ones that never change with `Final`.
- **Errors are classes too.** One base exception for the project, with a subclass per failure a caller could react to.
- **Tests follow the same shape**: `Test...` classes with `test_...` methods, not loose functions.

Qt code (the `ui` package of the desktop application) keeps to all of this, with these agreements, confirmed against the checker, `ruff` and `mypy --strict`:

- **Qt's method names stay as Qt spells them.** An override such as `rowCount` or `closeEvent` keeps its camelCase name, gets a full docstring, and carries `# noqa: N802 - Qt virtual override`.
- **Signals are class attributes documented under `Attributes:`**, with what each one carries. Do not name a signal `started` or `finished` on a `QThread`; Qt already has those.
- **Connect signals to bound methods**, never to a lambda, and pass `Qt.ConnectionType.QueuedConnection` when the signal comes from a worker thread.
- **A Qt class never inherits a core base class.** A small adapter does (for example an observer that emits signals), so the core never imports Qt.
- **Default arguments are declared constants** (`ROOT_INDEX: Final[QModelIndex] = QModelIndex()`), never a call in the signature.

For layout, follow what the project already has. For a new project:

```text
project-final/
├── docs/structure.md
├── main.py            composition root: builds the objects and calls run()
├── <package>/         one class per file
└── tests/
```

Notebooks are for exploring. Anything worth keeping moves into a class in a `.py` file and the notebook imports it.

## Files start with code

The first line of every `.py` file is an import (or the first constant). No module docstring, and no comment banner standing in for one. What a file is for is recorded in `docs/structure.md`, where it can be read next to its neighbours and kept in step with the diagram.

## Google-style docstrings on everything

Every class and every function or method has a docstring, including private methods, dunder methods and tests. `references/docstrings.md` has a template for each case. The essentials:

- The first line is a one-sentence summary ending in a period. If more follows, leave a blank line after it.
- Public methods, and `__init__`, use the sections that apply, in this order: `Args:`, `Returns:` (or `Yields:` for generators), `Raises:`. Every parameter is listed. Every exception the method raises itself is listed.
- Classes list every public attribute under `Attributes:`. Constructor parameters are documented in the `__init__` docstring, not in the class docstring.
- A `@property` is described as the value it is ("Longest time one request may take."), with no `Returns:` section.
- Private methods need at least the summary line; add sections when the behaviour is not obvious from the signature.
- Types live in the annotations, not in the docstring. Write `url: Absolute URL of the page.`, not `url (str): ...`. Stating a type twice means one copy eventually lies.
- Describe what the caller needs to know: meaning, units, valid range, what `None` means. Do not narrate the implementation.

Comments inside a method are for the reason behind a non-obvious line. The docstring carries everything else.

## NASA-style safety, declared

These are the ten rules NASA's Jet Propulsion Laboratory uses for safety-critical code, translated to Python. "At the declarative level" means each safety property is stated in a declaration: a type annotation, a `Final` constant, a frozen dataclass, an explicit `timeout=`. A declared limit can be read, reviewed and checked by a tool. A limit that only exists as behaviour cannot. `references/safety-rules.md` gives the reasoning and a before/after for each rule.

| # | Rule | In this project |
| --- | --- | --- |
| 1 | Simple control flow | No recursion. At most 3 nested control blocks in a function. Exceptions signal errors, never normal flow. |
| 2 | Every loop has a fixed upper bound | Loop with `for _ in range(MAX_PAGES)` where `MAX_PAGES: Final[int]` is a declared constant. No `while True`. Reaching the bound is an explicit error or a logged stop, never silent. Every network call passes a declared `timeout=`. |
| 3 | No allocation surprises after start-up | All attributes are assigned in `__init__`; data classes use `slots=True`; attributes are never added later. Collections that grow have a declared maximum. |
| 4 | Functions fit on one page | No function longer than 60 lines, not counting its docstring. |
| 5 | Check what must be true | Validate everything that crosses a boundary with `if ...: raise`: constructor arguments, public method parameters, values parsed from HTML or files. Keep `assert` for internal invariants only, because `python -O` removes it. Aim for about two checks per non-trivial method, and only checks that can actually fail. |
| 6 | Smallest possible scope | Module level holds only `UPPER_CASE: Final[...]` constants. No `global`, no `nonlocal`, no mutable module state, no nested functions. Variables are created next to their first use. |
| 7 | Check every result | Never ignore a return value. `select_one()` and `find()` can return `None`, so test for it before using the result. Call `raise_for_status()`. No bare `except`, no `except ...: pass`. Catch the specific exception and re-raise it as a project error with `from error`. |
| 8 | No code that rewrites code | No `eval`, `exec`, `setattr`, `globals()`, star imports, monkey-patching or metaclasses. Imports sit at the top of the file. Decorators are limited to the standard ones (`dataclass`, `property`, `abstractmethod`, `staticmethod`, `classmethod`). |
| 9 | Limit indirection | Talk to direct collaborators only: `self._parser.parse(html)`, not `self._scraper.parser.soup.find(...)`. Vary behaviour with a subclass of a declared base class instead of passing bare callables around. |
| 10 | Zero warnings | Every parameter and return value is annotated. The bundled checker reports 0 violations before work is called done. No `# noqa` or `# type: ignore` without a reason on the same line. |

### Security declarations

The same idea applied to security: declare what is allowed, at the top of the file.

- Hosts the code may contact are declared and checked before each request. A scraper written for known sites uses an allow-list constant (`ALLOWED_HOSTS: Final[frozenset[str]]`). Where the user supplies the address, as in the desktop application, a fixed list cannot exist, so a policy class takes its place (`UrlPolicy`): http and https only, no credentials in the address, and only the host of the start address, checked again on every link and every redirect hop.
- Secrets come from environment variables, read in `main()` and passed in. Never a literal in the code.
- Protections stay on: no `verify=False`, no `shell=True`, no `pickle` on data from outside.
- File paths that come from outside are checked against a declared base folder before use.
- Crawl politeness is declared as constants as well: user agent, delay between requests, and the `robots.txt` check.

## What it looks like

An excerpt from `references/example_scraper.py`, a complete, runnable scraper that passes every check. Read the full file when you need the pattern for a base class, a parser, a sink or `main()`. It keeps all classes in one file only so it can be read in one go.

```python
from abc import ABC, abstractmethod
from typing import Final
from urllib.parse import urlsplit

import requests

ALLOWED_HOSTS: Final[frozenset[str]] = frozenset({"quotes.toscrape.com"})
MAX_PAGES: Final[int] = 50
REQUEST_TIMEOUT_SECONDS: Final[float] = 10.0


class PageSource(ABC):
    """Base class for anything that can turn a URL into HTML."""

    @abstractmethod
    def fetch(self, url: str) -> str:
        """Download one page.

        Args:
            url: Absolute URL of the page.

        Returns:
            The decoded HTML of the page.

        Raises:
            FetchError: If the page cannot be downloaded.
        """


class HttpPageSource(PageSource):
    """Downloads pages over HTTP from the allow-listed hosts.

    Attributes:
        timeout_seconds: Longest time one request may take.
    """

    def __init__(
        self, session: requests.Session, timeout_seconds: float = REQUEST_TIMEOUT_SECONDS
    ) -> None:
        """Create a page source.

        Args:
            session: HTTP session reused for every request.
            timeout_seconds: Longest time one request may take.

        Raises:
            ValueError: If ``timeout_seconds`` is not positive.
        """
        if timeout_seconds <= 0:
            raise ValueError(f"timeout_seconds must be positive, got {timeout_seconds}")
        self._session: Final[requests.Session] = session
        self.timeout_seconds: Final[float] = timeout_seconds

    def fetch(self, url: str) -> str:
        """Download one page.

        Args:
            url: Absolute URL on an allow-listed host.

        Returns:
            The decoded HTML of the page.

        Raises:
            ValueError: If the URL points outside the allow-listed hosts.
            FetchError: If the request fails or the server answers with an error status.
        """
        host = urlsplit(url).hostname
        if host not in ALLOWED_HOSTS:
            raise ValueError(f"host is not allow-listed: {host!r}")
        try:
            response = self._session.get(url, timeout=self.timeout_seconds)
            response.raise_for_status()
        except requests.RequestException as error:
            raise FetchError(f"could not download {url}") from error
        return response.text
```

And the bounded loop, where running out of budget is an error instead of an endless crawl:

```python
        for _ in range(self._max_pages):
            page = self._parser.parse(self._source.fetch(url), url)
            quotes.extend(page.quotes)
            if page.next_url is None:
                self._sink.write(tuple(quotes))
                return len(quotes)
            url = page.next_url
        raise PageLimitError(f"listing continues past {self._max_pages} pages")
```

## Verify before calling it done

Run the bundled checker on everything you touched. It needs only the standard library. From the project folder (`project-final` is its own repository with its own `uv` environment in `.venv`):

```sh
uv run python .claude/skills/coding-standards/scripts/check_style.py .
```

It prints one line per problem, `file:line: RULE message`, and exits with 0 only when there are none. Fix the code, not the checker, and rerun until the summary reads `0 violations`. The rule families are `DOC` (documentation), `OOP` (structure), `TYP` (annotations) and `SAFE` (the NASA rules); `references/safety-rules.md` lists every code.

The checker reads syntax, so it cannot judge whether a class has one responsibility, whether a docstring is true, or whether a check is meaningful. Read your own diff for those.

If `ruff` and `mypy` are installed in the project, run them as well; `references/tooling.md` has a configuration that agrees with these rules. Adding them changes `pyproject.toml`, so ask first.

When you report back, include where the diagrams are, the files changed, the checker result, and anything in the design that moved during implementation.

## Reference files

- `references/design-docs.md` - how to maintain `docs/structure.md` and draw the diagrams in `docs/diagrams/`.
- `assets/structure-template.md` - starting point for `docs/structure.md`.
- `references/docstrings.md` - Google-style templates for classes, methods, properties, generators, dataclasses, enums, exceptions and tests.
- `references/safety-rules.md` - each NASA rule with its reasoning, a before/after, and the checker codes.
- `references/example_scraper.py` - complete worked example.
- `references/tooling.md` - optional `ruff` and `mypy` configuration.
- `scripts/check_style.py` - the checker.
- `scripts/build_diagram.py` - draws `docs/diagrams/` from `docs/structure.md` and rewrites that document's generated blocks.

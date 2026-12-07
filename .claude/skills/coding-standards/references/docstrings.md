# Google-style docstring templates

Every class, method and function has a docstring. Files do not. Types are declared in the signature and never repeated in the docstring.

## Contents

- [Shape](#shape)
- [Class](#class)
- [`__init__`](#__init__)
- [Public method](#public-method)
- [Abstract method](#abstract-method)
- [Property](#property)
- [Generator](#generator)
- [Private method](#private-method)
- [Dataclass](#dataclass)
- [Enum](#enum)
- [Exception](#exception)
- [Dunder methods](#dunder-methods)
- [`main()`](#main)
- [Tests](#tests)
- [Wording](#wording)

## Shape

```python
"""One-sentence summary ending in a period.

Optional longer explanation: what a caller must know that the summary
and the signature do not already say.

Args:
    name: What it means, its unit, its valid range.

Returns:
    What comes back, and what a special value such as None means.

Raises:
    ErrorType: The condition that causes it.
"""
```

- Summary on the first line, right after the opening quotes. Blank line before anything else.
- Sections appear in this order and only when they apply: `Args:`, `Returns:` or `Yields:`, `Raises:`. Classes use `Attributes:`.
- Entries are indented four spaces under the section name. Continuation lines of an entry are indented four more.
- A one-line docstring keeps its quotes on the same line: `"""Reject empty records."""`

## Class

Describe what the class is responsible for. List every public attribute. Constructor parameters go in `__init__`.

```python
class HttpPageSource(PageSource):
    """Downloads pages over HTTP from the allow-listed hosts.

    One instance reuses a single session, so cookies and connections are
    shared between requests.

    Attributes:
        timeout_seconds: Longest time one request may take.
    """
```

A class with no public attributes has no `Attributes:` section.

## `__init__`

```python
    def __init__(self, session: requests.Session, timeout_seconds: float) -> None:
        """Create a page source.

        Args:
            session: HTTP session reused for every request.
            timeout_seconds: Longest time one request may take.

        Raises:
            ValueError: If ``timeout_seconds`` is not positive.
        """
```

## Public method

List every parameter except `self` and `cls`, and every exception the method raises itself.

```python
    def parse(self, html: str, page_url: str) -> QuotePage:
        """Extract every quote and the link to the next page.

        Args:
            html: HTML of one listing page.
            page_url: URL the HTML came from, used to resolve relative links.

        Returns:
            The quotes on the page and where the listing continues.

        Raises:
            ParseError: If a quote block lacks its text or its author.
        """
```

A method that returns `None` has no `Returns:` section. Variable arguments are listed with their asterisks: `*paths:` and `**options:`.

## Abstract method

The docstring is the contract every subclass must honour, so it is complete even though the body is empty. The docstring is the whole body: no `pass`, no `...`.

```python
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
```

## Property

Describe the value, as if documenting an attribute. No `Returns:` section.

```python
    @property
    def page_count(self) -> int:
        """Number of listing pages downloaded so far."""
        return self._page_count
```

## Generator

Use `Yields:` in place of `Returns:`.

```python
    def iter_rows(self, table: Tag) -> Iterator[tuple[str, ...]]:
        """Walk the body rows of an HTML table.

        Args:
            table: The ``<table>`` element to read.

        Yields:
            The text of each cell in one row, left to right.
        """
```

## Private method

A summary line is the minimum. Add sections when the signature does not tell the whole story.

```python
    def _parse_quote(self, block: Tag) -> Quote:
        """Build one quote from its HTML block."""
```

## Dataclass

Every field is an entry under `Attributes:`. `__post_init__` says what it guards against.

```python
@dataclass(frozen=True, slots=True)
class Quote:
    """One quotation scraped from the site.

    Attributes:
        text: The quotation as shown on the page.
        author: Name of the person the quotation is attributed to.
    """

    text: str
    author: str

    def __post_init__(self) -> None:
        """Reject records that would corrupt the exported data."""
        if not self.text.strip():
            raise ValueError("text must not be empty")
```

## Enum

Describe the set, then each member under `Attributes:`.

```python
class Availability(Enum):
    """Whether a product can be ordered.

    Attributes:
        IN_STOCK: Ships immediately.
        OUT_OF_STOCK: Listed but cannot be ordered.
    """

    IN_STOCK = "in stock"
    OUT_OF_STOCK = "out of stock"
```

## Exception

Say when it is raised.

```python
class FetchError(ScraperError):
    """Raised when a page cannot be downloaded."""
```

## Dunder methods

They are documented like any other method. One line is usually enough.

```python
    def __len__(self) -> int:
        """Number of quotes collected so far."""
        return len(self._quotes)
```

## `main()`

```python
def main() -> int:
    """Build the scraper from its parts and run it.

    Returns:
        Process exit status: 0 on success, 1 when scraping failed.
    """
```

## Tests

Test classes and test methods get a summary line stating the behaviour under test.

```python
class TestQuoteParser:
    """Behaviour of QuoteParser on well-formed and broken pages."""

    def test_missing_author_raises_parse_error(self) -> None:
        """A quote block without an author is rejected."""
```

## Wording

- Start the summary with a verb in the same mood throughout the project: "Download one page.", "Extract every quote."
- Say what the caller gets, not how it is computed: "The decoded HTML of the page.", not "Calls requests and returns response.text."
- State units and ranges: "Longest time one request may take, in seconds. Must be positive."
- Say what `None` or an empty result means: "Absolute URL of the following page, or None on the last page."
- Use double backticks for code inside docstrings: ``timeout_seconds``.
- When the code changes, change the docstring in the same edit. A docstring that is wrong is worse than none.

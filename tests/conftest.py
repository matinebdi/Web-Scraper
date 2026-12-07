from collections.abc import Iterator
from typing import Final

import pytest
import requests

from tests.support.sample_site import SampleSite
from tests.support.trickle_handler import TrickleHandler
from tests.support.trickle_server import TrickleServer

QT_TEST_ARGUMENTS: Final[tuple[str, ...]] = ("scrapelab-tests", "-platform", "offscreen")
SERVICE_LOGGER: Final[str] = "scrapelab.core.crawl.scrape_service"
EXPECTS_PROGRAM_ERROR: Final[str] = "expects_program_error"


@pytest.fixture(scope="session")
def qapp_args() -> list[str]:
    """Start the test QApplication on Qt's offscreen platform.

    pytest-qt builds its one ``QApplication`` from this fixture, so widget tests can
    show and resize windows without a screen and without a window ever appearing.

    Returns:
        The arguments the application is created with.
    """
    return list(QT_TEST_ARGUMENTS)


@pytest.fixture(scope="session")
def sample_site_session() -> Iterator[SampleSite]:
    """Run one sample site for the whole test session.

    Tests should ask for ``sample_site`` instead, which also resets the settings.

    Yields:
        The running site; it is stopped after the last test.
    """
    site = SampleSite()
    site.start()
    yield site
    site.stop()


@pytest.fixture
def sample_site(sample_site_session: SampleSite) -> Iterator[SampleSite]:
    """Hand a test the shared sample site with default settings and no hits.

    Args:
        sample_site_session: The site that runs for the whole session.

    Yields:
        The running site, reset before and after the test.
    """
    sample_site_session.reset()
    yield sample_site_session
    sample_site_session.reset()


@pytest.fixture
def http_session() -> Iterator[requests.Session]:
    """Hand a test a real HTTP session and close it afterwards.

    Yields:
        A new ``requests.Session``.
    """
    with requests.Session() as session:
        yield session


@pytest.fixture
def trickle_server() -> Iterator[TrickleServer]:
    """Hand a test a running server that answers every request too slowly.

    It starts in ``TrickleMode.HEADER_BYTES``; a test chooses another mode with
    ``set_mode``.

    Yields:
        The running server; it is stopped after the test.
    """
    server = TrickleServer(TrickleHandler)
    server.start()
    yield server
    server.stop()


@pytest.fixture
def expects_program_error() -> None:
    """Declare that the test expects ``ScrapeService`` to record a programming error.

    Asking for this fixture switches ``program_errors_fail_the_test`` off for the test.
    """


@pytest.fixture(autouse=True)
def program_errors_fail_the_test(
    request: pytest.FixtureRequest, caplog: pytest.LogCaptureFixture
) -> Iterator[None]:
    """Fail every test in which ``ScrapeService`` recorded an unexpected error.

    The service ends a run with ``FAILED`` instead of raising an error that is not a
    ``ScraperError``, and records it with its traceback on its logger. This fixture
    turns that record back into a test failure, so a programming error cannot hide
    behind a normal-looking result. A test that provokes one on purpose asks for
    ``expects_program_error``.

    Args:
        request: The running test, to see which fixtures it asked for.
        caplog: The log records of the test.

    Yields:
        Nothing; the check runs after the test.
    """
    yield
    if EXPECTS_PROGRAM_ERROR in request.fixturenames:
        return
    records = caplog.get_records("call")
    crashes = [record for record in records if record.name == SERVICE_LOGGER and record.exc_info]
    if crashes:
        pytest.fail(f"ScrapeService recorded a programming error: {crashes[0].getMessage()}")

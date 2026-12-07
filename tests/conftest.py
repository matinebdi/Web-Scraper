from collections.abc import Iterator
from typing import Final

import pytest
import requests

from tests.support.sample_site import SampleSite

QT_TEST_ARGUMENTS: Final[tuple[str, ...]] = ("scrapelab-tests", "-platform", "offscreen")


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

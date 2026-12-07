import dataclasses
from collections.abc import Iterator
from typing import Final

import pytest
import requests

from scrapelab.core.crawl.crawl_plan import CrawlPlan
from scrapelab.core.extractors.link_extractor import LinkExtractor
from scrapelab.core.paginators.no_paginator import NoPaginator
from scrapelab.core.policy.robots_gate import RobotsGate
from scrapelab.core.policy.robots_rule_finder import RobotsRuleFinder
from scrapelab.core.policy.url_policy import UrlPolicy
from scrapelab.core.sources.http_page_source import HttpPageSource

START_URL: Final[str] = "https://example.com/catalogue/"


@pytest.fixture
def http_session() -> Iterator[requests.Session]:
    """Hand a test a real HTTP session and close it afterwards.

    Yields:
        A new ``requests.Session``; the tests here never send a request with it.
    """
    with requests.Session() as session:
        yield session


class TestCrawlPlan:
    """Behaviour of CrawlPlan as a frozen holder of one run's objects."""

    def test_holds_the_objects_it_was_given(self, http_session: requests.Session) -> None:
        """Each attribute is the very object passed in."""
        policy = UrlPolicy(START_URL)
        robots = RobotsGate(http_session, policy, RobotsRuleFinder())
        source = HttpPageSource(http_session, policy)
        extractor = LinkExtractor()
        paginator = NoPaginator()
        plan = CrawlPlan(robots=robots, source=source, extractors=(extractor,), paginator=paginator)
        assert plan.robots is robots
        assert plan.source is source
        assert plan.extractors == (extractor,)
        assert plan.paginator is paginator

    def test_is_frozen(self, http_session: requests.Session) -> None:
        """An attribute cannot be replaced after creation."""
        plan = self._plan(http_session)
        with pytest.raises(dataclasses.FrozenInstanceError):
            plan.paginator = NoPaginator()  # type: ignore[misc]  # the assignment must fail

    def test_has_exactly_the_documented_attributes(self, http_session: requests.Session) -> None:
        """The fields are robots, source, extractors and paginator, held in slots."""
        plan = self._plan(http_session)
        names = tuple(field.name for field in dataclasses.fields(plan))
        assert names == ("robots", "source", "extractors", "paginator")
        assert not hasattr(plan, "__dict__")

    def test_extractors_may_be_empty(self, http_session: requests.Session) -> None:
        """A plan without extractors is valid; its pages are scraped without extraction."""
        assert self._plan(http_session).extractors == ()

    def _plan(self, session: requests.Session) -> CrawlPlan:
        """Build a plan for ``START_URL`` with no extractors."""
        policy = UrlPolicy(START_URL)
        return CrawlPlan(
            robots=RobotsGate(session, policy, RobotsRuleFinder()),
            source=HttpPageSource(session, policy),
            extractors=(),
            paginator=NoPaginator(),
        )

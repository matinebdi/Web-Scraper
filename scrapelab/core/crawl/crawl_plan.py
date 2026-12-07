from dataclasses import dataclass

from scrapelab.core.extractors.extractor import Extractor
from scrapelab.core.paginators.paginator import Paginator
from scrapelab.core.policy.robots_gate import RobotsGate
from scrapelab.core.sources.page_source import PageSource


@dataclass(frozen=True, slots=True)
class CrawlPlan:
    """The objects built for one run, as ``JobPlanner`` hands them to ``ScrapeService``.

    Every object belongs to exactly one run: the robots gate remembers that run's
    robots.txt, and the page source is opened and closed once.

    Attributes:
        robots: Answers robots.txt questions for this run.
        source: Where this run's pages come from; not opened yet.
        extractors: What is extracted from each page, in the order they are applied; may be
            empty, which scrapes pages without extracting anything.
        paginator: How the next page is found.
    """

    robots: RobotsGate
    source: PageSource
    extractors: tuple[Extractor, ...]
    paginator: Paginator

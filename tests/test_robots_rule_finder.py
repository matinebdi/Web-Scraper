from pathlib import Path
from typing import Final

import pytest
from protego import Protego

from scrapelab.core.limits import USER_AGENT
from scrapelab.core.policy.robots_rule_finder import MAX_ROBOTS_LINES, RobotsRuleFinder

SITE_ROBOTS_FILE: Final[Path] = Path(__file__).resolve().parent / "data" / "site" / "robots.txt"
SITE: Final[str] = "http://127.0.0.1:8765"


class TestRobotsRuleFinder:
    """Behaviour of RobotsRuleFinder, which only finds the lines to show the user."""

    def _site_robots(self) -> str:
        """Read the robots.txt the sample site serves."""
        return SITE_ROBOTS_FILE.read_text(encoding="utf-8")

    def test_disallowed_page_shows_its_disallow_rule(self) -> None:
        """The staff page is covered by the wildcard group's ``Disallow: /private/``."""
        rule = RobotsRuleFinder().find(self._site_robots(), f"{SITE}/private/staff.html")
        assert rule == "User-agent: *\nDisallow: /private/"

    def test_allow_exception_shows_the_longer_allow_rule(self) -> None:
        """The open page matches both rules; the longer ``Allow`` is the one that decides."""
        rule = RobotsRuleFinder().find(self._site_robots(), f"{SITE}/private/open.html")
        assert rule == "User-agent: *\nAllow: /private/open.html"

    def test_address_no_rule_covers_gives_empty_text(self) -> None:
        """A page outside every pattern of the group shows nothing."""
        assert RobotsRuleFinder().find(self._site_robots(), f"{SITE}/index.html") == ""

    def test_other_robots_group_is_ignored(self) -> None:
        """The ``archivebot`` group does not apply to this program."""
        assert RobotsRuleFinder().find(self._site_robots(), f"{SITE}/listing/page-1.html") == ""

    def test_empty_file_gives_empty_text(self) -> None:
        """A site without robots.txt has no rule to show."""
        assert RobotsRuleFinder().find("", f"{SITE}/private/staff.html") == ""

    def test_own_group_wins_over_the_wildcard_group(self) -> None:
        """A group naming this program's product token replaces the ``*`` group."""
        text = "User-agent: *\nDisallow: /\n\nUser-agent: scrapelab-educational\nDisallow: /a/\n"
        finder = RobotsRuleFinder()
        assert finder.find(text, f"{SITE}/a/page.html") == (
            "User-agent: scrapelab-educational\nDisallow: /a/"
        )
        assert finder.find(text, f"{SITE}/b/page.html") == ""

    def test_comments_blank_lines_and_mixed_case_are_read(self) -> None:
        """Comments are dropped, blank lines skipped and field names read in any case."""
        text = (
            "# rules\n\nuser-AGENT: *   # everyone\n\n"
            "DISALLOW: /tmp/  # scratch\nallow:/tmp/ok\n"
        )
        finder = RobotsRuleFinder()
        assert finder.find(text, f"{SITE}/tmp/x") == "User-agent: *\nDisallow: /tmp/"
        assert finder.find(text, f"{SITE}/tmp/ok") == "User-agent: *\nAllow: /tmp/ok"

    def test_user_agent_lines_in_a_row_share_one_group(self) -> None:
        """Several ``User-agent`` lines before the rules open one group together."""
        text = (
            "User-agent: archivebot\nUser-agent: ScrapeLab-Educational\nDisallow: /shared/\n"
            "User-agent: *\nDisallow: /other/\n"
        )
        finder = RobotsRuleFinder()
        assert finder.find(text, f"{SITE}/shared/x") == (
            "User-agent: scrapelab-educational\nDisallow: /shared/"
        )
        assert finder.find(text, f"{SITE}/other/x") == ""

    def test_groups_naming_the_same_agent_are_joined(self) -> None:
        """Two groups for ``*`` act as one, as Protego reads them."""
        text = "User-agent: *\nDisallow: /a/\n\nUser-agent: *\nDisallow: /b/\n"
        assert RobotsRuleFinder().find(text, f"{SITE}/b/x") == "User-agent: *\nDisallow: /b/"

    @pytest.mark.parametrize(
        ("path", "expected"),
        [
            ("/files/report.pdf", "Disallow: /*.pdf$"),
            ("/files/report.pdf?download=1", ""),
            ("/shop/item/secret/1", "Disallow: /shop/*/secret"),
            ("/shop/secret", ""),
            ("/search?q=lamp", "Disallow: /search?q="),
            ("/exact", "Disallow: /exact$"),
            ("/exact/more", ""),
        ],
    )
    def test_wildcard_and_end_anchor_patterns(self, path: str, expected: str) -> None:
        """``*`` matches any run of characters and a final ``$`` anchors at the end."""
        text = (
            "User-agent: *\nDisallow: /*.pdf$\nDisallow: /shop/*/secret\n"
            "Disallow: /search?q=\nDisallow: /exact$\n"
        )
        rule = RobotsRuleFinder().find(text, f"{SITE}{path}")
        assert rule == (f"User-agent: *\n{expected}" if expected else "")

    @pytest.mark.parametrize(
        ("rules", "path", "expected"),
        [
            ("Disallow: /café/", "/caf%C3%A9/menu", "Disallow: /café/"),
            ("Disallow: /caf%C3%A9/", "/café/menu", "Disallow: /caf%C3%A9/"),
            ("Disallow: /caf%c3%a9/", "/caf%C3%A9/menu", "Disallow: /caf%c3%a9/"),
            ("Disallow: /private/", "/%70rivate/staff.html", "Disallow: /private/"),
            ("Disallow: /a b/", "/a%20b/c", "Disallow: /a b/"),
            ("Disallow: /search?q=x", "/search?q=%78", "Disallow: /search?q=x"),
            ("Disallow: /a%2Fb", "/a/b", ""),
            ("Disallow: /a/b", "/a%2Fb", ""),
            ("Disallow: /a%2fb", "/a%2Fb", "Disallow: /a%2fb"),
            ("Disallow: /*/%C3%A9t%C3%A9$", "/x/été", "Disallow: /*/%C3%A9t%C3%A9$"),
        ],
    )
    def test_percent_encoded_forms_match_as_protego_matches_them(
        self, rules: str, path: str, expected: str
    ) -> None:
        """Escapes other than ``%2F`` and ``%25`` are compared decoded, on both sides."""
        text = f"User-agent: *\n{rules}\n"
        rule = RobotsRuleFinder().find(text, f"{SITE}{path}")
        assert rule == (f"User-agent: *\n{expected}" if expected else "")
        assert Protego.parse(text).can_fetch(f"{SITE}{path}", USER_AGENT) == (not expected)

    def test_shown_rule_agrees_with_protego(self) -> None:
        """For encoded addresses, a rule is shown exactly when Protego decides by one."""
        text = "User-agent: *\nDisallow: /caf%C3%A9/\nAllow: /café/open\n"
        parser = Protego.parse(text)
        finder = RobotsRuleFinder()
        for path in ("/café/menu", "/caf%C3%A9/open", "/caf%c3%a9/menu", "/cafe/menu"):
            allowed = parser.can_fetch(f"{SITE}{path}", USER_AGENT)
            rule = finder.find(text, f"{SITE}{path}")
            assert ("Disallow" in rule) == (not allowed), path

    def test_longest_rule_is_measured_in_its_normalised_form(self) -> None:
        """``/%61bc`` is ``/abc``: as long as the Allow rule, so Allow decides the tie."""
        text = "User-agent: *\nDisallow: /%61bc\nAllow: /abc\n"
        assert RobotsRuleFinder().find(text, f"{SITE}/abc") == "User-agent: *\nAllow: /abc"

    def test_equal_length_rules_show_the_allow_rule(self) -> None:
        """When an ``Allow`` and a ``Disallow`` are equally long, ``Allow`` decides."""
        text = "User-agent: *\nDisallow: /page\nAllow: /page\n"
        assert RobotsRuleFinder().find(text, f"{SITE}/page") == "User-agent: *\nAllow: /page"

    def test_empty_disallow_and_rules_before_any_group_are_ignored(self) -> None:
        """An empty ``Disallow`` allows everything and rules outside a group count for nothing."""
        text = "Disallow: /\nUser-agent: *\nDisallow:\n"
        assert RobotsRuleFinder().find(text, f"{SITE}/x") == ""

    def test_lines_past_the_limit_are_not_read(self) -> None:
        """Only the first ``MAX_ROBOTS_LINES`` lines are read."""
        group = "User-agent: *\nDisallow: /\n"
        inside = "\n" * (MAX_ROBOTS_LINES - 2) + group
        outside = "\n" * MAX_ROBOTS_LINES + group
        finder = RobotsRuleFinder()
        assert finder.find(inside, f"{SITE}/x") == "User-agent: *\nDisallow: /"
        assert finder.find(outside, f"{SITE}/x") == ""

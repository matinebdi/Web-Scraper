from collections.abc import Mapping
from types import MappingProxyType
from typing import Final
from urllib.parse import urlsplit

from scrapelab.core.limits import USER_AGENT

MAX_ROBOTS_LINES: Final[int] = 100_000
AGENT_FIELD: Final[str] = "user-agent"
RULE_LABELS: Final[Mapping[str, str]] = MappingProxyType({"allow": "Allow", "disallow": "Disallow"})
WILDCARD_AGENT: Final[str] = "*"
NO_MATCH: Final[int] = -1
AGENT_NAME: Final[str] = USER_AGENT.lower()
AGENT_NAME_JOINERS: Final[str] = "-_"
COMMENT_MARK: Final[str] = "#"
END_ANCHOR: Final[str] = "$"
PATTERN_WILDCARD: Final[str] = "*"
BYTE_ORDER_MARK: Final[str] = chr(0xFEFF)


class RobotsRuleFinder:
    """Finds the robots.txt lines that cover an address, for display only.

    It shows the user why an address was allowed or refused; it never decides anything
    itself. Groups are chosen the way Protego chooses them, so the line shown belongs to the
    group that made the decision: a ``User-agent`` value applies when it appears in this
    program's user agent at the start of a word (the product token ``scrapelab-educational``
    is the usual case), the longest such value wins, and ``*`` applies only when no named
    group does. Groups that name the same agent are joined. Within the group, the longest
    matching ``Allow`` or ``Disallow`` pattern is shown, and ``Allow`` wins a tie. Patterns
    may use ``*`` for any run of characters and end with ``$`` to anchor at the end of the
    address. Field names are read case-insensitively, comments and blank lines are skipped,
    and only the first ``MAX_ROBOTS_LINES`` lines are read.
    """

    def find(self, robots_text: str, url: str) -> str:
        """Find the group line and the rule that cover one address.

        Args:
            robots_text: The whole robots.txt as text; empty when the site has none.
            url: Absolute address the rule is looked up for.

        Returns:
            Two lines, the ``User-agent:`` line of the group that applies and the longest
            matching ``Allow:`` or ``Disallow:`` line of that group, written in their usual
            spelling; or an empty string when no group applies or no rule of it matches.

        Raises:
            ValueError: If ``url`` cannot be split into an address.
        """
        target = self._target_of(url)
        groups = self._groups(robots_text)
        agent = self._applicable_agent(tuple(groups))
        if not agent:
            return ""
        best_field = ""
        best_pattern = ""
        for field, pattern in groups[agent]:
            if not self._matches(pattern, target):
                continue
            longer = len(pattern) > len(best_pattern)
            tie_won = len(pattern) == len(best_pattern) and field == "allow"
            if not best_field or longer or tie_won:
                best_field, best_pattern = field, pattern
        if not best_field:
            return ""
        return f"User-agent: {agent}\n{RULE_LABELS[best_field]}: {best_pattern}"

    def _target_of(self, url: str) -> str:
        """Return the path and query of an address, the part robots.txt rules match against.

        Raises:
            ValueError: If the address cannot be split.
        """
        parts = urlsplit(url.strip())
        path = parts.path or "/"
        return f"{path}?{parts.query}" if parts.query else path

    def _groups(self, robots_text: str) -> dict[str, list[tuple[str, str]]]:
        """Collect the rules of every agent named in the file.

        Consecutive ``User-agent`` lines open one group together; a ``User-agent`` line
        after a rule opens the next group. Rules before the first group are ignored.

        Returns:
            For each agent name in lower case, its ``(field, pattern)`` rules in file order.
        """
        groups: dict[str, list[tuple[str, str]]] = {}
        current: list[str] = []
        after_rule = False
        for line in robots_text.removeprefix(BYTE_ORDER_MARK).splitlines()[:MAX_ROBOTS_LINES]:
            directive = self._directive(line)
            if directive is None:
                continue
            field, value = directive
            if field == AGENT_FIELD:
                current = [] if after_rule else current
                after_rule = False
                self._add_agent(groups, current, value)
            else:
                after_rule = True
                self._add_rule(groups, current, field, value)
        return groups

    def _directive(self, line: str) -> tuple[str, str] | None:
        """Split one line into a lower-case field name and its value.

        Returns:
            The field and value, or None for a blank line, a comment, a line without a
            colon, or a field this finder does not use.
        """
        content = line.split(COMMENT_MARK, 1)[0].strip()
        field, colon, value = content.partition(":")
        name = field.strip().lower()
        if not colon or (name != AGENT_FIELD and name not in RULE_LABELS):
            return None
        return name, value.strip()

    def _add_agent(
        self, groups: dict[str, list[tuple[str, str]]], current: list[str], value: str
    ) -> None:
        """Add an agent name to the group being read and give it a rule list."""
        agent = value.lower()
        if agent != WILDCARD_AGENT:
            agent = agent.replace(WILDCARD_AGENT, "")
        if not agent:
            return
        current.append(agent)
        groups.setdefault(agent, [])

    def _add_rule(
        self, groups: dict[str, list[tuple[str, str]]], current: list[str], field: str, value: str
    ) -> None:
        """Give a rule to every agent of the group being read; an empty pattern is no rule."""
        if not value:
            return
        for agent in current:
            groups[agent].append((field, value))

    def _applicable_agent(self, agents: tuple[str, ...]) -> str:
        """Return the agent name whose group applies to this program, or an empty string."""
        best = ""
        best_score = NO_MATCH
        for agent in agents:
            score = self._agent_score(agent)
            if score > best_score:
                best, best_score = agent, score
        return best

    def _agent_score(self, agent: str) -> int:
        """Rate how well an agent name fits this program: its length, 0 for ``*``, -1 for none."""
        if agent == WILDCARD_AGENT:
            return 0
        for index in range(len(AGENT_NAME)):
            if AGENT_NAME.startswith(agent, index) and self._starts_word(index):
                return len(agent)
        return NO_MATCH

    def _starts_word(self, index: int) -> bool:
        """Tell whether a position in the user agent is the start of a word."""
        if index == 0:
            return True
        before = AGENT_NAME[index - 1]
        return not before.isalnum() and before not in AGENT_NAME_JOINERS

    def _matches(self, pattern: str, target: str) -> bool:
        """Tell whether a rule pattern matches the path and query of an address.

        The pattern matches from the start of the target. Each ``*`` stands for any run
        of characters, and a final ``$`` requires the match to reach the end. The pieces
        between stars are found left to right, which is exact for patterns of this kind.
        """
        anchored = pattern.endswith(END_ANCHOR)
        pieces = (pattern[:-1] if anchored else pattern).split(PATTERN_WILDCARD)
        if len(pieces) == 1:
            return target == pieces[0] if anchored else target.startswith(pieces[0])
        if not target.startswith(pieces[0]):
            return False
        position = len(pieces[0])
        for piece in pieces[1:-1]:
            found = target.find(piece, position)
            if found == NO_MATCH:
                return False
            position = found + len(piece)
        last = pieces[-1]
        if anchored:
            return len(target) - len(last) >= position and target.endswith(last)
        return target.find(last, position) != NO_MATCH

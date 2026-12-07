from collections.abc import Mapping
from types import MappingProxyType
from typing import Final
from urllib.parse import quote, urlsplit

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
ESCAPE_MARK: Final[str] = "%"
HEX_DIGITS: Final[frozenset[str]] = frozenset("0123456789abcdefABCDEF")
ESCAPE_DIGITS: Final[int] = 2
ADDRESS_KEPT_ESCAPES: Final[str] = "/%"
PATTERN_KEPT_ESCAPES: Final[str] = "/%*"
VERBATIM_CHARACTERS: Final[str] = "="
ABSOLUTE_PATTERN_PREFIXES: Final[tuple[str, ...]] = ("http://", "https://")
TEXT_ENCODING: Final[str] = "utf-8"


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

    Addresses and patterns are compared in the percent-encoded form Protego compares them
    in: every escape except those of ``/`` and ``%`` (and ``*`` in a pattern) is decoded,
    then everything that needs an escape is encoded again, with hexadecimal digits in upper
    case. So ``/caf%C3%A9`` and ``/café``, or ``/%70rivate/`` and ``/private/``, are the
    same, and the length that decides between two rules is the length of that form. The
    line shown is the line as written in the file.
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
        best_length = NO_MATCH
        for field, pattern in groups[agent]:
            normalised = self._pattern_of(pattern)
            if not normalised or not self._matches(normalised, target):
                continue
            longer = len(normalised) > best_length
            tie_won = len(normalised) == best_length and field == "allow"
            if not best_field or longer or tie_won:
                best_field, best_pattern, best_length = field, pattern, len(normalised)
        if not best_field:
            return ""
        return f"User-agent: {agent}\n{RULE_LABELS[best_field]}: {best_pattern}"

    def _target_of(self, url: str) -> str:
        """Return the path and query of an address, normalised as Protego compares them.

        Raises:
            ValueError: If the address cannot be split.
        """
        parts = urlsplit(url.strip())
        path = parts.path or "/"
        target = f"{path}?{parts.query}" if parts.query else path
        return self._normalised(target, ADDRESS_KEPT_ESCAPES)

    def _pattern_of(self, pattern: str) -> str:
        """Return a rule pattern normalised as Protego compares it, keeping a final ``$``.

        A pattern written as an absolute address gets a leading ``/``, as in Protego, so it
        matches only a path that contains that address. The result is empty when the
        pattern normalises to nothing.
        """
        written = f"/{pattern}" if pattern.startswith(ABSOLUTE_PATTERN_PREFIXES) else pattern
        anchor = END_ANCHOR if written.endswith(END_ANCHOR) else ""
        body = written.removesuffix(anchor) if anchor else written
        normalised = self._normalised(body, PATTERN_KEPT_ESCAPES)
        return f"{normalised}{anchor}" if normalised else ""

    def _normalised(self, value: str, kept: str) -> str:
        """Decode the escapes of ``value`` except those of ``kept``, then encode it again.

        Characters in ``kept`` and ``=`` are left as they are, so an escape that was kept
        is not encoded twice.
        """
        return quote(self._unquoted(value, kept), safe=kept + VERBATIM_CHARACTERS)

    def _unquoted(self, value: str, kept: str) -> str:
        """Replace each ``%xy`` escape by its byte, except escapes of characters in ``kept``.

        Escapes that stay are written with upper-case digits; a ``%`` that starts no valid
        escape stays as it is. The bytes are read as UTF-8, invalid sequences replaced.
        """
        if ESCAPE_MARK not in value:
            return value
        kept_codes = {f"{ord(character):02X}" for character in kept}
        pieces = value.split(ESCAPE_MARK)
        decoded = bytearray(pieces[0].encode(TEXT_ENCODING, errors="replace"))
        for piece in pieces[1:]:
            code = piece[:ESCAPE_DIGITS]
            rest = piece[ESCAPE_DIGITS:].encode(TEXT_ENCODING, errors="replace")
            is_escape = len(code) == ESCAPE_DIGITS and set(code) <= HEX_DIGITS
            if is_escape and code.upper() not in kept_codes:
                decoded.extend(bytes.fromhex(code) + rest)
            elif is_escape:
                decoded.extend(f"{ESCAPE_MARK}{code.upper()}".encode("ascii") + rest)
            else:
                decoded.extend(f"{ESCAPE_MARK}{piece}".encode(TEXT_ENCODING, errors="replace"))
        return decoded.decode(TEXT_ENCODING, errors="replace")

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

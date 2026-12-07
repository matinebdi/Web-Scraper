import argparse
import html
import re
import sys
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path, PurePosixPath
from types import MappingProxyType
from typing import Final

BOX_WIDTH: Final[int] = 384
GAP: Final[int] = 56
MARGIN: Final[int] = 20
ROW_GAP: Final[int] = 24
LINE_HEIGHT: Final[int] = 16
LANE: Final[int] = 20
ANCHOR_Y: Final[int] = 22
COLUMNS: Final[int] = 3
WRAP_CHARS: Final[int] = 50
MAX_WRAP_LINES: Final[int] = 8
SINGLE_COLUMN_CHILDREN: Final[int] = 3
FIGURE_WIDTH: Final[int] = 2 * MARGIN + COLUMNS * BOX_WIDTH + (COLUMNS - 1) * GAP
KINDS: Final[Mapping[str, str]] = MappingProxyType(
    {
        "abstract base class": "abstract",
        "concrete class": "class",
        "dataclass": "dataclass",
        "enum": "enum",
        "exception": "exception",
    }
)
STYLE: Final[str] = """
:root{--ground:#F1F4F3;--panel:#FFFFFF;--line:#B9C4C0;--text:#17201E;--muted:#51605B;--accent:#0B6E63;--soft:#DFF0EC;
--sans:'IBM Plex Sans','Segoe UI',system-ui,sans-serif;--mono:'IBM Plex Mono',Consolas,monospace}
/* layout: one column, summary first, then one wide figure per package */
@media (prefers-color-scheme:dark){:root:not([data-theme="light"]){--ground:#11181A;--panel:#192225;--line:#3F514D;
--text:#E6ECEA;--muted:#A3B4AF;--accent:#39BFAE;--soft:#16393A;color-scheme:dark}}
:root[data-theme="dark"]{--ground:#11181A;--panel:#192225;--line:#3F514D;--text:#E6ECEA;--muted:#A3B4AF;
--accent:#39BFAE;--soft:#16393A;color-scheme:dark}
body{margin:0;background:var(--ground);color:var(--text);font-family:var(--sans);font-size:15px;line-height:1.5}
main{max-width:1340px;margin:0 auto;padding:28px 20px 64px;display:flex;flex-direction:column;gap:28px}
h1{margin:0;font-size:28px;font-weight:600;text-wrap:balance}
h2{margin:0;font-size:19px;font-weight:600;text-wrap:balance}
h3{margin:0;font-size:15px;font-weight:600;font-family:var(--mono)}
p{margin:0;max-width:70ch}
section{display:flex;flex-direction:column;gap:12px}
code{font-family:var(--mono);font-size:0.9em}
a{color:var(--accent)}
a:focus-visible{outline:2px solid var(--accent);outline-offset:2px}
.muted{color:var(--muted)}
.scroll{overflow-x:auto;border:1px solid var(--line);border-radius:8px;background:var(--panel)}
table{border-collapse:collapse;width:100%;font-size:13.5px}
th,td{text-align:left;vertical-align:top;padding:8px 12px;border-bottom:1px solid var(--line)}
th{font-size:12px;font-weight:600;color:var(--muted);background:var(--soft);white-space:nowrap}
td.num{font-variant-numeric:tabular-nums;white-space:nowrap}
tr:last-child td{border-bottom:0}
.legend{display:flex;flex-wrap:wrap;gap:8px 22px;font-size:13px}
.legend span{display:inline-flex;align-items:center;gap:8px}
.sw{display:inline-block;width:26px;height:16px;border-radius:3px;border:1.4px solid var(--line);background:var(--panel)}
.sw.new{border:2px solid var(--accent)}
.sw.plan{border-style:dashed}
.map{display:grid;grid-template-columns:repeat(auto-fill,minmax(280px,1fr));gap:12px}
.card{border:1px solid var(--line);border-radius:8px;background:var(--panel);padding:12px 14px;
display:flex;flex-direction:column;gap:6px;font-size:13px}
.card a{font-family:var(--mono);font-weight:600;text-decoration:none}
.card a:hover{text-decoration:underline}
.names{font-family:var(--mono);font-size:12px;color:var(--muted);overflow-wrap:anywhere}
figure{margin:0;display:flex;flex-direction:column;gap:8px}
figcaption{font-size:13px;color:var(--muted);max-width:90ch}
svg{display:block;width:100%;min-width:1040px;height:auto;color:var(--text)}
ol{margin:0;padding-left:22px;display:flex;flex-direction:column;gap:6px;max-width:90ch}
ul{margin:0;padding-left:20px;display:flex;flex-direction:column;gap:4px;max-width:90ch}
"""


FIGURE_STYLE: Final[str] = """
.bx{fill:var(--panel);stroke:var(--line);stroke-width:1.4}
.bx.new{stroke:var(--accent);stroke-width:2.4}
.bx.plan{stroke-dasharray:6 4}
.hd{fill:var(--soft)}
.sep{stroke:var(--line);stroke-width:1}
.kd{fill:var(--muted);font-family:var(--sans);font-size:10px;font-weight:600;letter-spacing:0.08em}
.nm{fill:currentColor;font-family:var(--sans);font-size:14px;font-weight:600}
.nm.ab{font-style:italic}
.ex{fill:var(--muted);font-family:var(--sans);font-size:11px}
.tx{fill:currentColor;font-family:var(--mono);font-size:11.5px}
.co{fill:var(--muted);font-family:var(--mono);font-size:11.5px}
.inh{stroke:currentColor;stroke-width:1.3;fill:none}
.tri{fill:var(--panel);stroke:currentColor;stroke-width:1.3}
"""
STANDALONE_STYLE: Final[str] = (
    "svg{--panel:#FFFFFF;--line:#B9C4C0;--muted:#51605B;--accent:#0B6E63;--soft:#DFF0EC;"
    "--sans:'IBM Plex Sans','Segoe UI',system-ui,sans-serif;--mono:'IBM Plex Mono',Consolas,monospace;"
    "color:#17201E}.bg{fill:#F1F4F3}"
)
DIAGRAM_FOLDER: Final[str] = "diagrams"


class DiagramError(Exception):
    """Reports a structure document the diagram cannot be built from."""


@dataclass(frozen=True, slots=True)
class ClassSpec:
    """Holds what the structure document says about one class.

    Attributes:
        name: Class name.
        kind: Short kind: abstract, class, dataclass, enum or exception.
        base: Name of the class it inherits from; empty when none.
        file: Path of its file, relative to the project folder.
        group: Figure it is drawn in: its file when the file holds several classes, else its folder.
        responsibility: One sentence saying what the class is for.
        collaborators: Pairs of class name and what it is used for.
        methods: Public method signatures.
        attributes: Public attributes or signals, as ``name: type``.
        members: Enum member names.
        slug: Name of its figure, safe for a file name and a link target.
    """

    name: str
    kind: str
    base: str
    file: str
    group: str
    responsibility: str
    collaborators: tuple[tuple[str, str], ...]
    methods: tuple[str, ...]
    attributes: tuple[str, ...]
    members: tuple[str, ...]

    @property
    def slug(self) -> str:
        """Name of the figure the class is drawn in, in lower-case letters, digits and hyphens."""
        return re.sub(r"[^a-z0-9]+", "-", self.group.removesuffix(".py").lower()).strip("-")


class StructureDocument:
    """Reads the structure document and rewrites its generated blocks."""

    def __init__(self, path: Path) -> None:
        """Load the document.

        Args:
            path: Location of ``structure.md``.

        Raises:
            DiagramError: If the file cannot be read.
        """
        try:
            self._text: str = path.read_text(encoding="utf-8")
        except OSError as error:
            raise DiagramError(f"cannot read {path}") from error
        self._path: Final[Path] = path

    def section(self, title: str) -> str:
        """Return the body of one second-level section.

        Args:
            title: Heading text without the ``##``.

        Returns:
            Everything between that heading and the next second-level heading.

        Raises:
            DiagramError: If the section does not exist.
        """
        match = re.search(rf"^## {re.escape(title)}\n(.*?)(?=^## |\Z)", self._text, re.M | re.S)
        if match is None:
            raise DiagramError(f"structure document has no '{title}' section")
        return match.group(1)

    def classes(self) -> tuple[ClassSpec, ...]:
        """Parse every entry of the Classes section.

        Returns:
            One spec per class, in document order.

        Raises:
            DiagramError: If an entry is incomplete or two entries share a name.
        """
        chunks = re.split(r"^### ", self.section("Classes"), flags=re.M)[1:]
        raw = [self._fields(chunk) for chunk in chunks]
        per_file: dict[str, int] = {}
        for fields in raw:
            per_file[fields["File"][0]] = per_file.get(fields["File"][0], 0) + 1
        specs = tuple(self._spec(fields, per_file) for fields in raw)
        names = [spec.name for spec in specs]
        if len(set(names)) != len(names):
            raise DiagramError("two class entries share a name")
        return specs

    def replace_block(self, marker: str, body: str) -> None:
        """Replace the text between a pair of generated-block markers and save the file.

        Args:
            marker: Marker name, as in ``<!-- marker:start -->``.
            body: New content of the block.

        Raises:
            DiagramError: If the markers are missing or the file cannot be written.
        """
        start, end = f"<!-- {marker}:start -->", f"<!-- {marker}:end -->"
        if self._text.count(start) != 1 or self._text.count(end) != 1:
            raise DiagramError(f"structure document needs exactly one '{marker}' block")
        head, rest = self._text.split(start)
        tail = rest.split(end)[1]
        self._text = f"{head}{start}\n{body.strip()}\n{end}{tail}"
        try:
            self._path.write_text(self._text, encoding="utf-8", newline="\n")
        except OSError as error:
            raise DiagramError(f"cannot write {self._path}") from error

    def _fields(self, chunk: str) -> dict[str, list[str]]:
        """Split one class entry into its labelled fields."""
        lines = chunk.splitlines()
        fields: dict[str, list[str]] = {"Name": [lines[0].strip().strip("`")]}
        current = ""
        for line in lines[1:]:
            label = re.match(r"- \*\*(.+?):\*\*\s*(.*)", line)
            item = re.match(r"\s+- `(.+?)`", line)
            if label is not None:
                current = label.group(1)
                fields[current] = [label.group(2)] if label.group(2) else []
            elif item is not None and current:
                fields[current].append(item.group(1))
        for required in ("Kind", "File", "Responsibility"):
            if not fields.get(required):
                raise DiagramError(f"class {fields['Name'][0]} has no '{required}' line")
        fields["File"] = [fields["File"][0].strip("`")]
        return fields

    def _spec(self, fields: dict[str, list[str]], per_file: dict[str, int]) -> ClassSpec:
        """Build a spec from the labelled fields of one entry."""
        name, file = fields["Name"][0], fields["File"][0]
        kind = KINDS.get(fields["Kind"][0])
        if kind is None:
            raise DiagramError(f"class {name} has an unknown kind: {fields['Kind'][0]!r}")
        base = re.search(r"`(\w+)`", " ".join(fields.get("Inherits from", [])))
        pairs = re.findall(r"`(\w+)`\s*\(([^)]*)\)", " ".join(fields.get("Works with", [])))
        folder = str(PurePosixPath(file).parent)
        return ClassSpec(
            name=name,
            kind=kind,
            base=base.group(1) if base is not None else "",
            file=file,
            group=file if per_file[file] > 1 else folder,
            responsibility=fields["Responsibility"][0],
            collaborators=tuple(pairs),
            methods=tuple(fields.get("Public methods", [])),
            attributes=tuple(fields.get("Public attributes", [])),
            members=tuple(re.findall(r"`(\w+)`", " ".join(fields.get("Members", [])))),
        )


class ClassBox:
    """Measures and draws one class as an SVG box.

    Attributes:
        spec: The class being drawn.
        height: Height of the box in pixels.
    """

    def __init__(self, spec: ClassSpec, changed: bool, written: bool) -> None:
        """Lay out the text of the box.

        Args:
            spec: The class to draw.
            changed: Whether this change adds or alters the class.
            written: Whether the class already exists in the code.
        """
        self.spec: Final[ClassSpec] = spec
        self._changed: Final[bool] = changed
        self._written: Final[bool] = written
        self._header: Final[int] = 60 if spec.base else 44
        sections = [
            [(line, "tx") for text in spec.attributes for line in self._wrap(text)],
            [
                (line, "tx")
                for line in (self._wrap(", ".join(spec.members)) if spec.members else [])
            ],
            [(line, "tx") for text in spec.methods for line in self._wrap(text)],
            [
                (line, "co")
                for name, verb in spec.collaborators
                for line in self._wrap(f"→ {name}: {verb}")
            ],
        ]
        self._sections: Final[list[list[tuple[tuple[str, bool], str]]]] = [
            part for part in sections if part
        ]
        self.height: Final[int] = self._header + sum(
            12 + LINE_HEIGHT * len(part) for part in self._sections
        )

    def svg(self, x: int, y: int) -> str:
        """Draw the box.

        Args:
            x: Left edge.
            y: Top edge.

        Returns:
            SVG markup for the box.
        """
        state = ("" if self._written else " plan") + (" new" if self._changed else "")
        name_class = "nm ab" if self.spec.kind == "abstract" else "nm"
        parts = [
            f'<rect class="bx{state}" x="{x}" y="{y}" width="{BOX_WIDTH}" height="{self.height}" rx="5"/>'
        ]
        if self.spec.kind == "abstract":
            parts.append(
                f'<rect class="hd" x="{x + 2}" y="{y + 2}" width="{BOX_WIDTH - 4}" '
                f'height="{self._header - 3}" rx="4"/>'
            )
        parts.append(f'<text class="kd" x="{x + 12}" y="{y + 17}">{self.spec.kind.upper()}</text>')
        parts.append(
            f'<text class="{name_class}" x="{x + 12}" y="{y + 35}">{html.escape(self.spec.name)}</text>'
        )
        if self.spec.base:
            parts.append(
                f'<text class="ex" x="{x + 12}" y="{y + 51}">extends {html.escape(self.spec.base)}</text>'
            )
        cursor = y + self._header
        for section in self._sections:
            parts.append(
                f'<line class="sep" x1="{x}" y1="{cursor}" x2="{x + BOX_WIDTH}" y2="{cursor}"/>'
            )
            for index, ((text, continued), css) in enumerate(section):
                left = x + (26 if continued else 12)
                baseline = cursor + 18 + index * LINE_HEIGHT
                parts.append(
                    f'<text class="{css}" x="{left}" y="{baseline}">{html.escape(text)}</text>'
                )
            cursor += 12 + LINE_HEIGHT * len(section)
        return "".join(parts)

    def _wrap(self, text: str) -> list[tuple[str, bool]]:
        """Break a line of text into pieces that fit the box, marking continuation pieces."""
        pieces: list[tuple[str, bool]] = []
        rest = text
        for _ in range(MAX_WRAP_LINES):
            limit = WRAP_CHARS - (2 if pieces else 0)
            if len(rest) <= limit:
                pieces.append((rest, bool(pieces)))
                return pieces
            cut = rest.rfind(" ", 1, limit + 1)
            cut = limit if cut <= 0 else cut
            pieces.append((rest[:cut], bool(pieces)))
            rest = rest[cut:].lstrip()
        pieces.append((rest[: WRAP_CHARS - 3] + "...", True))
        return pieces


class GroupFigure:
    """Lays out the classes of one group as an SVG figure, bases on the left and subclasses beside them."""

    def __init__(self, boxes: tuple[ClassBox, ...]) -> None:
        """Create the figure.

        Args:
            boxes: The boxes of every class in the group, in document order.

        Raises:
            DiagramError: If the group is empty.
        """
        if not boxes:
            raise DiagramError("a figure needs at least one class")
        self._boxes: Final[tuple[ClassBox, ...]] = boxes

    def svg(self, label: str, standalone: bool) -> str:
        """Draw the figure.

        Args:
            label: Text alternative for the figure.
            standalone: Whether the figure is saved as its own file, which then carries its own
                colours and fonts instead of taking them from a page.

        Returns:
            A complete ``<svg>`` element.
        """
        names = {box.spec.name for box in self._boxes}
        parents = [
            box
            for box in self._boxes
            if any(other.spec.base == box.spec.name for other in self._boxes)
        ]
        parent_names = {box.spec.name for box in parents}
        loose = tuple(
            box
            for box in self._boxes
            if box.spec.name not in parent_names and box.spec.base not in (names & parent_names)
        )
        parts: list[str] = []
        cursor = MARGIN
        for parent in parents:
            children = tuple(box for box in self._boxes if box.spec.base == parent.spec.name)
            markup, bottom = self._family(parent, children, cursor)
            parts.append(markup)
            cursor = bottom + ROW_GAP + 8
        for start in range(0, len(loose), COLUMNS):
            row = loose[start : start + COLUMNS]
            for index, box in enumerate(row):
                parts.append(box.svg(MARGIN + index * (BOX_WIDTH + GAP), cursor))
            cursor += max(box.height for box in row) + ROW_GAP
        height = cursor - ROW_GAP + MARGIN
        opening = f'<svg viewBox="0 0 {FIGURE_WIDTH} {height}" role="img" aria-label="{html.escape(label)}">'
        if standalone:
            opening = (
                f'<svg xmlns="http://www.w3.org/2000/svg" width="{FIGURE_WIDTH}" height="{height}" '
                f"{opening[5:]}<style>{STANDALONE_STYLE}{FIGURE_STYLE}</style>"
                '<rect class="bg" width="100%" height="100%"/>'
            )
        return f"{opening}{''.join(parts)}</svg>\n"

    def _family(
        self, parent: ClassBox, children: tuple[ClassBox, ...], top: int
    ) -> tuple[str, int]:
        """Draw a base class with its subclasses in the two columns to its right, joined by inheritance lines."""
        first = MARGIN + BOX_WIDTH + GAP
        second = first + BOX_WIDTH + GAP
        start = top + LANE
        bus = MARGIN + BOX_WIDTH + GAP // 2
        anchor = start + ANCHOR_Y
        parts = [parent.svg(MARGIN, start)]
        reach = [anchor]
        bottoms = [start + parent.height]
        for left, column in zip((first, second), self._columns(children), strict=True):
            cursor = start
            rail = left - GAP // 2
            for box in column:
                parts.append(box.svg(left, cursor))
                parts.append(f'<path class="inh" d="M{left} {cursor + ANCHOR_Y}H{rail}"/>')
                reach.append(cursor + ANCHOR_Y if rail == bus else top + LANE // 2)
                if rail != bus:
                    parts.append(
                        f'<path class="inh" d="M{rail} {cursor + ANCHOR_Y}V{top + LANE // 2}H{bus}"/>'
                    )
                cursor += box.height + ROW_GAP
            bottoms.append(cursor - ROW_GAP)
        edge = MARGIN + BOX_WIDTH
        parts.append(
            f'<path class="inh" d="M{bus} {min(reach)}V{max(reach)}M{bus} {anchor}H{edge + 12}"/>'
        )
        parts.append(
            f'<path class="tri" d="M{edge} {anchor}L{edge + 12} {anchor - 7}V{anchor + 7}Z"/>'
        )
        return "".join(parts), max(bottoms)

    def _columns(
        self, children: tuple[ClassBox, ...]
    ) -> tuple[tuple[ClassBox, ...], tuple[ClassBox, ...]]:
        """Split subclasses over two columns of similar height, or keep a short list in one."""
        if len(children) <= SINGLE_COLUMN_CHILDREN:
            return children, ()
        half = sum(box.height + ROW_GAP for box in children) / 2
        filled = 0
        for index, box in enumerate(children):
            filled += box.height + ROW_GAP
            if filled >= half:
                return children[: index + 1], children[index + 1 :]
        return children, ()


class MarkdownBlocks:
    """Writes the generated parts of the structure document."""

    def __init__(self, specs: tuple[ClassSpec, ...]) -> None:
        """Create the writer.

        Args:
            specs: Every class in the project.
        """
        self._specs: Final[tuple[ClassSpec, ...]] = specs

    def diagrams(self) -> str:
        """Build the list of figures, one embedded image per group.

        Returns:
            Markdown with a heading and an image for each group.
        """
        blocks: list[str] = []
        for spec in {spec.group: spec for spec in reversed(self._specs)}.values():
            blocks.append(
                f"### `{spec.group}`\n\n![Classes in {spec.group}]({DIAGRAM_FOLDER}/{spec.slug}.svg)"
            )
        return "\n\n".join(reversed(blocks))

    def files(self) -> str:
        """Build the table of files that hold exactly one class.

        Returns:
            A Markdown table with one row per file.
        """
        rows = ["| File | Classes | Purpose |", "| --- | --- | --- |"]
        rows += [
            f"| `{spec.file}` | `{spec.name}` | {spec.responsibility} |"
            for spec in self._specs
            if spec.group != spec.file
        ]
        return "\n".join(rows)


class DiagramPage:
    """Assembles the diagram page from the structure document."""

    def __init__(
        self, document: StructureDocument, specs: tuple[ClassSpec, ...], project: Path
    ) -> None:
        """Create the page builder.

        Args:
            document: The structure document.
            specs: Every class in the project.
            project: Project folder, used to see which classes are already written.
        """
        self._document: Final[StructureDocument] = document
        self._specs: Final[tuple[ClassSpec, ...]] = specs
        self._project: Final[Path] = project

    def html(self, title: str, changed: frozenset[str], change_title: str) -> str:
        """Build the complete page.

        Args:
            title: Page title.
            changed: Names of the classes this change adds or alters.
            change_title: Short name of the change; empty when nothing is highlighted.

        Returns:
            A complete HTML document.

        Raises:
            DiagramError: If a changed class is not in the structure document.
        """
        unknown = changed - {spec.name for spec in self._specs}
        if unknown:
            raise DiagramError(
                f"changed classes not in the structure document: {', '.join(sorted(unknown))}"
            )
        written = frozenset(spec.name for spec in self._specs if self._is_written(spec))
        purpose = self._inline(self._document.section("Purpose").strip().split("\n\n")[0])
        body = [
            f"<header><h1>{html.escape(title)}</h1></header>",
            f"<section><p>{purpose}</p>{self._legend(len(written))}</section>",
            self._change(changed, change_title),
            self._bases(),
            self._map(),
            *[self._figure(group, changed, written) for group in self._groups()],
            self._flow(),
            self._limits(),
        ]
        return (
            '<!DOCTYPE html>\n<html lang="en">\n<head>\n<meta charset="utf-8">\n'
            '<meta name="viewport" content="width=device-width, initial-scale=1">\n'
            f"<title>{html.escape(title)}</title>\n"
            '<link href="https://fonts.googleapis.com/css2?family=IBM+Plex+Mono:wght@400;500&amp;'
            'family=IBM+Plex+Sans:ital,wght@0,400;0,500;0,600;1,600&amp;display=swap" rel="stylesheet">\n'
            f"<style>{STYLE}{FIGURE_STYLE}</style>\n</head>\n<body>\n<main>\n"
            + "\n".join(body)
            + "\n</main>\n</body>\n</html>\n"
        )

    def _groups(self) -> tuple[str, ...]:
        """List the groups in document order."""
        return tuple(dict.fromkeys(spec.group for spec in self._specs))

    def _is_written(self, spec: ClassSpec) -> bool:
        """Tell whether the class already exists in its file."""
        path = self._project / spec.file
        if not path.is_file():
            return False
        return (
            re.search(rf"^class {spec.name}\b", path.read_text(encoding="utf-8"), re.M) is not None
        )

    def _inline(self, text: str) -> str:
        """Convert one line of Markdown to HTML: escaped, with code spans."""
        return re.sub(r"`([^`]+)`", r"<code>\1</code>", html.escape(text, quote=False))

    def figures(self, changed: frozenset[str]) -> dict[str, str]:
        """Draw every figure as a file of its own.

        Args:
            changed: Names of the classes this change adds or alters.

        Returns:
            File name mapped to the SVG document for that group.
        """
        written = frozenset(spec.name for spec in self._specs if self._is_written(spec))
        drawn: dict[str, str] = {}
        for group in self._groups():
            boxes, claim = self._boxes(group, changed, written)
            drawn[f"{boxes[0].spec.slug}.svg"] = GroupFigure(boxes).svg(claim, standalone=True)
        return drawn

    def _anchor(self, group: str) -> str:
        """Turn a group path into a link target."""
        return "g-" + next(spec.slug for spec in self._specs if spec.group == group)

    def _boxes(
        self, group: str, changed: frozenset[str], written: frozenset[str]
    ) -> tuple[tuple[ClassBox, ...], str]:
        """Build the boxes of one group and the sentence saying what its figure shows."""
        members = [spec for spec in self._specs if spec.group == group]
        boxes = tuple(
            ClassBox(spec, spec.name in changed, spec.name in written) for spec in members
        )
        bases = [spec.name for spec in members if any(other.base == spec.name for other in members)]
        claim = f"The {len(members)} classes in {group}"
        claim += (
            f", with the subclasses of {' and '.join(bases)} beside their base." if bases else "."
        )
        return boxes, claim

    def _legend(self, written: int) -> str:
        """Explain the marks used in the figures."""
        return (
            '<div class="legend">'
            '<span><span class="sw"></span>written in the code</span>'
            '<span><span class="sw plan"></span>designed, not written yet</span>'
            '<span><span class="sw new"></span>added or changed by the latest change</span>'
            "<span>line ending in a hollow triangle: inherits from</span>"
            "<span><code>→ Name: verb</code> inside a box: works with</span>"
            f'<span class="muted">{written} of {len(self._specs)} classes written</span></div>'
        )

    def _change(self, changed: frozenset[str], change_title: str) -> str:
        """List the classes the latest change touches."""
        if not changed:
            return ""
        items = "".join(
            f"<li><code>{spec.name}</code>: {self._inline(spec.responsibility)}</li>"
            for spec in self._specs
            if spec.name in changed
        )
        return (
            f"<section><h2>This change: {html.escape(change_title)}</h2><ul>{items}</ul></section>"
        )

    def _bases(self) -> str:
        """Tabulate each base class with the classes that inherit from it."""
        rows = []
        for spec in self._specs:
            heirs = [other.name for other in self._specs if other.base == spec.name]
            if heirs:
                names = ", ".join(f"<code>{name}</code>" for name in heirs)
                rows.append(
                    f'<tr><td><a href="#{self._anchor(spec.group)}"><code>{spec.name}</code></a></td>'
                    f"<td>{self._inline(spec.responsibility)}</td><td>{names}</td></tr>"
                )
        return (
            "<section><h2>Base classes</h2><p>The design starts here. Each base class is a seam where "
            'behaviour can vary; everything else is built against these.</p><div class="scroll"><table>'
            '<thead><tr><th scope="col">Base class</th><th scope="col">What it defines</th>'
            f'<th scope="col">Inherited by</th></tr></thead><tbody>{"".join(rows)}</tbody></table></div></section>'
        )

    def _map(self) -> str:
        """Draw one card per group, linking to its figure."""
        cards = []
        for group in self._groups():
            names = [spec.name for spec in self._specs if spec.group == group]
            cards.append(
                f'<div class="card"><a href="#{self._anchor(group)}">{html.escape(group)}</a>'
                f'<span class="muted">{len(names)} classes</span>'
                f'<span class="names">{", ".join(names)}</span></div>'
            )
        return (
            "<section><h2>Packages</h2><p><code>main()</code> in <code>main.py</code> builds the shared objects "
            "from these packages and starts the console run or the window.</p>"
            f'<div class="map">{"".join(cards)}</div></section>'
        )

    def _figure(self, group: str, changed: frozenset[str], written: frozenset[str]) -> str:
        """Draw the figure of one group."""
        boxes, claim = self._boxes(group, changed, written)
        figure = GroupFigure(boxes).svg(claim, standalone=False)
        return (
            f'<section id="{self._anchor(group)}"><h3>{html.escape(group)}</h3><figure>'
            f'<div class="scroll">{figure}</div><figcaption>{html.escape(claim)}</figcaption></figure></section>'
        )

    def _flow(self) -> str:
        """Render the numbered data flow steps."""
        steps = re.findall(r"^\d+\.\s+(.*)$", self._document.section("Data flow"), re.M)
        items = "".join(f"<li>{self._inline(step)}</li>" for step in steps)
        return f"<section><h2>Data flow of one run</h2><ol>{items}</ol></section>"

    def _limits(self) -> str:
        """Render the table of declared limits."""
        lines = [
            line
            for line in self._document.section("Declared limits").splitlines()
            if line.startswith("|")
        ]
        rows = []
        for line in lines[2:]:
            cells = [cell.strip() for cell in line.strip("|").split("|")]
            if len(cells) == 4:
                rows.append(
                    f'<tr><td>{self._inline(cells[0])}</td><td class="num">{self._inline(cells[1])}</td>'
                    f"<td>{self._inline(cells[3])}</td></tr>"
                )
        return (
            '<section><h2>Declared limits</h2><div class="scroll"><table><thead><tr>'
            '<th scope="col">Constant</th><th scope="col">Value</th><th scope="col">Why this value</th>'
            f"</tr></thead><tbody>{''.join(rows)}</tbody></table></div></section>"
        )


class DiagramFolder:
    """Writes the diagram page and the figure files into the project's diagram folder.

    Attributes:
        path: The folder the files are written to.
    """

    def __init__(self, project: Path) -> None:
        """Create the writer.

        Args:
            project: Project folder; the diagrams go to ``docs/diagrams`` inside it.
        """
        self.path: Final[Path] = project / "docs" / DIAGRAM_FOLDER

    def write(self, page: str, figures: Mapping[str, str]) -> int:
        """Write the page and the figures, removing figures of groups that no longer exist.

        Args:
            page: The complete diagram page.
            figures: File name mapped to SVG document.

        Returns:
            Number of files written.

        Raises:
            DiagramError: If a file cannot be written or removed.
        """
        try:
            self.path.mkdir(parents=True, exist_ok=True)
            for stale in sorted(self.path.glob("*.svg")):
                if stale.name not in figures:
                    stale.unlink()
            for name, figure in figures.items():
                (self.path / name).write_text(figure, encoding="utf-8", newline="\n")
            (self.path / "index.html").write_text(page, encoding="utf-8", newline="\n")
        except OSError as error:
            raise DiagramError(f"cannot write the diagrams to {self.path}") from error
        return len(figures) + 1


def main() -> int:
    """Draw the diagrams into ``docs/diagrams`` and rewrite the generated blocks of the structure document.

    Returns:
        0 on success, 2 when the structure document cannot be used.
    """
    parser = argparse.ArgumentParser(description="Draw the class diagrams from docs/structure.md.")
    parser.add_argument("project", type=Path, help="project folder that holds docs/structure.md")
    parser.add_argument("--title", default="Class Diagram", help="page title")
    parser.add_argument(
        "--changed", default="", help="comma-separated classes added or altered by this change"
    )
    parser.add_argument("--change-title", default="", help="short name of this change")
    arguments = parser.parse_args()
    changed = frozenset(name.strip() for name in arguments.changed.split(",") if name.strip())
    try:
        document = StructureDocument(arguments.project / "docs" / "structure.md")
        specs = document.classes()
        blocks = MarkdownBlocks(specs)
        document.replace_block("diagrams", blocks.diagrams())
        document.replace_block("files", blocks.files())
        page = DiagramPage(document, specs, arguments.project)
        folder = DiagramFolder(arguments.project)
        count = folder.write(
            page.html(arguments.title, changed, arguments.change_title), page.figures(changed)
        )
    except DiagramError as error:
        print(f"error: {error}", file=sys.stderr)
        return 2
    print(f"{len(specs)} classes, {count} files written to {folder.path}")
    return 0


if __name__ == "__main__":
    sys.exit(main())

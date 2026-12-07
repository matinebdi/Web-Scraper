# Design documentation

Two things are produced before any implementation, and brought back in line after it: `docs/structure.md` and the diagrams in `docs/diagrams/`. The structure document is the written record; the diagrams are drawn from it, for seeing the design at a glance. Both are local files in the repository. Diagrams are not published as artifacts: the user asked for them in local folders (2026-12-07).

## Contents

- [The structure document](#the-structure-document)
- [The diagrams](#the-diagrams)
  - [Drawing them with build_diagram.py](#drawing-them-with-build_diagrampy)
  - [What is produced](#what-is-produced)
  - [How the figures are laid out](#how-the-figures-are-laid-out)
  - [Drawing by hand](#drawing-by-hand)
- [Keeping the three in step](#keeping-the-three-in-step)

## The structure document

`project-final/docs/structure.md`, created from `assets/structure-template.md`. It is written by hand, except for two blocks between markers that `build_diagram.py` rewrites. Its sections:

| Section | Holds | Update when |
| --- | --- | --- |
| Purpose | What the program does and what it produces, in a few sentences | The goal changes |
| Diagram | A link to `diagrams/index.html`, then the generated block that embeds one figure per package | Never by hand: rerun the script |
| Folder layout | The tree of folders and files with a short note on each | A file is added, moved or removed |
| Files | A hand-written table for files that hold a family of classes or none, then the generated table of one-class files | A shared file changes; the rest is generated |
| Classes | One entry per class: kind, base, file, responsibility, collaborators, public methods and attributes | The class changes |
| Data flow | Numbered steps from `main()` to the output | The order of events changes |
| Declared limits | Every `Final` constant that bounds behaviour: name, value, where it is declared, why that value | A limit is added or changed |
| How to run | The commands to run the program, the tests, the checker and the diagram script | They change |

Rules for writing it:

- Write class, method and constant names in backticks, spelled exactly as in the code, so a search finds them.
- "Files" is where each file's purpose lives, because the files themselves carry no header. Every file has a row, in the hand-written table or the generated one.
- Each class entry says what the class is responsible for in one sentence. If that sentence needs "and", the class is doing two jobs.
- Keep the labels of a class entry exactly as the template has them (`Kind`, `Inherits from`, `File`, `Responsibility`, `Works with`, `Public methods`, `Public attributes`, `Members`). The diagrams are drawn from them, and the script stops with a message when `Kind`, `File` or `Responsibility` is missing.
- In `Works with`, write each collaborator as `` `Name` (verb phrase) `` and separate them with semicolons: `` `UrlPolicy` (checks every hop with); `FetchedPage` (returns) ``.
- Describe the current design only. History belongs to version control.

## The diagrams

### Drawing them with `build_diagram.py`

From the project folder:

```sh
uv run python .claude/skills/coding-standards/scripts/build_diagram.py . \
    --title "<Project> Class Diagram" \
    --changed ClassA,ClassB --change-title "<what this change is>"
```

So the order of work is: edit the class entries in `docs/structure.md`, run the script, open `docs/diagrams/index.html` once to see that it reads well, and tell the user where the files are. The script needs only the standard library.

- `--changed` names the classes this implementation adds or alters. They are drawn in the accent colour and listed under "This change" on the page. Leave it out when nothing structural changed.
- A class is drawn with a dashed border until `class <Name>` exists in its file, so the diagrams also show how far the code has come. Rerun the script after implementing so the borders are up to date.

### What is produced

Everything goes to `project-final/docs/diagrams/`. The folder is generated: never edit files in it, and never put anything else there, because figures of groups that no longer exist are removed on each run.

| File | What it is |
| --- | --- |
| `index.html` | The whole design on one page, opened in a browser: purpose, legend, "This change", a table of the base classes and who inherits from each, a card per package, every figure, the data flow, the declared limits. Follows the browser's light or dark theme. |
| `<group>.svg` | One figure per group, as a file of its own, so it can be embedded in Markdown or opened directly. |

The script also rewrites two blocks of `docs/structure.md`: between `<!-- diagrams:start -->` and `<!-- diagrams:end -->` (a heading and an embedded image per figure) and between `<!-- files:start -->` and `<!-- files:end -->` (the table of one-class files).

The diagrams show class structure and nothing else. Never put credentials, personal data or scraped content in the structure document, since it all ends up in them.

### How the figures are laid out

- One figure per group. A group is a folder of one-class files (`scrapelab/core/sources`), or a single file that holds a family of classes (`errors.py`, `models.py`).
- A base class sits on the left with its subclasses in the columns beside it, joined by inheritance lines ending in a hollow triangle at the base. Abstract classes have a tinted header and an italic name.
- Classes that neither are nor have a base in the figure follow below, three to a row.
- Each box has the kind in small capitals, the class name, `extends <Base>` when it has one, then compartments for public attributes (or enum members), public methods with full signatures, and collaborators.
- Collaborators are listed inside the box as `→ Name: verb phrase` instead of drawn as lines. Lines between boxes in different figures cannot be drawn, and lines criss-crossing a full figure cannot be read.
- Private members stay off the diagrams; they are implementation, and they would bury the design.

Keep a group to about fifteen classes. When a folder grows past that, split it into sub-folders by responsibility; the figures follow the folders.

### Drawing by hand

For a small project (a handful of classes) or a figure the script cannot produce, such as a sequence of calls, draw an SVG by hand and save it in `docs/` next to the structure document, not in `docs/diagrams/`. Use the same conventions: most abstract at the top or left, labelled arrows ("fetches with", "creates"), one accent colour for what changed. Link it from the structure document.

## Keeping the three in step

The structure document, the diagrams and the code describe the same design. After implementing, check that:

- every class in the code has an entry under "Classes" (and therefore a box);
- every public method signature in the entry matches the code character for character;
- every file has a row under "Files";
- every `Final` limit is in "Declared limits" with its current value;
- the script has been rerun, so the dashed borders, the embedded figures and the file table are current.

If the implementation departed from the design, that is fine, but fix the document and redraw before reporting, and tell the user what moved and why.

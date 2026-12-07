# Project structure

## Purpose

<Two or three sentences: what the program does, what it reads, what it produces.>

## Diagram

The diagrams are local files in [`diagrams/`](diagrams/), drawn by `build_diagram.py` from the "Classes" section below. Open [`diagrams/index.html`](diagrams/index.html) in a browser for the whole design on one page. The block below is generated; do not edit it by hand.

<!-- diagrams:start -->
<!-- diagrams:end -->

## Folder layout

```text
project-final/
├── docs/
│   ├── structure.md        this document
│   └── diagrams/           generated: index.html and one .svg per figure
├── main.py                 <note>
├── <package>/
│   ├── __init__.py
│   └── <file>.py           <note>
└── tests/
    └── test_<file>.py      <note>
```

## Files

| File | Classes | Purpose |
| --- | --- | --- |
| `main.py` | - | Builds the objects, wires them together and runs them. |
| `<package>/errors.py` | `<BaseError>` and its subclasses | <What this file is for.> |

Files that hold one class, written by `build_diagram.py` from the "Classes" section:

<!-- files:start -->
<!-- files:end -->

## Classes

### `<ClassName>`

- **Kind:** <abstract base class | concrete class | dataclass | enum | exception>
- **Inherits from:** `<Base>` or nothing
- **File:** `<package>/<file>.py`
- **Responsibility:** <One sentence.>
- **Works with:** `<Collaborator>` (<verb phrase: what it uses it for>); `<Another>` (<verb phrase>)
- **Public methods:**
  - `<method>(<parameters>) -> <return type>`: <what it does>
- **Public attributes:**
  - `<name>: <type>`: <what it means>
- **Members:** `<FIRST>`, `<SECOND>`

Keep the labels exactly as written (`Kind`, `Inherits from`, `File`, `Responsibility`, `Works with`, `Public methods`, `Public attributes`, `Members`); the diagram is drawn from them. Leave out the lines that do not apply. `Kind` is one of: abstract base class, concrete class, dataclass, enum, exception.

## Data flow

1. `main()` creates <objects> and calls `<Class>.<method>()`.
2. <Next step.>
3. <Final step and the output it leaves behind.>

## Declared limits

| Constant | Value | Declared in | Why this value |
| --- | --- | --- | --- |
| `MAX_PAGES` | 50 | `<package>/<file>.py` | <Reason.> |
| `REQUEST_TIMEOUT_SECONDS` | 10.0 | `<package>/<file>.py` | <Reason.> |

## How to run

```sh
uv run python main.py
uv run python .claude/skills/coding-standards/scripts/check_style.py .
uv run python .claude/skills/coding-standards/scripts/build_diagram.py . --title "<Project> Class Diagram"
```

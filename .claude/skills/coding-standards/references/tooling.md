# Optional: ruff and mypy

The bundled checker is enough to enforce these standards. `ruff` and `mypy` add a second opinion: `ruff` catches general lint and formatting problems, and `mypy --strict` proves the type declarations are consistent with each other, which the bundled checker cannot do.

Neither is installed in this repository by default. Adding them edits the project's `pyproject.toml`, so ask the user first. To add them:

```sh
uv add --dev ruff mypy
```

## Configuration

Add to the project's `pyproject.toml`. This configuration was run against `scripts/check_style.py` and `references/example_scraper.py`, and both pass.

```toml
[tool.ruff]
line-length = 100
target-version = "py311"

[tool.ruff.lint]
select = ["E", "F", "W", "I", "N", "D", "UP", "B", "S", "ANN", "C90", "BLE", "RET", "SIM"]
ignore = [
    "D100",  # module docstring: files start with code in this project
    "D104",  # package docstring: same rule for __init__.py
    "S101",  # assert is allowed for internal invariants and in tests
]

[tool.ruff.lint.pydocstyle]
convention = "google"

[tool.ruff.lint.mccabe]
max-complexity = 10

[tool.mypy]
strict = true
python_version = "3.11"
```

What the rule groups cover: `D` is docstrings in Google style, `ANN` is type annotations, `S` is security (including requests without a timeout), `BLE` is blind `except`, `C90` is complexity, `B` is common bugs, `I` is import order, `N` is naming, `UP`, `RET` and `SIM` are modernisation and simplification.

## Running

From the project folder:

```sh
uv run ruff check .
uv run mypy scrapelab tests main.py
```

Both must report no findings. Do not silence a finding with `# noqa` or `# type: ignore` unless the line also says which code and why.

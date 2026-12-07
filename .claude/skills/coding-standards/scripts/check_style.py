import argparse
import ast
import re
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Final

MAX_FUNCTION_LINES: Final[int] = 60
MAX_NESTING_DEPTH: Final[int] = 3
MAX_FILES: Final[int] = 2000
EXIT_CLEAN: Final[int] = 0
EXIT_VIOLATIONS: Final[int] = 1
EXIT_USAGE: Final[int] = 2
ALLOWED_MODULE_FUNCTIONS: Final[frozenset[str]] = frozenset({"main"})
FORBIDDEN_CALLS: Final[frozenset[str]] = frozenset(
    {"eval", "exec", "compile", "__import__", "setattr", "delattr", "globals", "locals", "vars"}
)
HTTP_VERBS: Final[frozenset[str]] = frozenset(
    {"get", "post", "put", "patch", "delete", "head", "request"}
)
BROAD_EXCEPTIONS: Final[frozenset[str]] = frozenset({"Exception", "BaseException"})
NO_VALUE_ANNOTATIONS: Final[frozenset[str]] = frozenset({"None", "NoReturn", "Never"})
TYPING_FACTORIES: Final[frozenset[str]] = frozenset(
    {"TypeVar", "ParamSpec", "TypeVarTuple", "NewType"}
)
SKIPPED_DIRECTORIES: Final[frozenset[str]] = frozenset(
    {".venv", "venv", "__pycache__", ".git", ".claude", "build", "dist", "node_modules"}
)
PRAGMA_PREFIXES: Final[tuple[str, ...]] = (
    "#!", "# -*-", "# ruff:", "# mypy:", "# type:", "# noqa", "# pylint:", "# pyright:"
)
FUNCTION_TYPES: Final = (ast.FunctionDef, ast.AsyncFunctionDef)
PASSIVE_STATEMENTS: Final = (
    ast.Import, ast.ImportFrom, ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef
)
CONTROL_TYPES: Final = (
    ast.If, ast.For, ast.AsyncFor, ast.While, ast.Try, ast.Match
)
SECTION_PATTERN: Final[re.Pattern[str]] = re.compile(
    r"^(Args|Arguments|Returns|Yields|Raises|Attributes|Note|Notes|Example|Examples|Todo):\s*$"
)
ARGUMENT_PATTERN: Final[re.Pattern[str]] = re.compile(r"^\*{0,2}(\w+)\s*(\([^)]*\))?:")

FunctionNode = ast.FunctionDef | ast.AsyncFunctionDef


class UsageError(Exception):
    """Raised when the command line names something that cannot be checked."""


@dataclass(frozen=True, slots=True)
class Violation:
    """One broken rule at one location.

    Attributes:
        line: 1-based line number the finding points at.
        rule: Short rule identifier such as ``SAFE001``.
        message: Explanation of the problem and the expected fix.
    """

    line: int
    rule: str
    message: str

    def __post_init__(self) -> None:
        """Reject findings that could not be reported meaningfully."""
        if self.line < 1:
            raise ValueError(f"line must be 1 or greater, got {self.line}")
        if not self.rule or not self.message:
            raise ValueError("rule and message must not be empty")


@dataclass(frozen=True, slots=True)
class FileReport:
    """Everything the checker learned about one file.

    Attributes:
        path: File that was checked.
        violations: Findings ordered by line number.
        function_count: Number of functions and methods defined in the file.
        check_count: Number of explicit ``raise`` and ``assert`` statements in the file.
    """

    path: Path
    violations: tuple[Violation, ...]
    function_count: int
    check_count: int


class NameResolver:
    """Reads the rightmost identifier out of name-like expressions."""

    @staticmethod
    def terminal(node: ast.AST | None) -> str:
        """Return the last identifier of a dotted name.

        Args:
            node: Expression such as ``requests``, ``self._session`` or ``pytest.fixture()``.

        Returns:
            The rightmost identifier, or an empty string when the expression is not name-like.
        """
        if isinstance(node, ast.Call):
            node = node.func
        if isinstance(node, ast.Name):
            return node.id
        if isinstance(node, ast.Attribute):
            return node.attr
        return ""


class GoogleDocstring:
    """Read-only view of the sections inside a Google-style docstring.

    Attributes:
        summary: First line of the docstring without surrounding whitespace.
        is_well_formed: Whether the summary line follows the convention.
    """

    def __init__(self, text: str) -> None:
        """Split a docstring into lines.

        Args:
            text: Docstring with its indentation already removed.
        """
        self._lines: Final[tuple[str, ...]] = tuple(text.splitlines())

    @property
    def summary(self) -> str:
        """First line of the docstring without surrounding whitespace."""
        return self._lines[0].strip() if self._lines else ""

    @property
    def is_well_formed(self) -> bool:
        """Whether the summary ends with a period and is followed by a blank line."""
        if not self.summary.endswith("."):
            return False
        return len(self._lines) < 2 or not self._lines[1].strip()

    def has_section(self, name: str) -> bool:
        """Tell whether a section header is present.

        Args:
            name: Section name without the colon, such as ``Returns``.

        Returns:
            True when a line consists of exactly that header.
        """
        return any(line.rstrip() == f"{name}:" for line in self._lines)

    def documented_entries(self, section: str) -> frozenset[str]:
        """List the names described in a section such as ``Args`` or ``Attributes``.

        Args:
            section: Section name without the colon.

        Returns:
            Every name that has its own entry in that section, without leading asterisks.
        """
        names: set[str] = set()
        inside = False
        entry_indent = -1
        for line in self._lines:
            if SECTION_PATTERN.match(line):
                inside = line.rstrip() == f"{section}:"
                entry_indent = -1
                continue
            indent = len(line) - len(line.lstrip())
            if not inside or not line.strip() or indent == 0:
                inside = inside and indent != 0
                continue
            entry_indent = indent if entry_indent < 0 else entry_indent
            match = ARGUMENT_PATTERN.match(line.strip())
            if match and indent == entry_indent:
                names.add(match.group(1))
        return frozenset(names)


class FunctionFacts:
    """Derived facts about one function or method definition.

    Attributes:
        node: The underlying syntax tree node.
        owner: Name of the enclosing class, or None for a module-level function.
        is_nested: Whether the function is defined inside another function.
    """

    def __init__(self, node: FunctionNode, owner: str | None, is_nested: bool) -> None:
        """Wrap a function definition.

        Args:
            node: Function or method definition taken from a parsed module.
            owner: Name of the enclosing class, or None for a module-level function.
            is_nested: Whether the function is defined inside another function.
        """
        self.node: Final[FunctionNode] = node
        self.owner: Final[str | None] = owner
        self.is_nested: Final[bool] = is_nested

    @property
    def name(self) -> str:
        """Name the function was defined with."""
        return self.node.name

    @property
    def needs_full_docstring(self) -> bool:
        """Whether Args, Returns and Raises sections are expected."""
        if self.name == "__init__":
            return True
        owner_is_private = (self.owner or "").startswith("_")
        is_private = self.name.startswith("_") or owner_is_private
        return not is_private and not self.name.startswith("test_")

    @property
    def decorator_names(self) -> frozenset[str]:
        """Rightmost identifiers of every decorator applied to the function."""
        return frozenset(NameResolver.terminal(item) for item in self.node.decorator_list)

    @property
    def parameters(self) -> tuple[ast.arg, ...]:
        """Every parameter except ``self`` and ``cls``."""
        spec = self.node.args
        found = [*spec.posonlyargs, *spec.args, *spec.kwonlyargs]
        found.extend(extra for extra in (spec.vararg, spec.kwarg) if extra is not None)
        return tuple(item for item in found if item.arg not in ("self", "cls"))

    @property
    def docstring(self) -> GoogleDocstring | None:
        """Parsed docstring, or None when the function has none."""
        text = ast.get_docstring(self.node, clean=True)
        return GoogleDocstring(text) if text else None

    @property
    def code_lines(self) -> int:
        """Number of source lines the function spans, not counting its docstring."""
        total = (self.node.end_lineno or self.node.lineno) - self.node.lineno + 1
        first = self.node.body[0]
        if ast.get_docstring(self.node) is not None:
            total -= (first.end_lineno or first.lineno) - first.lineno + 1
        return total

    @property
    def yields(self) -> bool:
        """Whether the function is a generator."""
        return any(isinstance(item, (ast.Yield, ast.YieldFrom)) for item in ast.walk(self.node))

    @property
    def returns_value(self) -> bool:
        """Whether callers receive something other than None."""
        annotation = self.node.returns
        if annotation is not None:
            return ast.unparse(annotation) not in NO_VALUE_ANNOTATIONS
        returns = [item for item in ast.walk(self.node) if isinstance(item, ast.Return)]
        return any(item.value is not None for item in returns)

    @property
    def raises(self) -> bool:
        """Whether the body raises a new exception itself."""
        raised = [item.exc for item in ast.walk(self.node) if isinstance(item, ast.Raise)]
        names = {NameResolver.terminal(item) for item in raised if item is not None}
        return bool(names - {"NotImplementedError"})


class DocstringRules:
    """Checks the documentation rules: no file header, Google style everywhere else."""

    def check_module(self, tree: ast.Module, source: str) -> list[Violation]:
        """Check how a file begins.

        Args:
            tree: Parsed module.
            source: Raw text of the same module.

        Returns:
            Findings about a module docstring or a comment banner at the top of the file.
        """
        violations: list[Violation] = []
        if ast.get_docstring(tree) is not None:
            message = "file starts with a module docstring; start with the imports instead"
            violations.append(Violation(1, "DOC001", message))
        stripped = [line.strip() for line in source.splitlines()]
        first = next((line for line in stripped if line), "")
        if first.startswith("#") and not first.startswith(PRAGMA_PREFIXES):
            message = "file starts with a comment banner; start with the imports instead"
            violations.append(Violation(1, "DOC002", message))
        return violations

    def check_class(self, node: ast.ClassDef) -> list[Violation]:
        """Check that a class is documented.

        Args:
            node: Class definition to inspect.

        Returns:
            Findings about a missing docstring, a malformed summary or undocumented attributes.
        """
        text = ast.get_docstring(node, clean=True)
        if not text:
            return [Violation(node.lineno, "DOC003", f"class {node.name} has no docstring")]
        docstring = GoogleDocstring(text)
        violations: list[Violation] = []
        if not docstring.is_well_formed:
            message = f"class {node.name}: summary must be one line ending with a period"
            violations.append(Violation(node.lineno, "DOC005", message))
        described = docstring.documented_entries("Attributes")
        missing = sorted(self._public_attributes(node) - described)
        if missing:
            names = ", ".join(missing)
            message = f"class {node.name}: Attributes section does not describe {names}"
            violations.append(Violation(node.lineno, "DOC009", message))
        return violations

    def check_function(self, facts: FunctionFacts) -> list[Violation]:
        """Check that a function or method is documented in Google style.

        Args:
            facts: Function to inspect.

        Returns:
            Findings about a missing docstring, a malformed summary or missing sections.
        """
        line = facts.node.lineno
        docstring = facts.docstring
        if docstring is None:
            return [Violation(line, "DOC004", f"{facts.name} has no docstring")]
        violations: list[Violation] = []
        if not docstring.is_well_formed:
            message = f"{facts.name}: summary must be one line ending with a period"
            violations.append(Violation(line, "DOC005", message))
        if facts.needs_full_docstring:
            violations.extend(self._check_sections(facts, docstring))
        return violations

    def _check_sections(self, facts: FunctionFacts, docstring: GoogleDocstring) -> list[Violation]:
        """Check the Args, Returns, Yields and Raises sections of a public function."""
        line = facts.node.lineno
        violations: list[Violation] = []
        expected = {item.arg for item in facts.parameters}
        missing = sorted(expected - docstring.documented_entries("Args"))
        if missing:
            message = f"{facts.name}: Args section does not describe {', '.join(missing)}"
            violations.append(Violation(line, "DOC006", message))
        is_property = bool(facts.decorator_names & {"property", "cached_property", "setter"})
        wanted = "Yields" if facts.yields else "Returns"
        if facts.returns_value and not is_property and not docstring.has_section(wanted):
            message = f"{facts.name}: docstring needs a {wanted} section"
            violations.append(Violation(line, "DOC007", message))
        if facts.raises and not docstring.has_section("Raises"):
            message = f"{facts.name}: docstring needs a Raises section"
            violations.append(Violation(line, "DOC008", message))
        return violations

    def _public_attributes(self, node: ast.ClassDef) -> set[str]:
        """Collect the public attributes a class declares in its body or in ``__init__``."""
        names = {
            item.target.id for item in node.body
            if isinstance(item, ast.AnnAssign) and isinstance(item.target, ast.Name)
        }
        initializers = [
            item for item in node.body
            if isinstance(item, FUNCTION_TYPES) and item.name == "__init__"
        ]
        for initializer in initializers:
            names.update(self._instance_attributes(initializer))
        return {name for name in names if not name.startswith("_")}

    def _instance_attributes(self, initializer: FunctionNode) -> set[str]:
        """Collect every ``self.<name>`` an initializer assigns to."""
        names: set[str] = set()
        for statement in ast.walk(initializer):
            targets: list[ast.expr] = []
            if isinstance(statement, ast.Assign):
                targets = statement.targets
            elif isinstance(statement, ast.AnnAssign):
                targets = [statement.target]
            names.update(
                item.attr for item in targets
                if isinstance(item, ast.Attribute) and NameResolver.terminal(item.value) == "self"
            )
        return names


class StructureRules:
    """Checks the object-oriented layout and the type declarations."""

    def check_module(self, tree: ast.Module) -> list[Violation]:
        """Check that a module only holds imports, constants, classes and an entry point.

        Args:
            tree: Parsed module.

        Returns:
            Findings about loose code or undeclared state at module level.
        """
        violations: list[Violation] = []
        for statement in tree.body:
            violations.extend(self._check_statement(statement))
        return violations

    def check_function(self, facts: FunctionFacts) -> list[Violation]:
        """Check where a function lives and whether its signature is fully typed.

        Args:
            facts: Function to inspect.

        Returns:
            Findings about loose functions, nested functions and missing annotations.
        """
        line = facts.node.lineno
        if facts.is_nested:
            message = f"{facts.name} is nested in another function; make it a private method"
            return [Violation(line, "OOP002", message)]
        violations: list[Violation] = []
        is_fixture = "fixture" in facts.decorator_names
        if facts.owner is None and facts.name not in ALLOWED_MODULE_FUNCTIONS and not is_fixture:
            message = f"{facts.name} is a module-level function; move it into a class"
            violations.append(Violation(line, "OOP001", message))
        untyped = sorted(item.arg for item in facts.parameters if item.annotation is None)
        if untyped:
            message = f"{facts.name}: parameters without a type: {', '.join(untyped)}"
            violations.append(Violation(line, "TYP001", message))
        if facts.node.returns is None:
            message = f"{facts.name}: return type is not declared"
            violations.append(Violation(line, "TYP002", message))
        return violations

    def _check_statement(self, statement: ast.stmt) -> list[Violation]:
        """Check one top-level statement of a module."""
        if isinstance(statement, PASSIVE_STATEMENTS):
            return []
        if isinstance(statement, ast.Expr) and isinstance(statement.value, ast.Constant):
            return []
        if isinstance(statement, ast.If) and self._is_guard(statement):
            return []
        if isinstance(statement, (ast.Assign, ast.AnnAssign)):
            return self._check_constant(statement)
        message = "executable code at module level; move it into a class or main()"
        return [Violation(statement.lineno, "OOP003", message)]

    def _is_guard(self, statement: ast.If) -> bool:
        """Tell whether an ``if`` is the entry-point guard or a TYPE_CHECKING block."""
        test = statement.test
        if isinstance(test, ast.Compare):
            return NameResolver.terminal(test.left) == "__name__"
        return NameResolver.terminal(test) == "TYPE_CHECKING"

    def _check_constant(self, statement: ast.Assign | ast.AnnAssign) -> list[Violation]:
        """Check that a module-level assignment declares a Final constant or a type alias."""
        targets = statement.targets if isinstance(statement, ast.Assign) else [statement.target]
        names = [item.id for item in targets if isinstance(item, ast.Name)]
        annotation = ""
        if isinstance(statement, ast.AnnAssign):
            annotation = ast.unparse(statement.annotation)
        is_alias = "TypeAlias" in annotation or (
            not annotation and all(name[:1].isupper() and not name.isupper() for name in names)
        )
        is_factory = NameResolver.terminal(statement.value) in TYPING_FACTORIES
        is_dunder = all(name.startswith("__") for name in names)
        is_constant = "Final" in annotation and all(name.isupper() for name in names)
        if names and (is_alias or is_factory or is_dunder or is_constant):
            return []
        message = "module-level state must be an UPPER_CASE constant annotated with Final"
        return [Violation(statement.lineno, "OOP004", message)]


class SafetyRules:
    """Checks the NASA Power of Ten rules that can be read off the syntax tree."""

    def check_module(self, tree: ast.Module) -> list[Violation]:
        """Check every statement of a module for unsafe constructs.

        Args:
            tree: Parsed module.

        Returns:
            Findings about scope, dynamic code, imports, error handling and loops.
        """
        violations: list[Violation] = []
        allowed_imports = self._top_level_imports(tree)
        for node in ast.walk(tree):
            violations.extend(self._check_flow(node))
            violations.extend(self._check_import(node, allowed_imports))
            if isinstance(node, ast.Call):
                violations.extend(self._check_call(node))
        return violations

    def check_function(self, facts: FunctionFacts) -> list[Violation]:
        """Check one function for recursion, size, nesting and shared defaults.

        Args:
            facts: Function to inspect.

        Returns:
            Findings about the shape of the function.
        """
        line = facts.node.lineno
        violations: list[Violation] = []
        calls = [item for item in ast.walk(facts.node) if isinstance(item, ast.Call)]
        if any(self._is_self_call(call, facts) for call in calls):
            message = f"{facts.name} calls itself; replace the recursion with a bounded loop"
            violations.append(Violation(line, "SAFE001", message))
        if facts.code_lines > MAX_FUNCTION_LINES:
            message = f"{facts.name} is {facts.code_lines} lines; the limit is {MAX_FUNCTION_LINES}"
            violations.append(Violation(line, "SAFE003", message))
        depth = self._nesting_depth(facts.node)
        if depth > MAX_NESTING_DEPTH:
            message = f"{facts.name} nests {depth} levels deep; the limit is {MAX_NESTING_DEPTH}"
            violations.append(Violation(line, "SAFE004", message))
        defaults = [*facts.node.args.defaults, *facts.node.args.kw_defaults]
        if any(self._is_mutable(item) for item in defaults):
            message = f"{facts.name} has a mutable default argument; default to None or a tuple"
            violations.append(Violation(line, "SAFE010", message))
        return violations

    def _top_level_imports(self, tree: ast.Module) -> frozenset[int]:
        """Collect the identities of imports that sit at the top of the module."""
        allowed = [item for item in tree.body if isinstance(item, (ast.Import, ast.ImportFrom))]
        guards = [item for item in tree.body if isinstance(item, ast.If)]
        for guard in guards:
            allowed.extend(
                item for item in guard.body if isinstance(item, (ast.Import, ast.ImportFrom))
            )
        return frozenset(id(item) for item in allowed)

    def _check_flow(self, node: ast.AST) -> list[Violation]:
        """Check scope statements, loops and exception handlers."""
        line = max(1, getattr(node, "lineno", 1))
        if isinstance(node, (ast.Global, ast.Nonlocal)):
            message = "global/nonlocal widens scope; keep state on the instance"
            return [Violation(line, "SAFE005", message)]
        if isinstance(node, ast.While) and isinstance(node.test, ast.Constant):
            message = "unbounded loop; iterate over range(<DECLARED_LIMIT>) instead"
            return [Violation(line, "SAFE002", message)]
        if not isinstance(node, ast.ExceptHandler):
            return []
        if node.type is None:
            return [Violation(line, "SAFE009", "bare except; name the exception you expect")]
        silent = all(isinstance(item, ast.Pass) or self._is_ellipsis(item) for item in node.body)
        skipped = all(isinstance(item, ast.Continue) for item in node.body)
        broad = NameResolver.terminal(node.type) in BROAD_EXCEPTIONS
        if silent or (broad and skipped):
            message = "exception is swallowed; handle it, log it or re-raise it"
            return [Violation(line, "SAFE009", message)]
        return []

    def _check_import(self, node: ast.AST, allowed: frozenset[int]) -> list[Violation]:
        """Check that imports are explicit and sit at the top of the module."""
        if not isinstance(node, (ast.Import, ast.ImportFrom)):
            return []
        violations: list[Violation] = []
        if any(alias.name == "*" for alias in node.names):
            message = "star import hides where names come from; import them explicitly"
            violations.append(Violation(node.lineno, "SAFE007", message))
        if id(node) not in allowed:
            message = "import inside a function or block; move it to the top of the file"
            violations.append(Violation(node.lineno, "SAFE008", message))
        return violations

    def _check_call(self, call: ast.Call) -> list[Violation]:
        """Check one call for dynamic code, missing timeouts and disabled protections."""
        violations: list[Violation] = []
        target = call.func
        if isinstance(target, ast.Name) and target.id in FORBIDDEN_CALLS:
            message = f"{target.id}() makes the code unanalysable; use explicit code instead"
            violations.append(Violation(call.lineno, "SAFE006", message))
        keywords = {item.arg: item.value for item in call.keywords}
        if self._is_http_call(target) and "timeout" not in keywords and None not in keywords:
            message = "HTTP call without timeout=; pass a declared timeout constant"
            violations.append(Violation(call.lineno, "SAFE011", message))
        for name, unsafe in (("verify", False), ("shell", True)):
            value = keywords.get(name)
            if isinstance(value, ast.Constant) and value.value is unsafe:
                message = f"{name}={unsafe} switches off a protection; remove it"
                violations.append(Violation(call.lineno, "SAFE012", message))
        return violations

    def _is_http_call(self, target: ast.expr) -> bool:
        """Tell whether a call target looks like ``requests.get`` or ``session.get``."""
        if not isinstance(target, ast.Attribute) or target.attr not in HTTP_VERBS:
            return False
        receiver = NameResolver.terminal(target.value).lower()
        return receiver == "requests" or "session" in receiver

    def _is_self_call(self, call: ast.Call, facts: FunctionFacts) -> bool:
        """Tell whether a call inside a function targets that same function."""
        target = call.func
        if isinstance(target, ast.Name):
            return facts.owner is None and target.id == facts.name
        if isinstance(target, ast.Attribute) and isinstance(target.value, ast.Name):
            on_owner = target.value.id in ("self", "cls", facts.owner)
            return facts.owner is not None and on_owner and target.attr == facts.name
        return False

    def _nesting_depth(self, function: FunctionNode) -> int:
        """Measure how many control blocks are stacked inside each other."""
        depths: dict[ast.AST, int] = {function: 0}
        for parent in ast.walk(function):
            for child in ast.iter_child_nodes(parent):
                is_elif = isinstance(parent, ast.If) and parent.orelse == [child]
                opens_block = isinstance(child, CONTROL_TYPES) and not is_elif
                depths[child] = depths[parent] + (1 if opens_block else 0)
        return max(depths.values())

    def _is_mutable(self, default: ast.expr | None) -> bool:
        """Tell whether a default value is a list, dict or set shared between calls."""
        if isinstance(default, (ast.List, ast.Dict, ast.Set)):
            return True
        is_call = isinstance(default, ast.Call)
        return is_call and NameResolver.terminal(default) in ("list", "dict", "set")

    def _is_ellipsis(self, statement: ast.stmt) -> bool:
        """Tell whether a statement is a lone ``...`` placeholder."""
        if not isinstance(statement, ast.Expr) or not isinstance(statement.value, ast.Constant):
            return False
        return statement.value.value is Ellipsis


class FileChecker:
    """Applies every rule set to one Python file."""

    def __init__(
        self, docstrings: DocstringRules, structure: StructureRules, safety: SafetyRules
    ) -> None:
        """Create a checker from its rule sets.

        Args:
            docstrings: Rules about documentation.
            structure: Rules about object-oriented layout and typing.
            safety: Rules derived from the NASA Power of Ten.
        """
        self._docstrings: Final[DocstringRules] = docstrings
        self._structure: Final[StructureRules] = structure
        self._safety: Final[SafetyRules] = safety

    def check(self, path: Path) -> FileReport:
        """Check one file against every rule.

        Args:
            path: Python source file to read.

        Returns:
            The findings for that file; a file that cannot be parsed yields one PARSE finding.
        """
        try:
            source = path.read_text(encoding="utf-8-sig")
            tree = ast.parse(source, filename=str(path))
        except (OSError, ValueError, SyntaxError) as error:
            return FileReport(path, (Violation(1, "PARSE", f"cannot check file: {error}"),), 0, 0)
        functions = self._collect_functions(tree)
        violations = self._docstrings.check_module(tree, source)
        violations.extend(self._structure.check_module(tree))
        violations.extend(self._safety.check_module(tree))
        for node in ast.walk(tree):
            if isinstance(node, ast.ClassDef):
                violations.extend(self._docstrings.check_class(node))
        for facts in functions:
            violations.extend(self._structure.check_function(facts))
            if not facts.is_nested:
                violations.extend(self._docstrings.check_function(facts))
                violations.extend(self._safety.check_function(facts))
        checks = [item for item in ast.walk(tree) if isinstance(item, (ast.Raise, ast.Assert))]
        ordered = tuple(sorted(violations, key=lambda item: (item.line, item.rule)))
        return FileReport(path, ordered, len(functions), len(checks))

    def _collect_functions(self, tree: ast.Module) -> list[FunctionFacts]:
        """Find every function in a module together with the class that owns it."""
        found = [
            FunctionFacts(item, None, False) for item in tree.body
            if isinstance(item, FUNCTION_TYPES)
        ]
        classes = [item for item in ast.walk(tree) if isinstance(item, ast.ClassDef)]
        for owner in classes:
            found.extend(
                FunctionFacts(item, owner.name, False) for item in owner.body
                if isinstance(item, FUNCTION_TYPES)
            )
        known = {id(facts.node) for facts in found}
        found.extend(
            FunctionFacts(item, None, True) for item in ast.walk(tree)
            if isinstance(item, FUNCTION_TYPES) and id(item) not in known
        )
        return found


class StyleChecker:
    """Command-line front end: finds the files, checks them and prints a report."""

    def __init__(self, file_checker: FileChecker) -> None:
        """Create the front end.

        Args:
            file_checker: Checker applied to every file that is found.
        """
        self._file_checker: Final[FileChecker] = file_checker

    def run(self, arguments: list[str]) -> int:
        """Check the files named on the command line.

        Args:
            arguments: Command-line arguments without the program name.

        Returns:
            0 when every file is clean, 1 when violations were found, 2 on bad usage.
        """
        parser = argparse.ArgumentParser(description="Check Python files against the standards.")
        parser.add_argument("paths", nargs="+", type=Path, help="files or folders to check")
        roots: list[Path] = parser.parse_args(arguments).paths
        try:
            files = self._collect_files(roots)
        except UsageError as error:
            print(f"error: {error}", file=sys.stderr)
            return EXIT_USAGE
        reports = [self._file_checker.check(path) for path in files]
        self._print_report(reports)
        has_violations = any(report.violations for report in reports)
        return EXIT_VIOLATIONS if has_violations else EXIT_CLEAN

    def _collect_files(self, roots: list[Path]) -> list[Path]:
        """Expand the given files and folders into a bounded list of Python files."""
        files: list[Path] = []
        for root in roots:
            if not root.exists():
                raise UsageError(f"no such file or folder: {root}")
            candidates = sorted(root.rglob("*.py")) if root.is_dir() else [root]
            files.extend(
                item for item in candidates
                if root.is_file() or not SKIPPED_DIRECTORIES & set(item.relative_to(root).parts)
            )
        if len(files) > MAX_FILES:
            raise UsageError(f"{len(files)} files found; the limit is {MAX_FILES}")
        return files

    def _print_report(self, reports: list[FileReport]) -> None:
        """Print one line per violation followed by a summary."""
        for report in reports:
            for violation in report.violations:
                location = f"{report.path.as_posix()}:{violation.line}"
                print(f"{location}: {violation.rule} {violation.message}")
        total = sum(len(report.violations) for report in reports)
        functions = sum(report.function_count for report in reports)
        checks = sum(report.check_count for report in reports)
        print(
            f"{len(reports)} files, {functions} functions, "
            f"{checks} explicit checks (raise/assert), {total} violations"
        )


def main() -> int:
    """Run the checker on the paths given on the command line.

    Returns:
        Process exit status: 0 when clean, 1 when violations were found, 2 on bad usage.
    """
    checker = StyleChecker(FileChecker(DocstringRules(), StructureRules(), SafetyRules()))
    return checker.run(sys.argv[1:])


if __name__ == "__main__":
    sys.exit(main())

"""AST, import-graph, and extension-point analyzer for target Python repositories."""

from __future__ import annotations

import ast
import subprocess
import tomllib
from pathlib import Path

from taskforge.models import ExtensionPoint, ModuleNode, RepoProfile


def _run_git(repo_path: Path, *args: str) -> str:
    proc = subprocess.run(
        ["git", *args],
        cwd=repo_path,
        capture_output=True,
        text=True,
        check=True,
    )
    return proc.stdout.strip()


def _detect_git_tag(repo_path: Path) -> str | None:
    proc = subprocess.run(
        ["git", "describe", "--tags", "--exact-match"],
        cwd=repo_path,
        capture_output=True,
        text=True,
    )
    if proc.returncode == 0:
        return proc.stdout.strip()
    return None


def _base_name(expr: ast.expr) -> str:
    if isinstance(expr, ast.Name):
        return expr.id
    if isinstance(expr, ast.Attribute):
        return f"{_base_name(expr.value)}.{expr.attr}"
    if isinstance(expr, ast.Subscript):
        return _base_name(expr.value)
    return ast.unparse(expr)


def _extract_allowed_imports(repo_path: Path) -> list[str]:
    """Detect repository-level import guard allowlists (e.g. Click's test_imports.py)."""
    test_imports = repo_path / "tests" / "test_imports.py"
    if not test_imports.exists():
        return []
    tree = ast.parse(test_imports.read_text(encoding="utf-8"))
    for node in tree.body:
        if isinstance(node, ast.Assign):
            for target in node.targets:
                if isinstance(target, ast.Name) and target.id == "ALLOWED_IMPORTS":
                    if isinstance(node.value, ast.Set):
                        vals = [
                            elt.value
                            for elt in node.value.elts
                            if isinstance(elt, ast.Constant)
                            and isinstance(elt.value, str)
                        ]
                        return sorted(vals)
    return []


def _parse_module(file_path: Path, src_root: Path, pkg_name: str) -> ModuleNode:
    source = file_path.read_text(encoding="utf-8")
    tree = ast.parse(source)
    rel = file_path.relative_to(src_root)
    parts = list(rel.with_suffix("").parts)
    if parts and parts[-1] == "__init__":
        parts = parts[:-1]
    mod_name = ".".join(parts) if parts else pkg_name

    classes: list[str] = []
    functions: list[str] = []
    methods_by_class: dict[str, list[str]] = {}
    class_bases: dict[str, list[str]] = {}
    internal_imports: set[str] = set()
    external_imports: set[str] = set()

    for node in tree.body:
        if isinstance(node, ast.ClassDef):
            classes.append(node.name)
            class_bases[node.name] = [_base_name(b) for b in node.bases]
            methods_by_class[node.name] = [
                item.name
                for item in node.body
                if isinstance(item, (ast.FunctionDef, ast.AsyncFunctionDef))
            ]
        elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            if node.name not in functions:
                functions.append(node.name)

    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                top = alias.name.split(".")[0]
                if top == pkg_name:
                    internal_imports.add(alias.name)
                else:
                    external_imports.add(top)
        elif isinstance(node, ast.ImportFrom):
            if node.level > 0:
                target = f"{pkg_name}.{node.module}" if node.module else pkg_name
                internal_imports.add(target)
            elif node.module:
                top = node.module.split(".")[0]
                if top == pkg_name:
                    internal_imports.add(node.module)
                else:
                    external_imports.add(top)

    return ModuleNode(
        module_name=mod_name,
        rel_path=str(file_path.relative_to(src_root.parent)),
        line_count=len(source.splitlines()),
        classes=classes,
        functions=functions,
        methods_by_class=methods_by_class,
        internal_imports=sorted(internal_imports),
        external_imports=sorted(external_imports),
        class_bases=class_bases,
    )


def _discover_extension_points(modules: list[ModuleNode]) -> list[ExtensionPoint]:
    """Identify structural extension points directly from AST class hierarchies & hooks."""
    points: list[ExtensionPoint] = []
    by_mod = {m.module_name: m for m in modules}

    core = by_mod.get("click.core")
    if core:
        if "Option" in core.methods_by_class and "parse_args" in core.methods_by_class.get("Command", []):
            points.append(
                ExtensionPoint(
                    name="option-constraint-lifecycle",
                    subsystem="Parameter Validation & Help Metadata",
                    module="click.core",
                    symbol="Option / Command.parse_args",
                    kind="parameter-hook",
                    rationale="Command.parse_args evaluates all Parameter sources via Context.get_parameter_source, enabling declarative cross-option constraints (mutual exclusion & dependency requirements).",
                )
            )
        if "Group" in core.methods_by_class and "resolve_command" in core.methods_by_class["Group"]:
            points.append(
                ExtensionPoint(
                    name="group-command-dispatch",
                    subsystem="Group Command Routing & Completion",
                    module="click.core",
                    symbol="Group.add_command / Group.resolve_command",
                    kind="routing-hook",
                    rationale="Group maintains self.commands and dispatches through get_command/resolve_command/format_commands/shell_complete, enabling first-class command aliases with collision detection.",
                )
            )
        if "Context" in core.methods_by_class and "lookup_default" in core.methods_by_class["Context"]:
            points.append(
                ExtensionPoint(
                    name="context-default-map-loader",
                    subsystem="Context Lifecycle & Config Precedence",
                    module="click.core",
                    symbol="Context.default_map / decorators.option",
                    kind="context-hook",
                    rationale="Context.default_map feeds Parameter.get_default while preserving CLI > envvar > default_map > default precedence, enabling hierarchical JSON/TOML/INI config loading.",
                )
            )
        if "Command" in core.methods_by_class and "to_info_dict" in core.methods_by_class["Command"]:
            points.append(
                ExtensionPoint(
                    name="command-schema-introspection",
                    subsystem="CLI Introspection & Schema Serialization",
                    module="click.core",
                    symbol="Command.to_info_dict / Group.to_info_dict",
                    kind="introspection-hook",
                    rationale="Command and Group already expose structured metadata via to_info_dict, providing an architectural hook for JSON-Schema-aligned CLI schema export and eager --schema output.",
                )
            )

    types_mod = by_mod.get("click.types")
    if types_mod and "ParamType" in types_mod.classes:
        points.append(
            ExtensionPoint(
                name="param-type-hierarchy",
                subsystem="Type System & Shell Completion",
                module="click.types",
                symbol="ParamType / _NumberRangeBase",
                kind="type-plugin",
                rationale="ParamType hierarchy includes DateTime, IntRange, FloatRange, Choice, UUID, Path, and Tuple, but lacks a timedelta-parsing Duration type with bounds, clamping, and completion.",
            )
        )

    testing_mod = by_mod.get("click.testing")
    if testing_mod and "CliRunner" in testing_mod.classes and "Result" in testing_mod.classes:
        points.append(
            ExtensionPoint(
                name="testing-runner-harness",
                subsystem="Testing Harness & Stream Assertions",
                module="click.testing",
                symbol="CliRunner.invoke / Result",
                kind="testing-hook",
                rationale="CliRunner and Result isolate stdout/stderr/exit_code, offering a clean surface for structured JSON parsing, ANSI stripping, fluent assertions, timing, and batch invocations.",
            )
        )

    return points


def symbol_exists_in_repo(repo_path: Path, symbol: str) -> bool:
    """Check via AST whether a class, function, method, or exported attribute exists in src/."""
    src_dir = repo_path / "src"
    if not src_dir.exists():
        src_dir = repo_path

    for py_file in src_dir.rglob("*.py"):
        try:
            tree = ast.parse(py_file.read_text(encoding="utf-8"))
        except SyntaxError:
            continue
        for node in ast.walk(tree):
            if isinstance(node, (ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)):
                if node.name == symbol:
                    return True
            elif isinstance(node, ast.Assign):
                for target in node.targets:
                    if isinstance(target, ast.Name) and target.id == symbol:
                        return True
                    if isinstance(target, ast.Attribute) and target.attr == symbol:
                        return True
            elif isinstance(node, ast.AnnAssign):
                if isinstance(node.target, ast.Name) and node.target.id == symbol:
                    return True
                if isinstance(node.target, ast.Attribute) and node.target.attr == symbol:
                    return True
            elif isinstance(node, ast.arg) and node.arg == symbol:
                return True
    return False


def analyze_repository(
    repo_path: str | Path,
    repo_url: str = "https://github.com/pallets/click",
) -> RepoProfile:
    """Build a complete AST, dependency-graph, and constraint profile of the repository."""
    root = Path(repo_path).resolve()
    commit = _run_git(root, "rev-parse", "HEAD")
    tag = _detect_git_tag(root)

    pyproject_path = root / "pyproject.toml"
    repo_name = root.name
    license_id = "BSD-3-Clause"
    python_requires = ">=3.10"
    if pyproject_path.exists():
        meta = tomllib.loads(pyproject_path.read_text(encoding="utf-8"))
        proj = meta.get("project", {})
        repo_name = proj.get("name", repo_name)
        lic = proj.get("license")
        if isinstance(lic, str):
            license_id = lic
        elif isinstance(lic, dict) and "text" in lic:
            license_id = lic["text"]
        python_requires = proj.get("requires-python", python_requires)

    src_root = root / "src"
    pkg_dir = src_root / repo_name if (src_root / repo_name).is_dir() else src_root
    modules: list[ModuleNode] = []
    edges: set[tuple[str, str]] = set()
    total_loc = 0

    for py_file in sorted(pkg_dir.rglob("*.py")):
        node = _parse_module(py_file, src_root, repo_name)
        modules.append(node)
        total_loc += node.line_count
        for dep in node.internal_imports:
            if dep != node.module_name:
                edges.add((node.module_name, dep))

    tests_dir = root / "tests"
    test_files: list[str] = []
    if tests_dir.is_dir():
        test_files = sorted(
            str(p.relative_to(root))
            for p in tests_dir.rglob("test_*.py")
            if "typing" not in p.parts
        )

    allowed_imports = _extract_allowed_imports(root)
    extension_points = _discover_extension_points(modules)

    return RepoProfile(
        repo_name=f"pallets/{repo_name}" if repo_name == "click" else repo_name,
        repo_url=repo_url,
        local_path=str(root),
        base_commit=commit,
        git_tag=tag,
        license_id=license_id,
        python_requires=python_requires,
        modules=modules,
        dependency_edges=sorted(edges),
        extension_points=extension_points,
        allowed_stdlib_imports=allowed_imports,
        test_files=test_files,
        total_loc=total_loc,
    )

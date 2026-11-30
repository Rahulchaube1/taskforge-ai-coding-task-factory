"""Diff-scoped AST Mutation Testing Engine for adversarial test-suite validation.

Parses ``solution/feature.patch`` to identify the exact lines introduced by the
reference implementation, mutates ONLY those lines at the Python AST level across
multiple mutation operators, runs the independent feature test suite against each
mutant, and reports the empirical mutation kill rate and killing test names.
"""

from __future__ import annotations

import ast
import copy
import os
import re
import subprocess
import sys
import tempfile
import time
from dataclasses import dataclass
from pathlib import Path

from taskforge.models import MutantOutcome, MutationReport, RepoProfile


@dataclass
class _MutantSpec:
    mutant_id: str
    rel_file: str
    line_no: int
    operator: str
    original_snippet: str
    mutated_snippet: str
    mutated_source: str


def _parse_patch_added_lines(patch_text: str) -> dict[str, set[int]]:
    """Return mapping of relative file path -> set of 1-indexed added line numbers."""
    added_by_file: dict[str, set[int]] = {}
    current_file: str | None = None
    cur_new_line = 0
    hunk_re = re.compile(r"^@@ -\d+(?:,\d+)? \+(\d+)(?:,\d+)? @@")

    for line in patch_text.splitlines():
        if line.startswith("+++ b/"):
            current_file = line[6:].strip()
            added_by_file.setdefault(current_file, set())
        elif line.startswith("@@ "):
            m = hunk_re.match(line)
            if m:
                cur_new_line = int(m.group(1))
        elif current_file is not None:
            if line.startswith("+") and not line.startswith("+++"):
                added_by_file[current_file].add(cur_new_line)
                cur_new_line += 1
            elif line.startswith("-") and not line.startswith("---"):
                continue
            elif line.startswith(" "):
                cur_new_line += 1
    return added_by_file


def _is_inside_docstring_or_annotation(node: ast.AST) -> bool:
    return isinstance(node, ast.Constant) and isinstance(node.value, str)


def _generate_mutants_for_file(
    rel_file: str,
    source: str,
    added_lines: set[int],
    max_per_file: int = 24,
) -> list[_MutantSpec]:
    """Generate syntax-valid AST mutants strictly within ``added_lines``."""
    try:
        tree = ast.parse(source)
    except SyntaxError:
        return []

    src_lines = source.splitlines()
    specs: list[_MutantSpec] = []

    # Collect candidate AST sites (indexed path from root via node position)
    compare_flips: dict[type[ast.cmpop], type[ast.cmpop]] = {
        ast.Eq: ast.NotEq,
        ast.NotEq: ast.Eq,
        ast.Lt: ast.GtE,
        ast.LtE: ast.Gt,
        ast.Gt: ast.LtE,
        ast.GtE: ast.Lt,
        ast.In: ast.NotIn,
        ast.NotIn: ast.In,
        ast.Is: ast.IsNot,
        ast.IsNot: ast.Is,
    }
    binop_flips: dict[type[ast.operator], type[ast.operator]] = {
        ast.Add: ast.Sub,
        ast.Sub: ast.Add,
        ast.Mult: ast.Div,
    }

    # Walk nodes with stable ordering; skip type annotations and __repr__
    excluded_lines: set[int] = set()
    for node in ast.walk(tree):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and node.name == "__repr__":
            if node.lineno and node.end_lineno:
                excluded_lines.update(range(node.lineno, node.end_lineno + 1))
        if isinstance(node, ast.arg) and node.annotation is not None:
            if getattr(node.annotation, "lineno", None):
                excluded_lines.add(node.annotation.lineno)

    # Identify candidate mutation targets by (node_index_in_walk, operator_name)
    all_nodes = list(ast.walk(tree))
    candidates: list[tuple[int, int, str]] = []
    seen_line_op: set[tuple[int, str]] = set()

    for idx, node in enumerate(all_nodes):
        lineno = getattr(node, "lineno", None)
        if lineno is None or lineno not in added_lines or lineno in excluded_lines:
            continue
        # Skip lines that are pure signatures, comments, or TypedDict class bodies
        raw_line = src_lines[lineno - 1].strip() if 1 <= lineno <= len(src_lines) else ""
        if not raw_line or raw_line.startswith(("#", "def ", "class ", "@", "import ", "from ")):
            continue

        op_name: str | None = None
        if isinstance(node, ast.Compare) and len(node.ops) == 1 and type(node.ops[0]) in compare_flips:
            op_name = "CompareOpFlip"
        elif isinstance(node, ast.BoolOp) and isinstance(node.op, (ast.And, ast.Or)):
            op_name = "BoolOpFlip"
        elif isinstance(node, ast.UnaryOp) and isinstance(node.op, ast.Not):
            op_name = "UnaryNotDrop"
        elif isinstance(node, ast.BinOp) and type(node.op) in binop_flips:
            op_name = "BinOpFlip"
        elif isinstance(node, ast.If) and not (
            isinstance(node.test, ast.Name) and node.test.id == "__debug__"
        ):
            op_name = "BranchDisable"
        elif isinstance(node, ast.Return) and node.value is not None and not (
            isinstance(node.value, ast.Constant) and node.value.value is None
        ):
            if isinstance(node.value, ast.Constant) and isinstance(node.value.value, bool):
                op_name = "BoolReturnFlip"
            else:
                op_name = "ReturnNone"

        if op_name and (lineno, op_name) not in seen_line_op:
            seen_line_op.add((lineno, op_name))
            candidates.append((idx, lineno, op_name))

    # Spread selection evenly across the file for diverse coverage
    if len(candidates) > max_per_file:
        step = len(candidates) / max_per_file
        candidates = [candidates[int(i * step)] for i in range(max_per_file)]

    for m_idx, (node_idx, lineno, op_name) in enumerate(candidates, start=1):
        mut_tree = copy.deepcopy(tree)
        mut_nodes = list(ast.walk(mut_tree))
        target = mut_nodes[node_idx]
        orig_snippet = ast.unparse(target).splitlines()[0][:100]

        if op_name == "CompareOpFlip" and isinstance(target, ast.Compare):
            target.ops[0] = compare_flips[type(target.ops[0])]()
        elif op_name == "BoolOpFlip" and isinstance(target, ast.BoolOp):
            target.op = ast.Or() if isinstance(target.op, ast.And) else ast.And()
        elif op_name == "UnaryNotDrop" and isinstance(target, ast.UnaryOp):
            # Replace `not x` with `bool(x)` via AST node swap
            inner = target.operand
            target.__class__ = ast.Call  # type: ignore[assignment]
            target.__dict__.clear()
            target.__dict__.update(
                ast.Call(
                    func=ast.Name(id="bool", ctx=ast.Load()),
                    args=[inner],
                    keywords=[],
                ).__dict__
            )
        elif op_name == "BinOpFlip" and isinstance(target, ast.BinOp):
            target.op = binop_flips[type(target.op)]()
        elif op_name == "BranchDisable" and isinstance(target, ast.If):
            target.test = ast.Constant(value=False)
        elif op_name == "BoolReturnFlip" and isinstance(target, ast.Return) and isinstance(target.value, ast.Constant):
            target.value = ast.Constant(value=not bool(target.value.value))
        elif op_name == "ReturnNone" and isinstance(target, ast.Return):
            target.value = ast.Constant(value=None)
        else:
            continue

        ast.fix_missing_locations(mut_tree)
        try:
            mutated_source = ast.unparse(mut_tree)
            ast.parse(mutated_source)
        except Exception:
            continue

        mut_snippet = ast.unparse(target).splitlines()[0][:100]
        specs.append(
            _MutantSpec(
                mutant_id=f"M{m_idx:02d}-{Path(rel_file).stem}-L{lineno}-{op_name}",
                rel_file=rel_file,
                line_no=lineno,
                operator=op_name,
                original_snippet=orig_snippet,
                mutated_snippet=mut_snippet,
                mutated_source=mutated_source,
            )
        )

    return specs


def _extract_killing_test(pytest_output: str) -> str | None:
    for line in pytest_output.splitlines():
        if line.startswith("FAILED "):
            raw = line.split("FAILED ", 1)[1].split(" - ", 1)[0].strip()
            if "::" in raw:
                file_part, node_part = raw.split("::", 1)
                return f"{Path(file_part).name}::{node_part}"
            return raw
    return "pytest-error"


def run_mutation_testing(
    task_dir: str | Path,
    profile: RepoProfile,
    *,
    max_mutants: int = 16,
) -> MutationReport:
    """Run diff-scoped AST mutation testing on a packaged Harbor task."""
    task_path = Path(task_dir).resolve()
    task_id = task_path.name
    patch_text = (task_path / "solution" / "feature.patch").read_text(encoding="utf-8")
    feature_test = task_path / "tests" / "test_feature.py"

    added_by_file = _parse_patch_added_lines(patch_text)

    with tempfile.TemporaryDirectory(prefix=f"taskforge-mut-{task_id}-") as tmp:
        worktree = Path(tmp) / "repo"
        subprocess.run(
            ["git", "clone", "--quiet", profile.local_path, str(worktree)],
            check=True,
            capture_output=True,
        )
        subprocess.run(
            ["git", "checkout", "--quiet", profile.base_commit],
            cwd=worktree,
            check=True,
            capture_output=True,
        )
        subprocess.run(
            ["git", "apply", "--whitespace=nowarn", str(task_path / "solution" / "feature.patch")],
            cwd=worktree,
            check=True,
            capture_output=True,
        )

        # Generate mutants across all patched Python files
        all_specs: list[_MutantSpec] = []
        py_files = [f for f in added_by_file if f.endswith(".py") and added_by_file[f]]
        per_file_cap = max(6, max_mutants // max(1, len(py_files)) + 4)
        for rel_file in py_files:
            file_path = worktree / rel_file
            if not file_path.exists():
                continue
            source = file_path.read_text(encoding="utf-8")
            all_specs.extend(
                _generate_mutants_for_file(
                    rel_file, source, added_by_file[rel_file], max_per_file=per_file_cap
                )
            )

        # Downsample evenly if more than max_mutants
        if len(all_specs) > max_mutants:
            step = len(all_specs) / max_mutants
            all_specs = [all_specs[int(i * step)] for i in range(max_mutants)]

        # Re-number cleanly M01..MN
        for i, spec in enumerate(all_specs, start=1):
            spec.mutant_id = f"M{i:02d}-{Path(spec.rel_file).stem}-L{spec.line_no}-{spec.operator}"

        env = os.environ.copy()
        env["PYTHONPATH"] = str(worktree / "src")
        outcomes: list[MutantOutcome] = []

        for spec in all_specs:
            target_file = worktree / spec.rel_file
            original_content = target_file.read_text(encoding="utf-8")
            t0 = time.perf_counter()
            try:
                target_file.write_text(spec.mutated_source, encoding="utf-8")
                proc = subprocess.run(
                    [
                        sys.executable,
                        "-m",
                        "pytest",
                        str(feature_test),
                        "-x",
                        "-q",
                        "--tb=no",
                        "--no-header",
                    ],
                    cwd=worktree,
                    env=env,
                    capture_output=True,
                    text=True,
                    timeout=12,
                )
                killed = proc.returncode != 0
                killing_test = (
                    _extract_killing_test(proc.stdout + "\n" + proc.stderr)
                    if killed
                    else None
                )
            except subprocess.TimeoutExpired:
                killed = True
                killing_test = "timeout-infinite-loop"
            finally:
                target_file.write_text(original_content, encoding="utf-8")

            outcomes.append(
                MutantOutcome(
                    mutant_id=spec.mutant_id,
                    file_path=spec.rel_file,
                    line_no=spec.line_no,
                    operator=spec.operator,
                    original_snippet=spec.original_snippet,
                    mutated_snippet=spec.mutated_snippet,
                    killed=killed,
                    killing_test=killing_test,
                    duration_sec=round(time.perf_counter() - t0, 3),
                )
            )

    total = len(outcomes)
    killed_count = sum(1 for o in outcomes if o.killed)
    survived_count = total - killed_count
    kill_rate = round((killed_count / total) * 100.0, 2) if total > 0 else 0.0

    return MutationReport(
        task_id=task_id,
        total_mutants=total,
        killed_mutants=killed_count,
        survived_mutants=survived_count,
        kill_rate=kill_rate,
        outcomes=outcomes,
    )

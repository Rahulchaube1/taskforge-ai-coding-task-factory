# Feature Specification: Structured CliRunner Batch Invocation, Timing & Fluent Result Assertions

- **Repository:** `pallets/click` (`https://github.com/pallets/click`)
- **Base Commit:** `cf19179e8e2fd54c601378cec9e0d21bb12b6fb1` (tag `8.5.1`)
- **Working Directory:** `/app`
- **Subsystem:** Testing Harness & Stream Assertions
- **Difficulty:** Medium

---

## Problem Statement

`click.testing.CliRunner` and `Result` capture stdout, stderr, and exit codes, but test suites exercising real-world CLIs repeatedly write boilerplate to strip ANSI escape sequences, parse JSON output, assert exit codes with rich failure diagnostics, inspect invocation timing/arguments, and execute multi-step CLI workflows.

Enhance `click.testing.Result` and `click.testing.CliRunner` with structured inspection, fluent assertions, timing/argv capture, and batch invocation.

## Public API & Signatures

### 1. `Result` Enhancements (`src/click/testing.py`)

Extend `Result.__init__` with two optional keyword arguments (preserving 100% backward compatibility for callers passing existing positional/keyword arguments):

```python
duration_ms: float = 0.0
argv: tuple[str, ...] = ()
```

Store `self.duration_ms: float` and `self.argv: tuple[str, ...]`.
In `CliRunner.invoke(...)`, measure wall-clock execution duration using `time.perf_counter()` (lazy-imported or imported safely — note `click.testing` is not imported at top-level `import click`, so check `test_imports.py`!) and populate `duration_ms >= 0.0` and `argv=tuple(normalized_args)`.

Add the following properties and methods to `Result`:

1. **`plain_output: str`** (property): returns `unstyle(self.output)` (all ANSI SGR escape codes stripped).
2. **`plain_stdout: str`** (property): returns `unstyle(self.stdout)`.
3. **`plain_stderr: str`** (property): returns `unstyle(self.stderr)`.
4. **`json(self, *, strip_ansi: bool = False) -> t.Any`**:
   - Reads `self.plain_stdout` if `strip_ansi=True` else `self.stdout`.
   - Parses with `json.loads(...)`.
   - If the text is empty/whitespace or invalid JSON, raises `ValueError` with a descriptive message containing a preview of the stdout content and the underlying parse error.
5. **`assert_ok(self, *, expected_output: str | None = None, contains: str | cabc.Sequence[str] | None = None, not_contains: str | cabc.Sequence[str] | None = None, regex: str | None = None, strip_ansi: bool = False) -> Self`**:
   - Selects `text = self.plain_output if strip_ansi else self.output`.
   - Asserts `self.exit_code == 0` (and `self.exception is None`); on failure raises `AssertionError` including `exit_code`, `exception`, `stdout`, and `stderr`.
   - If `expected_output is not None`, asserts `text == expected_output`.
   - If `contains is not None` (single string or sequence of strings), asserts every substring is present in `text`.
   - If `not_contains is not None` (single string or sequence of strings), asserts none of the substrings appear in `text`.
   - If `regex is not None`, asserts `re.search(regex, text) is not None`.
   - Returns `self` to enable fluent method chaining.
6. **`assert_error(self, *, expected_code: int | None = None, contains: str | cabc.Sequence[str] | None = None, exception_type: type[BaseException] | None = None, strip_ansi: bool = False) -> Self`**:
   - If `expected_code is not None`: asserts `self.exit_code == expected_code`.
   - Else: asserts `self.exit_code != 0`.
   - If `contains is not None` (single string or sequence of strings): checks every substring appears in `self.plain_output if strip_ansi else self.output`.
   - If `exception_type is not None`: asserts `isinstance(self.exception, exception_type)`.
   - Raises `AssertionError` with clear diagnostic details on any failure.
   - Returns `self` for fluent chaining.

### 2. `CliRunner.invoke_many`

Add `invoke_many` to `CliRunner`:

```python
def invoke_many(
    self,
    cli: Command,
    invocations: cabc.Iterable[str | cabc.Sequence[str] | None],
    *,
    stop_on_error: bool = False,
    shared_env: cabc.Mapping[str, str | None] | None = None,
    **kwargs: t.Any,
) -> list[Result]:
```

- Iterates over `invocations`, invoking `self.invoke(cli, args=inv, env=merged_env, **kwargs)` for each step and collecting `Result` objects in order.
- Environment handling:
  - If `shared_env` is provided and `kwargs` also contains `env`, merge them with per-call `kwargs["env"]` taking precedence over `shared_env` (without mutating the caller's `shared_env` or `env` dictionaries!).
  - If only `shared_env` is provided, pass a copy of `shared_env` to each `invoke` call.
- If `stop_on_error=True`, stop immediately after appending the first `Result` whose `exit_code != 0` (do not execute remaining invocations).
- Returns `list[Result]` (returns `[]` when `invocations` is empty).

## Repository Constraints & Verification

1. Preserve **100% backward compatibility** with the existing Click test suite (`pytest`).
2. Respect Click's lightweight import guard (`tests/test_imports.py`): do **not** add new top-level standard-library imports outside `ALLOWED_IMPORTS` (use lazy local imports inside functions/methods when needed).
3. Do **not** alter existing `to_info_dict()` output for commands, groups, or options that do not use the newly added feature.
4. All code must be implemented inside `/app/src/click/`.

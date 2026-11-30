# Feature Specification: Declarative Option Mutual Exclusion Groups & Dependency Requirements

- **Repository:** `pallets/click` (`https://github.com/pallets/click`)
- **Base Commit:** `cf19179e8e2fd54c601378cec9e0d21bb12b6fb1` (tag `8.5.1`)
- **Working Directory:** `/app`
- **Subsystem:** Parameter Validation & Help Metadata
- **Difficulty:** Hard

---

## Problem Statement

Click allows declaring independent options on commands, but provides no built-in declarative mechanism for expressing **mutually exclusive option groups** (e.g., `--json` vs `--yaml`) or **co-required option dependencies** (e.g., `--tls-cert` requiring `--tls-key`). Developers currently duplicate brittle manual checks inside every command callback, and those constraints are invisible in `--help` output and `to_info_dict()` introspection.

Implement declarative option constraint support via two new parameters on `click.Option` (and therefore `@click.option(...)`): `exclusive_group` and `requires`.

## Public API & Signatures

### 1. `click.Option.__init__`

Extend `click.Option.__init__` with two optional keyword arguments (with backward-compatible defaults):

```python
exclusive_group: str | None = None
requires: cabc.Sequence[str] | str | None = None
```

- Store `self.exclusive_group: str | None` (stripped or validated; empty/whitespace-only strings must raise `ValueError`).
- Store `self.requires: tuple[str, ...]` normalized as follows:
  - `None` -> `()`
  - `str` -> `(requires,)` (empty/whitespace-only string raises `ValueError`)
  - `Sequence[str]` -> deduplicated `tuple[str, ...]` preserving declaration order (empty/whitespace-only element raises `ValueError`)
  - If an option lists its own `self.name` in `requires`, raise `ValueError` during `Option` validation.

### 2. Source-Aware Constraint Evaluation in `Command.parse_args`

During `Command.parse_args(ctx, args)`, after all parameters have been parsed into `ctx.params` and `UNSET` values normalized to `None` (and skipped when `ctx.resilient_parsing` is `True`), validate option constraints across all `Option` parameters returned by `self.get_params(ctx)`:

#### Active / Explicitly Provided Semantics
An option `opt` is considered **explicitly provided** if and only if:
- `opt.name` is truthy AND
- `ctx.get_parameter_source(opt.name)` is **not** `None`, `ParameterSource.DEFAULT`, or `ParameterSource.DEFAULT_MAP` (i.e., it came from `ParameterSource.COMMANDLINE`, `ParameterSource.ENVIRONMENT`, or `ParameterSource.PROMPT`).

Defaults (including boolean flag `default=False` or `default=True`, numeric defaults, `default_map`, or `count=0` defaults) must **never** falsely trigger mutual exclusion or dependency requirements when the user did not supply the option.

#### Mutual Exclusion Rules (`exclusive_group`)
- Group all options sharing the same non-`None` `exclusive_group` string in parameter declaration order.
- If **two or more** options in the same `exclusive_group` are explicitly provided, raise `click.UsageError` (with `ctx=ctx`).
- The error message must clearly identify the conflicting options using their primary CLI flags (e.g., `'--json'`, `'--yaml'`) and the group name, formatted as:
  `"Illegal usage: {opt1} is mutually exclusive with {opt2} (group '{group}')."`
  where `{opt1}` and `{opt2}` are the first two conflicting options' `get_error_hint(ctx)` values (or primary option flag representations) in declaration order.
- If zero or one option in an `exclusive_group` is explicitly provided, validation succeeds.

#### Dependency Requirement Rules (`requires`)
- First validate that every target name referenced in `opt.requires` matches the `.name` of some parameter (`Option` or `Argument`) on the command; if an unknown parameter name is referenced when `opt` is explicitly provided, raise `click.UsageError` naming the unknown parameter.
- When `opt` is explicitly provided, every required target parameter `req_name` in `opt.requires` must have been **satisfied**, meaning either:
  - its `ParameterSource` is `COMMANDLINE`, `ENVIRONMENT`, or `PROMPT`, **OR**
  - its `ParameterSource` is `DEFAULT_MAP` and `ctx.params.get(req_name)` is not `None` and not `False` (or `()` for multiple).
- If one or more required parameters are missing/unsatisfied, raise `click.UsageError` (with `ctx=ctx`) naming the triggering option and all missing companion options (via their `get_error_hint(ctx)` / flag name) in declaration order:
  `"Illegal usage: {opt} requires {missing}."` (joining multiple missing options with `", "`).
- If an option specifies both `exclusive_group` and `requires`, check mutual exclusion first, then dependency requirements.

### 3. Help Formatting (`Option.get_help_extra` & `Option.get_help_record`)

- Extend `click.types.OptionHelpExtra` with optional keys `exclusive_group: str` and `requires: str`.
- In `Option.get_help_extra(ctx)`:
  - When `self.exclusive_group` is set, include `"exclusive_group": f"mutually exclusive: {self.exclusive_group}"`.
  - When `self.requires` is non-empty, resolve each required parameter's primary flag (e.g., `param.opts[0]` if found on `ctx.command`, else the parameter name) and include `"requires": f"requires: {', '.join(targets)}"`.
- In `Option.get_help_record(ctx)`, append these metadata entries inside the existing `[...]` help bracket block (separated by `"; "` just like `default`, `env var`, `required`).

### 4. Introspection (`Option.to_info_dict`)

- When `self.exclusive_group is not None`, include `"exclusive_group": self.exclusive_group` in the dict returned by `Option.to_info_dict()`.
- When `self.requires` is non-empty, include `"requires": list(self.requires)` in the dict returned by `Option.to_info_dict()`.
- When neither is set, do **not** add those keys (preserving exact compatibility with existing `test_info_dict.py`).

## Usage Examples

```python
@click.command()
@click.option("--json", "as_json", is_flag=True, exclusive_group="format")
@click.option("--yaml", "as_yaml", is_flag=True, exclusive_group="format")
@click.option("--tls-cert", requires=["tls_key"])
@click.option("--tls-key")
def serve(as_json, as_yaml, tls_cert, tls_key):
    click.echo(f"json={as_json} yaml={as_yaml} cert={tls_cert} key={tls_key}")
```

- `serve --json` -> succeeds (`exit_code == 0`)
- `serve --json --yaml` -> fails with `UsageError` (`exit_code == 2`), mentions `--json`, `--yaml`, and `format`
- `serve --tls-cert cert.pem` -> fails with `UsageError` (`exit_code == 2`), mentions `--tls-cert` and `--tls-key`
- `serve --tls-cert cert.pem --tls-key key.pem` -> succeeds (`exit_code == 0`)

## Repository Constraints & Verification

1. Preserve **100% backward compatibility** with the existing Click test suite (`pytest`).
2. Respect Click's lightweight import guard (`tests/test_imports.py`): do **not** add new top-level standard-library imports outside `ALLOWED_IMPORTS` (use lazy local imports inside functions/methods when needed).
3. Do **not** alter existing `to_info_dict()` output for commands, groups, or options that do not use the newly added feature.
4. All code must be implemented inside `/app/src/click/`.

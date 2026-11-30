"""Black-box instruction.md specification synthesizer for discovered feature tasks."""

from __future__ import annotations

from taskforge.models import FeatureCandidate, RepoProfile


def build_instruction_md(candidate: FeatureCandidate, profile: RepoProfile) -> str:
    """Build a self-contained, unambiguous black-box instruction.md for AI agents."""
    builders = {
        "click-option-mutex-requires": _spec_option_mutex_requires,
        "click-param-type-duration": _spec_param_type_duration,
        "click-group-command-aliases": _spec_group_command_aliases,
        "click-config-file-default-map": _spec_config_file_default_map,
        "click-command-cli-schema-export": _spec_command_cli_schema_export,
        "click-testing-runner-assertions": _spec_testing_runner_assertions,
    }
    builder = builders.get(candidate.task_id)
    if builder is None:
        raise ValueError(f"No specification template registered for {candidate.task_id!r}")
    return builder(candidate, profile)


def _header(candidate: FeatureCandidate, profile: RepoProfile) -> str:
    return (
        f"# Feature Specification: {candidate.title}\n\n"
        f"- **Repository:** `{profile.repo_name}` (`{profile.repo_url}`)\n"
        f"- **Base Commit:** `{profile.base_commit}`"
        + (f" (tag `{profile.git_tag}`)" if profile.git_tag else "")
        + "\n"
        f"- **Working Directory:** `/app`\n"
        f"- **Subsystem:** {candidate.subsystem}\n"
        f"- **Difficulty:** {candidate.difficulty.value.title()}\n\n"
        "---\n\n"
    )


def _footer() -> str:
    return (
        "\n## Repository Constraints & Verification\n\n"
        "1. Preserve **100% backward compatibility** with the existing Click test suite (`pytest`).\n"
        "2. Respect Click's lightweight import guard (`tests/test_imports.py`): do **not** add new "
        "top-level standard-library imports outside `ALLOWED_IMPORTS` (use lazy local imports inside "
        "functions/methods when needed).\n"
        "3. Do **not** alter existing `to_info_dict()` output for commands, groups, or options that "
        "do not use the newly added feature.\n"
        "4. All code must be implemented inside `/app/src/click/`.\n"
    )


def _spec_option_mutex_requires(candidate: FeatureCandidate, profile: RepoProfile) -> str:
    return _header(candidate, profile) + """\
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
""" + _footer()


def _spec_param_type_duration(candidate: FeatureCandidate, profile: RepoProfile) -> str:
    return _header(candidate, profile) + """\
## Problem Statement

Click includes `DateTime`, `IntRange`, and `FloatRange` parameter types, but lacks a first-class parameter type for parsing human-readable **time durations** (e.g., `--timeout 1h30m`, `--backoff 250ms`, `--ttl 7d12h`, `--delay 1.5s`) into Python `datetime.timedelta` objects with range validation, optional clamping, and shell completion.

Implement `click.Duration` and a default singleton `click.DURATION`, exported from both `click.types` and top-level `click`.

## Public API & Signatures

### 1. `click.types.Duration(ParamType[datetime.timedelta])` & `DURATION`

```python
class DurationInfoDict(ParamTypeInfoDict):
    min: float | None
    max: float | None
    clamp: bool
    allow_negative: bool
    default_unit: str

class Duration(ParamType[datetime.timedelta]):
    name = "duration"

    def __init__(
        self,
        min: datetime.timedelta | str | None = None,
        max: datetime.timedelta | str | None = None,
        clamp: bool = False,
        allow_negative: bool = False,
        default_unit: str = "s",
    ) -> None: ...
```

Export `Duration` and `DURATION: t.Final[Duration] = Duration()` in `click.types` and re-export both in `click/__init__.py`.

### 2. Parsing Semantics

Supported duration units (case-insensitive):
| Unit aliases | Meaning | Multiplier (seconds) |
|---|---|---|
| `ms` | milliseconds | `0.001` |
| `s`, `sec`, `secs` | seconds | `1.0` |
| `m`, `min`, `mins` | minutes | `60.0` |
| `h`, `hr`, `hrs` | hours | `3600.0` |
| `d`, `day`, `days` | days | `86400.0` |
| `w`, `wk`, `wks` | weeks | `604800.0` |

Rules:
1. **Valid inputs**:
   - Already a `datetime.timedelta`: bypass string parsing and go directly to sign/range validation.
   - Single-unit strings: `"500ms"`, `"30s"`, `"1.5h"`, `"2days"`, `"1W"`.
   - Compound strings (with optional whitespace between components): `"1h30m"`, `"2d 4h 15m 500ms"`, `"1w2d3h4m5s"`.
   - Bare numbers (integer or decimal, e.g., `"30"`, `"1.5"`, `"-5"`): interpreted using `default_unit`.
   - Optional leading `+` or `-` sign (applies to the entire duration, e.g., `"-1h30m"` equals `-timedelta(hours=1, minutes=30)`).
   - Leading/trailing whitespace is stripped.
2. **Invalid inputs (must call `self.fail(...)`)**:
   - Empty or whitespace-only strings (`""`, `"   "`).
   - Duplicate canonical units in the same expression (e.g., `"1h2h"`, `"5m 10min"` -> both are minutes!).
   - Unknown or unsupported units (e.g., `"5y"`, `"10foo"`, `"3months"`).
   - Malformed numbers or missing numbers (e.g., `"ms"`, `"1.2.3s"`, `"--5s"`, `"nan"`, `"inf"`, `"infs"`).
   - Non-string, non-`timedelta` objects (e.g., `object()`, `["1s"]`).
   - Negative durations (total seconds `< 0`) when `allow_negative=False` (note: `"-0s"` equals `timedelta(0)` which is zero, not negative, and is allowed if within bounds).

### 3. Constructor Validation & Range Bounds

- `default_unit` must be one of the supported unit aliases (case-insensitive, stored in canonical short form: `"ms"`, `"s"`, `"m"`, `"h"`, `"d"`, `"w"`). Invalid `default_unit` raises `ValueError`.
- `min` and `max` may be `None`, `datetime.timedelta`, or a valid duration `str` (parsed at `__init__` time; invalid strings raise `ValueError`).
- If both `min` and `max` are provided and `min > max`, raise `ValueError`.
- If `min` is negative (`min < timedelta(0)`), automatically allow negative values or respect `allow_negative` (if `allow_negative=False` and `min < timedelta(0)`, raise `ValueError`).
- During `convert()`:
  - If `self.min is not None and result < self.min`: clamp to `self.min` when `self.clamp=True`, else `self.fail(...)` with a message containing the range description (e.g., `is not in the range ...`).
  - If `self.max is not None and result > self.max`: clamp to `self.max` when `self.clamp=True`, else `self.fail(...)` with a message containing the range description.

### 4. Metadata, Help & Shell Completion

- `get_metavar(self, param, ctx)` returns `"DURATION"`.
- `to_info_dict(self)` returns:
  ```python
  {
      "param_type": "duration",
      "name": self.name,
      "min": self.min.total_seconds() if self.min is not None else None,
      "max": self.max.total_seconds() if self.max is not None else None,
      "clamp": self.clamp,
      "allow_negative": self.allow_negative,
      "default_unit": self.default_unit,
  }
  ```
- `shell_complete(self, ctx, param, incomplete)`:
  - When `incomplete` is a numeric prefix (e.g., `"5"`, `"1.5"`, `"+10"`, or `"-5"` if `allow_negative=True`), return `CompletionItem` suggestions appending each canonical unit (`"ms"`, `"s"`, `"m"`, `"h"`, `"d"`, `"w"`), filtering out completions whose resulting value violates `min`/`max` when `clamp=False`.
  - When `incomplete` is empty (`""`), return common starter suggestions (`"30s"`, `"1m"`, `"5m"`, `"1h"`, `"1d"`) filtered by `min`/`max` when `clamp=False`.
  - Otherwise return `[]`.
""" + _footer()


def _spec_group_command_aliases(candidate: FeatureCandidate, profile: RepoProfile) -> str:
    return _header(candidate, profile) + """\
## Problem Statement

Real-world CLIs (such as `git`, `kubectl`, and `gh`) routinely provide short or alternative **command aliases** (e.g., `list` aliased as `ls` and `l`, or `remove` aliased as `rm` and `del`). Click's `Group` currently requires users to subclass `Group` and override `get_command` manually, which breaks help deduplication, fuzzy typo suggestions, `CommandCollection`, `to_info_dict()`, and shell completion.

Add first-class command alias support to `click.Group` and `click.CommandCollection`.

## Public API & Signatures

### 1. Alias Registration

- Initialize `self._aliases: dict[str, str] = {}` (mapping `alias -> canonical_name`) and `self._command_aliases: dict[str, list[str]] = {}` (mapping `canonical_name -> list[alias]`) in `Group.__init__`.
- Update `Group.add_command`:
  ```python
  def add_command(
      self,
      cmd: Command,
      name: str | None = None,
      aliases: cabc.Sequence[str] | None = None,
  ) -> None:
  ```
- Update `Group.command(...)` and `Group.group(...)` shortcut decorators so passing `aliases=[...]` forwards `aliases` to `self.add_command(cmd, aliases=aliases)` (and does **not** pass unknown `aliases` kwarg into `Command.__init__`).

### 2. Alias Validation & Collision Detection

When registering `aliases` for canonical command `name`:
- Each alias must be a non-empty string (empty/whitespace-only raises `ValueError`).
- An alias equal to the canonical command `name` itself raises `ValueError`.
- Duplicate aliases within the same registration call are deduplicated (preserving order) or rejected? **Preserve order and deduplicate**, EXCEPT if an alias already belongs to a *different* command or matches an *existing* canonical command name, raise `ValueError`.
- Conversely, if `add_command(cmd, name)` registers a canonical command whose `name` collides with an already-registered alias on this group, raise `ValueError`.

### 3. Alias Lookup & Resolution Methods

Add two public methods to `Group`:
- `resolve_alias(self, ctx: Context, cmd_name: str) -> str`:
  - Returns the canonical command name if `cmd_name` is a registered alias (checking `cmd_name` directly, and if not found and `ctx.token_normalize_func` is set, checking normalized aliases against `ctx.token_normalize_func(cmd_name)`).
  - If `cmd_name` is not an alias, returns `cmd_name` unchanged.
- `get_aliases(self, cmd_name: str) -> tuple[str, ...]`:
  - Returns the tuple of registered aliases for canonical command `cmd_name` in registration order (or `()` if none).

Update `Group.get_command(self, ctx, cmd_name)`:
- First look up `self.commands.get(cmd_name)`.
- If not found, resolve via `canonical = self.resolve_alias(ctx, cmd_name)` and return `self.commands.get(canonical)`.

Update `Group.resolve_command(self, ctx, args)`:
- Resolves aliases cleanly (including with `ctx.token_normalize_func`, e.g., case-insensitive aliases!).
- When an alias resolves to a canonical command, the returned `cmd_name` must be the **canonical command name** (so `ctx.invoked_subcommand` and `sub_ctx.info_name` consistently identify the canonical command, and chained groups / `CommandCollection` work identically!).
- When no command or alias matches and `NoSuchCommand` is raised, pass `possibilities` containing **both** canonical command names AND registered aliases (so typo suggestions like `"Did you mean ...?"` work for misspelled aliases too!).

### 4. `CommandCollection` Support

- Override `CommandCollection.resolve_alias` and `CommandCollection.get_aliases` so aliases defined on source groups are discovered, resolved, displayed in `--help`, and suggested in `NoSuchCommand` errors cleanly!

### 5. Help Formatting, Introspection & Shell Completion

- **`Group.format_commands(ctx, formatter)`**:
  - Do **not** list aliases as separate rows.
  - For any visible command that has aliases (via `self.get_aliases(subcommand)`), render the left column as `"{subcommand} ({', '.join(aliases)})"` (e.g., `list (ls, l)`), properly accounting for the formatted label width when computing `limit` for short help wrapping.
  - Hidden commands and their aliases remain hidden.
- **`Group.to_info_dict(ctx)`**:
  - When at least one alias is registered on the group, include `"aliases": {cmd: list(als) for cmd, als in ...}` in `info_dict`.
  - When NO aliases are registered, do **not** include the `"aliases"` key (100% backward compatibility with `test_info_dict.py`).
- **`Group.shell_complete(ctx, incomplete)`**:
  - Always returns matching visible canonical commands (existing behavior).
  - Additionally, if `incomplete` is non-empty, include any visible alias starting with `incomplete` (with `help=command.get_short_help_str()`), without duplicating canonical names.
""" + _footer()


def _spec_config_file_default_map(candidate: FeatureCandidate, profile: RepoProfile) -> str:
    return _header(candidate, profile) + """\
## Problem Statement

Click supports `ctx.default_map` for overriding parameter defaults programmatically, but provides no built-in way to load hierarchical configuration files (JSON, TOML, or INI) into `ctx.default_map` with clean merging, key normalization, and standard CLI precedence (`CLI args > environment variables > config file > parameter defaults`).

Implement `Context.load_default_map()` and the eager decorator `click.config_option()`.

## Public API & Signatures

### 1. `Context.load_default_map`

Add a method to `click.Context`:

```python
def load_default_map(
    self,
    path: str | os.PathLike[str],
    *,
    format: str | None = None,
    section: str | None = None,
    merge_strategy: t.Literal["override", "preserve_existing", "replace"] = "override",
) -> dict[str, t.Any]:
```

#### Supported Formats
- `"json"` (auto-detected from `.json`) — parsed via stdlib `json` (lazy import!).
- `"toml"` (auto-detected from `.toml`) — parsed via stdlib `tomllib` (lazy import!).
- `"ini"` (auto-detected from `.ini`, `.cfg`, `.conf`) — parsed via stdlib `configparser.ConfigParser` (interpolated off or `RawConfigParser`? Use `ConfigParser(interpolation=None)` so `%` characters in values don't crash; section names become nested sub-dicts, and `[DEFAULT]` entries are placed at the root mapping if present, while named sections become sub-dictionaries!).
- Format detection is case-insensitive on extension or explicit `format` argument.
- Unsupported or undetectable formats raise `ValueError`.
- Missing file raises `FileNotFoundError`.
- Malformed file content (invalid JSON/TOML/INI) raises `ValueError` with a descriptive message.
- Root parsed document must be a mapping (`dict`); non-mapping JSON roots (e.g., JSON list `[1, 2]`) raise `ValueError`.

#### Section Extraction
- If `section` is specified (supports dotted paths like `"tool.myapp"` or simple keys like `"server"`):
  - Traverse nested mappings by splitting on `"."` (also matching normalized hyphen/underscore keys).
  - If any segment is missing or not a mapping, raise `KeyError` (or `ValueError` when wrapped by `config_option`).

#### Key Normalization (Recursive)
- Recursively normalize all dictionary keys by replacing `"-"` with `"_"` (e.g., `{"log-level": "debug", "serve": {"max-workers": 4}}` -> `{"log_level": "debug", "serve": {"max_workers": 4}}`), while preserving values intact.
- For INI files, coerce simple string values? Keep INI values as strings (Click's `ParamType.convert` automatically converts strings from `default_map` to `int`, `float`, `bool`, etc.!), EXCEPT preserve exact types for JSON and TOML!

#### Merge Strategies into `self.default_map`
- `"override"` (default): Deep-merge loaded config **over** existing `self.default_map` (nested dicts are merged recursively; leaf keys in loaded config overwrite existing keys in `default_map`).
- `"preserve_existing"`: Deep-merge loaded config **under** existing `self.default_map` (existing keys in `default_map` win; loaded config fills only missing keys).
- `"replace"`: Replace `self.default_map` completely with the loaded config dict.
- Any invalid `merge_strategy` raises `ValueError`.
- Returns the resulting `self.default_map` dictionary (guaranteed to be a `dict`).

### 2. `click.config_option` Decorator

Add `config_option` in `click/decorators.py` and export it in `click/__init__.py`:

```python
def config_option(
    *param_decls: str,
    format: str | None = None,
    section: str | None = None,
    merge_strategy: t.Literal["override", "preserve_existing", "replace"] = "override",
    **kwargs: t.Any,
) -> t.Callable[[FC], FC]:
```

- Default option declaration if `param_decls` is empty: `("-c", "--config")` (wait: if user passes custom decls like `"--settings"`, use those; when empty, use `("--config",)` so it never collides with a command's own `-c` option!).
- Configured as `is_eager=True`, `expose_value=False`, `type=Path(exists=False, dir_okay=False)`, with default `help="Load configuration defaults from a JSON, TOML, or INI file."`.
- Callback behavior:
  - If `value is None` or `ctx.resilient_parsing`: return immediately (no-op).
  - Calls `ctx.load_default_map(value, format=format, section=section, merge_strategy=merge_strategy)`.
  - Converts `FileNotFoundError`, `ValueError`, `KeyError`, `OSError` into `click.BadParameter(str(exc), ctx=ctx, param=param)` so the CLI exits cleanly with exit code 2 and a helpful error message!
- Precedence guarantee: Because `config_option` is eager, it populates `ctx.default_map` before non-eager options and subcommands resolve defaults, while explicit CLI flags and environment variables STILL override values loaded from the config file!
""" + _footer()


def _spec_command_cli_schema_export(candidate: FeatureCandidate, profile: RepoProfile) -> str:
    return _header(candidate, profile) + """\
## Problem Statement

Modern developer tools, documentation pipelines, and AI tool-calling frameworks increasingly require a **machine-readable JSON-Schema-aligned specification** of a CLI's entire command tree, options, arguments, constraints, and parameter types. Click's `to_info_dict()` exposes internal Click representations, but does not emit JSON Schema types, bounds, enums, array wrappers, depth-limited subcommand trees, or an eager `--schema` CLI flag.

Implement `Command.to_cli_schema()`, `Group.to_cli_schema()`, and `click.schema_option()`.

## Public API & Signatures

### 1. `Command.to_cli_schema` & `Group.to_cli_schema`

```python
# On Command:
def to_cli_schema(
    self,
    ctx: Context | None = None,
    *,
    include_hidden: bool = False,
    max_depth: int | None = None,
) -> dict[str, t.Any]: ...

# On Group (overrides Command.to_cli_schema):
def to_cli_schema(
    self,
    ctx: Context | None = None,
    *,
    include_hidden: bool = False,
    max_depth: int | None = None,
) -> dict[str, t.Any]: ...
```

- If `ctx is None`, create an internal `Context(self, info_name=self.name)` automatically (with `resilient_parsing=True`) so `cmd.to_cli_schema()` can be called directly without manually constructing a `Context`!
- If `max_depth is not None and max_depth < 0`, raise `ValueError`.

#### Command Schema Structure
```python
{
    "schema_version": "1.0",
    "kind": "command",  # "group" for Group instances
    "name": self.name,
    "help": self.help,
    "short_help": self.get_short_help_str(),
    "epilog": self.epilog,
    "deprecated": self.deprecated,
    "hidden": self.hidden,
    "options": [...],
    "arguments": [...],
}
```
- For `Group`, `"kind"` is `"group"`, plus `"chain": self.chain` and `"subcommands": dict[str, dict[str, t.Any]]`.
- Subcommand traversal rules for `Group`:
  - Iterate `self.list_commands(ctx)` in order.
  - Skip commands where `cmd.hidden` is `True` unless `include_hidden=True`.
  - Respect `max_depth`:
    - `max_depth == 0`: `"subcommands"` is `{}` (do not expand children).
    - `max_depth > 0`: recurse with `max_depth=max_depth - 1`.
    - `max_depth is None`: recurse to full depth.
  - Protect against cyclic command graphs (if a `Group` references itself or an ancestor by object identity `id(cmd)` in the current ancestor stack, omit infinite recursion cleanly).

#### Options & Arguments Entries
- Skip hidden options when `include_hidden=False`.
- Skip Click's auto-generated help option (`param.name == "_click_default_help"`)? **Include** user-declared options and exclude only hidden options when `include_hidden=False`; wait: exclude `_click_default_help` so schemas reflect the command's actual business interface cleanly!
- Each option dict contains:
  - `"name"`: `param.name`
  - `"opts"`: `list(param.opts)`
  - `"secondary_opts"`: `list(param.secondary_opts)`
  - `"required"`: `bool(param.required)`
  - `"default"`: JSON-serializable default value (callables serialized as `None`, `UNSET` as `None`, `Enum` as `.value`, `tuple` as `list`, `Path`/`UUID`/`datetime` as `str`)
  - `"envvar"`: `param.envvar` (string, list of strings, or `None`)
  - `"is_flag"`: `bool(param.is_flag)`
  - `"count"`: `bool(param.count)`
  - `"multiple"`: `bool(param.multiple)`
  - `"nargs"`: `param.nargs`
  - `"help"`: `param.help`
  - `"hidden"`: `bool(param.hidden)`
  - `"deprecated"`: `param.deprecated`
  - `"schema"`: JSON Schema descriptor for the parameter type (see below)
- Each argument dict contains:
  - `"name"`, `"required"`, `"default"`, `"nargs"`, `"envvar"`, `"schema"`.

#### ParamType-to-JSON-Schema Mapping Rules
- `StringParamType` / `UnprocessedParamType` -> `{"type": "string"}`
- `IntParamType` -> `{"type": "integer"}`
- `IntRange` -> `{"type": "integer"}` plus:
  - if `min is not None`: `"exclusiveMinimum": min` if `min_open` else `"minimum": min`
  - if `max is not None`: `"exclusiveMaximum": max` if `max_open` else `"maximum": max`
- `FloatParamType` -> `{"type": "number"}`
- `FloatRange` -> `{"type": "number"}` plus `minimum`/`exclusiveMinimum`/`maximum`/`exclusiveMaximum`
- `BoolParamType` -> `{"type": "boolean"}`
- `UUIDParameterType` -> `{"type": "string", "format": "uuid"}`
- `DateTime` -> `{"type": "string", "format": "date-time", "x-click-formats": list(t.formats)}`
- `Choice` -> `{"type": "string", "enum": [str(c) for c in t.choices], "x-click-case-sensitive": t.case_sensitive}`
- `Path` -> `{"type": "string", "format": "path", "x-click-exists": t.exists, "x-click-file-okay": t.file_okay, "x-click-dir-okay": t.dir_okay}`
- `File` -> `{"type": "string", "format": "file", "x-click-mode": t.mode}`
- `Tuple` -> `{"type": "array", "prefixItems": [schema(sub) for sub in t.types], "minItems": len(t.types), "maxItems": len(t.types)}`
- Custom / fallback `ParamType` -> `{"type": "string", "x-click-type": t.name}`
- **Multiplicity wrapping**:
  - If `param.count` is `True`: `{"type": "integer", "minimum": 0}`
  - Else if `param.multiple` is `True`: `{"type": "array", "items": item_schema}`
  - Else if `param.nargs == -1`: `{"type": "array", "items": item_schema}`
  - Else if `param.nargs > 1` and not `isinstance(param.type, Tuple)`: `{"type": "array", "items": item_schema, "minItems": param.nargs, "maxItems": param.nargs}`

The entire returned dictionary MUST be directly serializable with `json.dumps(...)` without raising `TypeError`!

### 2. `click.schema_option` Decorator

Add `schema_option` in `click/decorators.py` and export it in `click/__init__.py`:

```python
def schema_option(
    *param_decls: str,
    include_hidden: bool = False,
    max_depth: int | None = None,
    indent: int | None = 2,
    **kwargs: t.Any,
) -> t.Callable[[FC], FC]:
```

- Default option declaration when `param_decls` is empty: `("--schema",)`.
- Configured as `is_flag=True`, `expose_value=False`, `is_eager=True`, `help="Print the CLI schema as JSON and exit."`.
- When triggered (and not `ctx.resilient_parsing`), echoes `json.dumps(ctx.command.to_cli_schema(ctx, include_hidden=include_hidden, max_depth=max_depth), indent=indent)` to stdout and calls `ctx.exit(0)`.
""" + _footer()


def _spec_testing_runner_assertions(candidate: FeatureCandidate, profile: RepoProfile) -> str:
    return _header(candidate, profile) + """\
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
""" + _footer()

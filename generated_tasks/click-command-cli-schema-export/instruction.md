# Feature Specification: Machine-Readable JSON-Schema CLI Introspection & Eager schema_option

- **Repository:** `pallets/click` (`https://github.com/pallets/click`)
- **Base Commit:** `cf19179e8e2fd54c601378cec9e0d21bb12b6fb1` (tag `8.5.1`)
- **Working Directory:** `/app`
- **Subsystem:** CLI Introspection & Schema Serialization
- **Difficulty:** Hard

---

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

## Repository Constraints & Verification

1. Preserve **100% backward compatibility** with the existing Click test suite (`pytest`).
2. Respect Click's lightweight import guard (`tests/test_imports.py`): do **not** add new top-level standard-library imports outside `ALLOWED_IMPORTS` (use lazy local imports inside functions/methods when needed).
3. Do **not** alter existing `to_info_dict()` output for commands, groups, or options that do not use the newly added feature.
4. All code must be implemented inside `/app/src/click/`.
